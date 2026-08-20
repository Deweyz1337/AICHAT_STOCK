# AI TOOLS Chatbot — Rollout & Gate C Runbook

> **HISTORICAL / SUPERSEDED:** legacy/canary/dual-runtime instructions below must not be used for R1+. Use [`BIG_REFACTOR.md`](./BIG_REFACTOR.md) v1.1 and the rewritten R1 release runbook.

**Design:** `docs/AI_TOOLS_CHATBOT_DESIGN.md` (rev 8.3)  
**Plan:** `docs/superpowers/plans/2026-07-10-ai-tools-chatbot-implementation-plan.md` (PR9 / Gate C)  
**Local dual-process:** `docs/LOCAL_DEV_RUNBOOK.md` (optional dual runserver :8000 + :8001)  
**Prod dual gunicorn:** `docs/DIRECT_VPS_DEPLOY.md` §7 (`tradingweb-chat.service` on `127.0.0.1:8001`)

Default **`AI_CHAT_ENABLED=false`**. Never ship settings default `true`.

---

## 1. Preconditions

Before enabling chat for any non-local traffic:

| # | Check | Notes |
|---|--------|--------|
| 1 | Migrations applied | Includes `0004_ai_chat_models` (sessions/messages/tool calls/usage) |
| 2 | Dual gunicorn Option A | Main API `127.0.0.1:8000`; chat SSE `127.0.0.1:8001` (`tradingweb-chat.service`) |
| 3 | Nginx chat location | `^~ /api/v1/ai/chat/` → `:8001`, **`proxy_buffering off`**, long timeouts (~120s) |
| 4 | Redis up | Inflight / busy (`chat:*` keys); fail-closed when Redis missing |
| 5 | AnySearch (optional) | `ANYSEARCH_ENABLED` + key only if `AI_CHAT_ANYSEARCH_ENABLED=true`; search must fail-open |
| 6 | Factor IC / screener flags | `AI_CHAT_FACTOR_IC_ENABLED`, `AI_CHAT_SCREENER_ENABLED` as product wants |
| 7 | Isolation | Chat path must not start `AnalysisRun`, touch analysis Redis locks, or import `news_cache` / graph |

---

## 2. Staged enable

| Stage | Audience | Action |
|-------|----------|--------|
| **0 — Dark** | Ops only | Flag false; dual units live; dogfood via local/staging with flag true |
| **1 — Internal** | Team accounts | `AI_CHAT_ENABLED=true` on staging/VPS; limit discovery (no marketing) |
| **2 — Small %** | Soft launch | Keep flag true; optional edge/FE cohort if you split traffic later (flag remains global kill switch) |
| **3 — Full** | All users seeing AI TOOLS | Capabilities `chat.enabled=true`; FE panel un-gated |

Each stage: run §5 verify checklist + dogfood cases before expanding.

---

## 3. Kill switch

```env
AI_CHAT_ENABLED=false
```

Restart **both** backend units after change:

```bash
sudo systemctl restart tradingweb-backend tradingweb-chat
```

- Capabilities must show `chat.enabled: false`.
- Chat REST/SSE return disabled error; TradingAgents analysis unchanged.
- **Tables stay** (`ai_chat_*`); no migrate reverse required for rollback.

---

## 4. Rollback

1. Set `AI_CHAT_ENABLED=false` and restart units (§3).
2. Confirm main API health and stocks overview still serve on `:8000`.
3. Leave chat schema in place for re-enable.
4. If SSE workers misbehave, stop only chat unit: `systemctl stop tradingweb-chat` (main API keeps working).
5. Do **not** delete Redis `chat:*` unless diagnosing stuck inflight (prefer TTL expiry).

---

## 5. Verify checklist

### Infra

- [ ] `curl`/`ss` shows gunicorn on `:8000` and `:8001`
- [ ] Nginx routes `/api/v1/ai/chat/` to chat upstream; `X-Accel-Buffering: no` / buffering off
- [ ] `/media/aiagents/` (and chat artifacts) **not** public via nginx
- [ ] Concurrent chat stream does **not** block `/api/v1/stocks/overview/`
- [ ] Redis reachable; busy path returns `CHAT_BUSY` under saturation (not 500)

