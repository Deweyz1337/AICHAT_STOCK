# Handoff — TradingAgents quality focus (next sessions)

**Date:** 2026-07-10  
**Audience:** Human + coding agents continuing TRADINGWEB AI / TradingAgents work  
**Status:** Active handoff — read this **and** the focus doc before editing engine/UI AI paths  

---

## 1. What to read first (mandatory)

| Priority | File | Role |
|----------|------|------|
| **1 — FOCUS** | [`docs/TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md`](./TRADINGAGENTS_WORKFLOW_QUALITY_AND_EXTENSIBILITY.md) | **Canonical** as-is map, code-audit gaps (§4.2), free vs premium **data budget** (§4.2 J), indicators, AnySearch, industry proposal (§7), evidence needed (§11) |
| **2 — THIS FILE** | `docs/TRADINGAGENTS_QUALITY_HANDOFF.md` | Session goals, delta backlog, do/don’t, how to turn focus → implement plan |
| 3 — Optional | `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md` | SSI empirical findings + older phase roadmap (supporting) |
| 4 — Optional | `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md` | Prior implement checklist (many items already shipped — **do not rebuild**) |
| 5 — Optional | `TRADINGAGENTS_INTEGRATION_CONTEXT.md` | Deploy/env/Celery/local smoke |

**Rule:** Product/engineering decisions about free payload, brief size, peers, search, and “what free may carry” → **only** the focus doc (§4.2 J + header product decision). Do not invent a second budget policy in chat.

### 2026-07-10 execution update

P0 news-in-brief, observability, datapack cash-flow/peer normalization, and the
local free/premium evidence gate have now been executed. AnySearch was validated
against its official API and premium discovery expanded to 12 configurable
symbol-aware queries. The local SSI A/B completed through Django/Celery/Redis:
free DeepSeek V4 Flash (615.4 s, BUY) and premium selectable Grok 4.5 or GPT-5.5 with 2/2
debate rounds (534.9 s, Underweight). See
[`TRADINGAGENTS_DATAPACK_DB_AUDIT_2026-07-10.md`](./TRADINGAGENTS_DATAPACK_DB_AUDIT_2026-07-10.md)
for trace evidence and defects fixed. This is local-worktree evidence, not a
production deployment claim.

---

## 2. Session goals (next work)

Primary goals for upcoming sessions:

1. **Treat the focus doc as source of truth** for quality architecture (already largely implemented).  
2. **Execute delta work only** — gaps and proposals, not re-building pack/brief/variants/AnySearch client.  
3. When ready, **author a new implement plan** (new file under `docs/superpowers/plans/`) from this handoff + focus §4.2 H/J + §11 — not by cloning the 2026-07-09 plan wholesale.  
4. Enforce **free vs premium data budgets** on every pack/brief/search/peers change.

Non-goals for next sessions unless explicitly requested:

- Full TradingAgents rewrite  
- Production checkpoint resume  
- Parallel LangGraph analysts  
- Replacing CLAW with web search for prices/fundamentals  
- Scattering new “source of truth” docs that duplicate the focus file  

---

## 3. Already shipped (do not re-implement)

Confirm in code before coding; assume these exist unless proven otherwise:

| Area | Location (typical) |
|------|---------------------|
| CLAW data pack + stockstats `verified_snapshot` | `backend/aiagents/data_pack.py` |
| Pack cache | `backend/aiagents/pack_cache.py` |
| News prefetch: CLAW events → RSS → AnySearch → Google | `backend/aiagents/news_cache.py`, `news_sources.py` |
| AnySearch client (default **off** without env) | `backend/aiagents/anysearch_client.py` |
| Briefing node + `compiled_brief` + debate prefers brief | `backend/vendor/tradingagents/.../agents/briefing.py` |
| `short_debate_turn` cap | same |
| Graph variants: `legacy` / `brief_debate` / `full` / `slim` | `graph/setup.py`, `aiagents/graph_variant.py` |
| Free default `brief_debate`, premium `full` (same edges; rounds/models differ) | `graph_variant.py` |
| Free still runs **risk trio** (not slim) | `setup.py` `use_risk` |
| Analysts product: market + news + fundamentals (no social) | `aiagents/serializers.py` |
| Phase events / partial results / AI UI tab (partial) | `phase_events.py`, `partial_results.py`, `CompanyAiAnalysisSection.tsx` |
| CLAW SQL failures isolated with savepoints | `aiagents/db_safety.py` |

---

## 4. Delta backlog (ordered)

Respect **§4.2 J**: one free-facing expansion at a time; measure free completion + p95 after each.

### P0 — High leverage, low topology risk

| ID | Work | Focus ref | Notes |
|----|------|-----------|--------|
| **P0.1** | Inject **news bullets** into `compile_research_brief` | §4.2 A, §4.2 J | Free K≤5–8; premium higher; include `data_quality` / anysearch meta; hard max chars; unit tests |
| **P0.2** | **Observability:** tool_call count + phase timing + brief length | §4.2 B, §4.1, §11.1 | Do not claim “1 market LLM call” without data |
| **P0.3** | Document or **align** `services` snapshot vendor labels vs `runtime.build_tradingagents_config` | §4.2 C | Prefer code align *or* explicit “snapshot = intent, runtime wins” |

### P1 — Free reliability

| ID | Work | Focus ref | Notes |
|----|------|-----------|--------|
| **P1.1** | Attribute free timeouts: Bull/Bear vs **risk trio** vs funda wall | §4.2 D | Free `brief_debate` still has Aggressive/Neutral/Conservative |
| **P1.2** | If needed: slim risk path or `AI_GRAPH_VARIANT=slim` policy | §2.3, §4.2 D | Feature flag / profile; measure first |
| **P1.3** | Per-tier `BRIEF_MAX_CHARS` / pack caps in code + tests | §4.2 J | Avoid magic numbers scattered |