### Product / isolation

- [ ] `GET /api/v1/ai/capabilities/` → `chat.enabled` matches flag; no `backend_url` / raw keys
- [ ] Disclaimer acceptance still required for first chat turn
- [ ] No AnalysisRun / Celery analysis job created from chat turns
- [ ] Chat modules isolation: no `vendor.tradingagents` / `runtime` / `news_cache` imports

### Dogfood cases (mock CI + live smoke)

| Case | Expect |
|------|--------|
| Pure PE (“PE VNM bao nhiêu?”) | Fundamentals tool; **no** search |
| View IC (“Nên mua VNM?”) | 4 tools: IC + fund + health + OHLCV; footer; not hard-refuse |
| Out-of-VN100 view | IC soft-fail `FACTOR_IC_NOT_IN_UNIVERSE`; no invented rank; search not used as IC |
| News (“Tin mới VNM”) | ≤1 search; cite only tool rows |
| Screener (“PE dưới 15”) | `screen_stocks` (Gate B) |
| Guarantee / suitability / execution | Hard-refuse + multilingual footer |
| Bare “nên mua” / “should I buy” | **Not** hard-refused |

CI golden pack: `python manage.py test aiagents.tests_chat_golden` (see below).

---

## 6. Observability (log events)

Log-based counters live in `backend/aiagents/chat_metrics.py` (no Prometheus required).

| Event | When |
|-------|------|
| `chat.turn.start` | Orchestrator turn begins |
| `chat.turn.end` | Turn completed / short-circuit |
| `chat.turn.error` | Turn exception (orchestrator or SSE) |
| `chat.tool.exec` | Each structured tool execution (name, ok, error) |
| `chat.inflight.busy` | Global inflight reject (`CHAT_BUSY`) |
| `chat.llm.empty_content` | Empty LLM content path (also legacy `chat_llm_empty_content_total`) |
| `chat.search.error` | AnySearch soft-fail |

**Never log:** full prompts, tool payloads, provider URLs, API keys, auth headers.

Suggested alerts (once scraped): stream 5xx; empty-content rate; chat busy rate vs starts.

---

## 7. Test commands

```powershell
cd C:\Users\WE\Projects\TRADINGWEB\backend
python manage.py test aiagents.tests_chat aiagents.tests_chat_orchestrator aiagents.tests_chat_api aiagents.tests_chat_gate_b aiagents.tests_chat_golden --settings=config.test_sqlite_settings -v 1
```

Golden fixtures: `backend/aiagents/fixtures/chat_golden/cases.json`.

---

## 8. Cross-links

- Design Appendix G (production enable) + Observability + K24/K28–K30
- Local dual process: `docs/LOCAL_DEV_RUNBOOK.md` → “Optional: dual process for AI chat”
- VPS dual units: `docs/DIRECT_VPS_DEPLOY.md` → “Install Systemd Services (main API + chat)”

---

## Gate C / PR9 checklist (implemented)

- [x] Golden fixtures + `tests_chat_golden.py` (PE, view IC, out-of-VN100, news, guarantee/suitability/execution, footers, injection, K28 IC misread, screen_stocks)
- [x] Safety regressions: hard-refuse vi/en; bare “nên mua” / “should I buy” allowed; ungrounded directional post-check
- [x] Observability: `chat_metrics.py` event names + thin hooks in orchestrator / quotas / LLM empty / search error / SSE error
- [x] Rollout runbook (this file): preconditions, staged enable, kill switch, rollback, verify, dual-process links
- [x] CI-safe mocks only (no live LLM/network required for golden suite)
- [x] `AI_CHAT_ENABLED` default remains **false**
- [x] No AnalysisRun handoff; isolation tests retained

**Residual / optional later**

- Prometheus exporters for the same event names
- Staged % traffic at the edge (product flag is still binary)
- Live VPS integration golden (marked optional; not required for CI)
- **Numeric PE/health bands vs real CLAW rows** — intentionally out of CI (mock-first); add `@pytest.mark.integration` when CLAW fixtures/tunnel exist (design PR9 “numeric bands” residual)