### P2 — Industry / peers (proposal only today)

| ID | Work | Focus ref | Blocker |
|----|------|-----------|---------|
| **P2.0** | Spike: CLAW profile ICB + peer selection query/API | §7, §11.3 | **Required before P2.1** |
| **P2.1** | Phase A: tiny peer table in pack/brief + debate prompt bullets | §7.3 | Free 0–2 peers; premium 3–5 |
| **P2.2** | Phase B: industry analyst node **premium-only** | §7.4 | Never on free |
| **P2.3** | Phase C: schema fields `industry_view` etc. | §7.5 | After product wants filter/compare |

### P3 — Later / optional

- AnySearch **enable on VPS** only when key + quota + non-fatal already OK (code wired; default off)  
- Pack cache / cost dashboards polish  
- Checkpoint resume (multi-week; not default next sprint)  
- Memory / past_context audit (keep off free until stable)  

---

## 5. Free vs premium data budget (copy for agents)

**Shared:** decision schema, CLAW prices/fundamentals truth, phase events, search never overrides CLAW numbers.  

**Not shared:** payload thickness.

| Knob | Free (target) | Premium (target) |
|------|---------------|------------------|
| Brief tokens | ~1000–1200 | ~1500–2000 |
| News bullets in brief | 5–8 | 10–12 |
| Peers | 0–2 | 3–5 |
| AnySearch queries | 0–1 | 12 default (configurable) |
| Statement quarters | ~4 | up to ~8 |
| Industry LLM node | **No** | Optional |
| Graph | `brief_debate` (+ risk 1 round) | `full` (more rounds/models) |

**Do not** mirror premium pack onto free “for fairness”.  
**Do** measure free completion after every free pack expansion.  

Full text: focus doc **§4.2 J**.

---

## 6. Turning the focus doc into an implement plan

When creating `docs/superpowers/plans/YYYY-MM-DD-….md`:

1. **Done vs Todo table** (section 3 above + focus §4.2).  
2. **DAG** P0 → P1 → P2 with blockers (P2.0).  
3. Each task: files, free/premium caps, tests, rollback (flag/env), DoD.  
4. **Out of scope** list (checkpoint, parallel analysts, rebuild AnySearch, etc.).  
5. **Evidence** from focus §11 or explicit assumptions.  
6. Estimates as **delta only** (many 2026-07-09 plan items already shipped).  

Checklist detail: prior chat summary — “Từ quality doc → implement plan” (definition of done, observability first, config knobs, UI honesty).

---

## 7. Data the next session may still need

From focus **§11** — minimum before locking P1 claims:

| # | Item | Safe to share |
|---|------|----------------|
| 1–6 | One free + one premium Celery run: brief length, essay lengths, phase timings, **tool_call counts**, decision_label, data_quality | Yes (redact secrets) |
| 7–11 | VPS `/etc/tradingweb/backend.env` **keys only**; Redis/Celery up?; AnySearch enabled? | Keys only — no secret values |
| 12–13 | CLAW profile keys + peer query feasibility | Yes |

Do not paste full `backend.env`, API keys, or huge prompt dumps into the repo.

---

## 8. Agent working rules

1. Open **focus doc** + **this handoff** before coding.  
2. Prefer small PRs: one lever per change (e.g. news-in-brief only).  
3. Match existing patterns: `safe_db_call` for optional CLAW, non-fatal AnySearch, `graph_variant` rollback.  
4. Tests: unit for brief size/caps; existing `aiagents.tests` patterns.  
5. UI: capabilities matrix must not advertise unshipped free features.  
6. Do not commit secrets; rotate if any appear in examples/logs.  
7. Update the **focus doc** changelog when as-is status changes (Gap → As-is). Prefer not creating parallel “source of truth” docs.  

---

## 9. Quick code entry points

| Task | Start here |
|------|------------|
| News in brief | `backend/vendor/tradingagents/tradingagents/agents/briefing.py` → `compile_research_brief` |
| Prefetch news rows | `backend/aiagents/news_cache.py`, `runtime.py` (prefetch before graph) |
| Pack / indicators | `backend/aiagents/data_pack.py` |
| Tier → variant | `backend/aiagents/graph_variant.py` |
| Graph wiring | `backend/vendor/tradingagents/tradingagents/graph/setup.py` |
| AnySearch | `backend/aiagents/anysearch_client.py` + settings `ANYSEARCH_*` |
| Profile seed rounds | `backend/aiagents/management/commands/seed_ai_model_profiles.py` |

---

## 10. Suggested first actions for the next agent

1. Re-read focus doc §4.2 (A–J) and §4.2 J budgets.  
2. Implement **P0.1** (news bullets in brief, tier K) + tests.  
3. Add or document **P0.2** metrics (tool_call / brief length) if missing.  
4. If user wants a formal plan file: write `docs/superpowers/plans/2026-07-10-tradingagents-quality-delta.md` from §4–6 of this handoff.  
5. Only after P0 + CLAW peer spike: Phase A peers.  

---

## 11. Changelog (this handoff)

| Date | Note |
|------|------|
| 2026-07-10 | Initial handoff: focus = QUALITY_AND_EXTENSIBILITY; delta backlog P0–P3; free/premium budget; plan conversion notes |
| 2026-07-10 | Local execution: official AnySearch integration, premium 12-query planner, free/premium SSI Celery A/B, evidence-first news fix, model policy and 2/2 premium rounds |
