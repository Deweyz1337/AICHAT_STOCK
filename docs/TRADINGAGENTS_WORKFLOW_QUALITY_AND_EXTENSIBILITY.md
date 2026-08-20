# TradingAgents — Workflow gốc vs TRADINGWEB, chất lượng, indicator, AnySearch, mở rộng debate ngành

> **Canonical focus document** for: as-is quality map, free vs premium **data budget**, indicators, AnySearch, industry/peers roadmap, and post-code-audit gaps.  
> Other files (IMPROVEMENT_ADVICE, implement plan) are supporting; **prefer this file** when deciding what free/premium may carry and what not to ship.  
> **Next-session agent handoff (delta backlog + working rules):** [`docs/TRADINGAGENTS_QUALITY_HANDOFF.md`](./TRADINGAGENTS_QUALITY_HANDOFF.md)

**Date:** 2026-07-09  
**Revised:** 2026-07-10 (canonical focus + free/premium budget locked)  
**Scope:** So sánh logic workflow giữa bản gốc Tauric Research và bản tích hợp TRADINGWEB; cách tính indicator; trạng thái AnySearch; free vs premium payload budget; hướng thêm debate nghiệp vụ ngành / triển vọng / đối thủ.

**Related docs (secondary):**

- `docs/TRADINGAGENTS_WORKFLOW_IMPROVEMENT_ADVICE.md` — SSI findings + phase roadmap (why / order of work)  
- `docs/superpowers/plans/2026-07-09-tradingagents-workflow-and-ai-ui.md` — task checklist implement  
- `docs/FREE_TIER_LLM_BACKEND_ANALYSIS.md` — free model probe / proxy limits  
- `TRADINGAGENTS_INTEGRATION_CONTEXT.md` — deploy / env handoff  
- `docs/TRADINGAGENTS_DATAPACK_DB_AUDIT_2026-07-10.md` — live PostgreSQL coverage, run history, peer rules, and local implementation evidence

**Code anchors:**

| Layer | Path |
|-------|------|
| Bản gốc (reference) | `C:\Users\WE\PyCharmMiscProject\TradingAgents\TradingAgents` |
| Vendor engine | `backend/vendor/tradingagents/` |
| Product runtime | `backend/aiagents/` (data_pack, news, AnySearch, graph_variant, runtime) |
| CLAW data | `backend/clawdata/ai_services.py` |

### Document map (focus here)

| § | Content |
|---|--------|
| **§1–3** | Gốc vs TRADINGWEB quality map |
| **§4–4.2** | Audit hooks + **code audit gaps** + **§4.2 J free/premium data budget** |
| **§5** | Indicator / stockstats pack |
| **§6** | AnySearch status |
| **§7** | Industry / peers roadmap (**proposal**) |
| **§8–9** | Summary + code map |
| **§11** | Evidence still needed |

### How to read status labels

| Label | Meaning |
|-------|---------|
| **As-is (shipped)** | Present in product code paths used by Celery / `run_tradingagents_analysis` |
| **Prompt policy** | Instructed in LLM prompts; not hard-enforced by code |
| **Proposal** | Design only — not implemented in `data_pack` / graph yet |
| **Gap** | Documented aspiration or audit finding that code does **not** fully meet yet |

### Product decision — free vs premium **data budget** (locked)

| Decision | Choice |
|----------|--------|
| Shared **decision contract** | Same structured outputs, `data_quality`, phase events, CLAW as price/funda truth |
| Shared **fat payload** for free + premium | **No** — free has hard caps; premium may carry richer evidence |
| Why | Free models + proxy limits + debate/risk LLM turns → extra context raises **502 / timeout / extra tool calls / worse noise** |
| How to differentiate | `model_tier` / profile knobs: pack size, brief max, news K, peers K, AnySearch queries, rounds, optional nodes — **not** two unrelated products |
| Gate | After every free pack expansion: measure **completion rate** + **p95 latency** before next expansion |
| Detail | Full note in **§4.2 J** (primary design section for this decision) |

**One-line rule:** free = reliable VN-true short path; premium = deeper adversarial + richer evidence under higher call/context budget — **same contract, not equal payload**.

---

## 1. Bản gốc thiết kế gì?

Workflow gốc (Tauric `TradingAgents`) là multi-agent **tuần tự** (LangGraph), không phải parallel analysts như một số sơ đồ marketing gợi ý:

```text
START
  → Analysts (market / social / news / fundamentals) + tool loops
  → Bull ↔ Bear  (count >= 2 * max_debate_rounds → Research Manager)
  → Research Manager
  → Trader
  → Aggressive ↔ Conservative ↔ Neutral  (count >= 3 * max_risk_discuss_rounds → PM)
  → Portfolio Manager
  → END
```

### 1.1 Triết lý chất lượng của gốc

| Trục | Cách gốc đạt chất lượng |
|------|-------------------------|
| **Evidence** | LLM **tự gọi tool** (yfinance / Alpha Vantage / FRED / news / social…) trong vòng lặp |
| **Adversarial depth** | Bull/Bear và risk 3 phía **nhét full essay** các analyst vào một prompt |
| **Decision structure** | Research Manager / Trader / Portfolio Manager dùng Pydantic schema + structured invoke |
| **Scope thị trường** | US/global-first (data vendor + macro FRED + social Reddit/Stocktwits) |

### 1.2 Gốc **không** có (so với TRADINGWEB)

- CLAW / VN data pack deterministic  
- Briefing compiler (`compiled_brief`)  
- Graph variant free/premium (`brief_debate` / `full` / `slim` / `legacy`)  
- `market_rules` VN (T+2, biên độ, foreign room…)  
- Prefetch news VN + AnySearch  
- Partial result streaming / phase events / Django quota-entitlement  

---

## 2. TRADINGWEB đã chỉnh gì — mấu chốt ảnh hưởng chất lượng

### 2.1 Data plane (mấu chốt #1 — factual quality)

| | Gốc | TRADINGWEB |
|--|-----|------------|
| Giá / chỉ báo | Tool fetch; LLM chọn indicator | **CLAW OHLCV** + pack indicator cố định |
| Fundamentals | Statement tools lớn | Pack slim theo tier (số quý / field quan trọng) |
| News | Global tools | Prefetch VN (events / RSS / Google) + **AnySearch** (capped, optional) |
| Macro | FRED-centric | **VN macro pack** (FRED optional) |
| Ràng buộc TT | Yếu / không có | `market_rules` trong config run |

**Vì sao quan trọng:** “Đúng số” (close, RSI, SMA200, BCTC) gần như **không đến từ debate**, mà từ **một nguồn truth ổn định**. Dual-path indicator (tool vs snapshot) từng gây mâu thuẫn im lặng trên SSI run — pack + “prefer snapshot” là hướng fix đúng.

| Kỳ vọng | Rủi ro |
|---------|--------|
| Factual accuracy trên cổ phiếu VN **tăng** so với gốc | Pack sai/thiếu → cả graph “tự tin sai”; brief cắt field quan trọng → mất evidence |

**Code:** `backend/aiagents/data_pack.py`, `runtime.build_tradingagents_config` (`vn_data_pack`, `data_vendors: claw`).

---

### 2.2 Prompt architecture debate (mấu chốt #2 — reliability + free quality)

**Gốc** (`bull_researcher.py` / `bear_researcher.py`):

```text
prompt += full market_report + sentiment + news + fundamentals + history
```

Đây vừa là “vũ khí” narrative của gốc, vừa là nguyên nhân free-tier timeout/502: essay fundamentals nhiều quý + history multi-round nổ context.

**TRADINGWEB:**

1. Node **Briefing** → `compiled_brief` (~1000–1500 tokens): pack + excerpt analyst ngắn  
2. Bull/Bear/Risk/Manager/Trader/PM dùng `get_debate_research_context()` → **ưu tiên brief**, fallback full essay (legacy)  
3. `short_debate_turn` cap ~1200 chars / lượt debate  

| Loại chất lượng | Hướng so với gốc full-dump |
|-----------------|----------------------------|
| Hoàn thành run (free) | **Tăng mạnh** |
| Narrative giàu chi tiết | Có thể **giảm** trên free |
| Decision “đủ fact rồi cãi” | Giữ được *nếu* brief giữ snapshot + key funda + news |
| Debate history phình | **Kiểm soát tốt hơn** |

**Đổi triết lý:** gốc = agent đọc full dossier; ta = agent đọc executive brief rồi cãi.

**Code:**  
`backend/vendor/tradingagents/tradingagents/agents/briefing.py`  
`.../researchers/bull_researcher.py`, `bear_researcher.py`, risk debators, managers, trader.

---

### 2.3 Graph topology variants (mấu chốt #3 — depth vs cost)

Gốc: **một topology** (luôn bull/bear + full risk).

TRADINGWEB (`graph/setup.py` + `aiagents/graph_variant.py`):

| Variant | Topology | Dùng khi |
|---------|----------|----------|
| `legacy` | như gốc, **không** briefing | A/B / rollback |
| `brief_debate` | analysts → **briefing** → bull/bear → … → risk | **free default** |
| `full` | **cùng edges** với `brief_debate`; depth = rounds/models | **premium** |
| `slim` | briefing → manager → trader → PM (**bỏ** bull/bear/risk) | emergency latency |

**Lưu ý quan trọng:**

- `full` **không** thêm node “premium-only”.  
- Free vs premium khác thật sự chủ yếu ở: **model**, **`max_debate_rounds` / `max_risk_discuss_rounds`**, **độ dày pack / AnySearch queries**, không phải “hai triết lý graph khác hẳn”.  
- Free `brief_debate` **vẫn chạy risk 3 agent** (1 round theo profile) — **không** phải manager-only. Muốn bỏ risk: `AI_GRAPH_VARIANT=slim`.

**Code:**  
`backend/vendor/tradingagents/tradingagents/graph/setup.py`  
`backend/aiagents/graph_variant.py`  
Default env: `AI_GRAPH_VARIANT` (empty → resolve theo tier).

---

### 2.4 Analyst set & tool loop (mấu chốt #4 — latency + noise)

| | Gốc (default) | TRADINGWEB product |
|--|---------------|---------------------|
| Analysts | market + **social** + news + fundamentals | market + news + fundamentals (**bỏ social**) |
| Market loop | LLM tool-chase nhiều calls rồi mới viết report | Prompt: **ưu tiên pack**; tool chỉ khi thiếu |
| Fundamentals | Comprehensive + tools nặng | Prefer pack; slim statements |

Social US-centric trên VN thường noise/trống → bỏ là hợp product (trừ khi có nguồn sentiment VN tốt).

Tool loop gốc tạo cảm giác “research sâu” nhưng wall-time market phần lớn là **tool fan-out**, không phải reasoning. Prefetch: **ít rác tool, synthesis ổn định hơn**.

**Code:** serializers default `analysts = ["market", "news", "fundamentals"]`; vendor `market_analyst.py` / `fundamentals_analyst.py` / `news_analyst.py` prompts “prefer prefetched”.

---

### 2.5 Structured decision path (gần như giữ nguyên)

Gốc đã có schema Research Manager / Trader / PM.  
TRADINGWEB **không viết lại** triết lý quyết định; chỉ:

- feed context gọn hơn (brief)  
- map signal → `BUY/HOLD/SELL` ở Django (`parse_decision_label`) — **lossy** so với 5-tier rating trong graph  

→ Chất lượng “có cấu trúc quyết định” kế thừa gốc; phần có thể tụt là **độ chi tiết luận chứng** (do brief), không phải mất schema.

---

### 2.6 Product shell (usable quality, không phải alpha reasoning)

Celery, quota, entitlements, phase events, partial `report_sections`, i18n UI:

- **Không** làm HOLD/BUY “thông minh hơn”  
- **Có** làm quality *perceived*: thấy section sớm, re-run, đúng ngôn ngữ, fail rõ  

Checkpoint resume (vendor có code) hiện **tắt** trong runtime — ảnh hưởng ops reliability, không đổi logic một run sạch.

---

## 3. Bản đồ chất lượng — gốc vs TRADINGWEB

```text
                    GỐC                          TRADINGWEB
Evidence source     LLM tools (global)     →     CLAW pack + capped search (VN)
Analyst essays      full dump downstream   →     brief + short turns
Adversarial depth   always full multi-agent→     free: brief_debate 1-round
                                                 premium: full + stronger models
Local fitness       weak for VN            →     market_rules + VN news/macro
Reliability free    fragile (prompt bloat) →     designed for completion
Narrative richness  high when model strong →     free lower; premium comparable
Factual numbers     tool race / conflict   →     single snapshot preferred
```

### 3.1 Kỳ vọng thực tế

| Loại | Free (`brief_debate`) vs gốc full dump | Premium (`full` + strong model) vs gốc |
|------|----------------------------------------|----------------------------------------|
| Đúng số liệu VN | **Tốt hơn gốc** (CLAW) | **Tốt hơn gốc** |
| Độ “cãi nhau” / counterargument | **Thấp hơn** (brief + 1 round) | **Gần gốc hoặc hơn** nếu rounds/model tốt |
| Độ dài / research note | **Thấp hơn** | **Tương đương / hơn** (context sạch hơn) |
| Tỷ lệ chạy xong | **Cao hơn rõ** | Cao (premium gốc vốn ổn) |
| Phù hợp T+2 / biên độ / room | **Cao hơn** | **Cao hơn** |

### 3.2 Ba điểm tạo khác biệt chất lượng lớn nhất

1. **CLAW data pack + market rules VN** — đổi *truth* và *fitness* thị trường.  
2. **Briefing + debate context gọn** — đổi *prompt architecture* (+reliability free; có thể −narrative nếu brief mỏng).  
3. **Tiered depth (model/rounds/pack)**, không phải hai graph triết lý khác hẳn.

Những thứ “trông lớn” nhưng ít đổi alpha: UI timeline, partial stream, Celery, i18n.

Những thứ gốc mạnh mà ta cố ý nới/bỏ: full-dossier debate, social analyst US, tool-first research — đúng cho VN + free models, **phải bù bằng brief chất lượng**.

---

## 4. Các mấu chốt nên soi khi audit chất lượng sâu hơn

1. **Brief có giữ decision-critical facts không?**  
   **As-is:** snapshot subset (close, SMA50/200, RSI, MACD, ATR, boll mid, …) + funda key + macro + analyst excerpts (~400 chars each).  
   **Gap:** `compile_research_brief` does **not** inject 3–7 dated news bullets from `prefetched_rows` — news reaches debate mainly via short `news_report` excerpt (or legacy full essays).  
   Target (not shipped): explicit news bullets + `data_quality` flags inside the brief.

2. **Analysts còn viết essay dài để làm gì?**  
   Nuôi UI partial results; downstream **ưu tiên** brief, không full essay.  
   Tool-chase / essay quá dài → tốn $ & latency không tăng decision quality tương xứng.

3. **Free vẫn chạy risk 3 agent** — **as-is** on `brief_debate` / `full`. Nếu free timeout, lever tiếp theo: slim **risk** path, `AI_GRAPH_VARIANT=slim`, hoặc giảm rounds — không chỉ soi Bull/Bear.

4. **Premium “full” vs gốc** = adversarial structure + cleaner VN evidence; nếu brief cắt quá tay, premium cũng “cãi trên abstract”.

5. **Memory / past lessons** (vendor `memory.py`) — chưa validate trong product path; free dễ ô nhiễm context. Prefer **off** until free path is stable.

6. **Checkpoint resume** — multi-week workstream; không phải “bật flag là xong”.

### 4.1 Hướng đo tiếp (engineering)

| Hướng | Mục tiêu |
|-------|----------|
| Trace 1 run (FPT/SSI) | Dump size `market_report` / `compiled_brief` / debate turns — brief đang cứu hay cắt mất evidence |
| Tool-call rate after pack | Count Market `tool_calls` when pack is full — prove or disprove “~1 synthesis LLM call” |
| A/B topology | `legacy` vs `brief_debate` vs `slim` **cùng model + cùng pack** — tách architecture khỏi model |
| Free timeout attribution | Separate failures: Bull/Bear vs risk trio vs fundamentals wall time |

---

## 4.2 Code audit notes (2026-07-09) — bổ sung bắt buộc khi đọc doc này

Cross-check against: `briefing.py`, `data_pack.py`, `runtime.py`, `services.py`, `news_cache.py`, `anysearch_client.py`, `graph_variant.py`, `setup.py`, `seed_ai_model_profiles.py`, `market_analyst.py`.

### A. Brief does not yet carry news bullets (**Gap** → backlog P0 quality)

| Item | Detail |
|------|--------|
| **Finding** | `compile_research_brief()` builds market snapshot JSON, fundamentals, macro, and short analyst excerpts only. No loop over `vn_news.prefetched_rows` / pack news. |
| **Impact** | Debate “on news” is weak unless the news **analyst essay** excerpt is good. Industry/outlook Phase A will underperform if we only tweak Bull/Bear prompts. |
| **Recommended fix** | Inject top-K dated bullets (title, source, date, URL) + `data_quality.anysearch` into brief; hard truncate. |
| **Tests** | Unit: brief contains N bullets when prefetched_rows present; size still ≤ `BRIEF_MAX_CHARS`. |

### B. Prefetch “eliminates tool loops” is **prompt policy**, not a hard guarantee (**Prompt policy**)

| Item | Detail |
|------|--------|
| **Finding** | Market/fundamentals/news analysts still `bind_tools(...)`. Prompts say prefer pack / snapshot; tools remain available. |
| **Impact** | SSI-style multi-round tool chase can still happen if the model ignores the pack or pack fields look empty. |
| **Do not claim** | “Market is always 1 synthesis call” without measuring post-pack tool_call counts. |
| **Hardening options** | (1) Log tool_call counts per phase; (2) optional config to strip tools when pack completeness score is high; (3) golden run fixtures. |

### C. Config snapshot vs runtime vendor map (**As-is nuance**)

| Key | `services.py` config_snapshot (intent labels) | `runtime.build_tradingagents_config` (actual run) |
|-----|-----------------------------------------------|-----------------------------------------------------|
| `data_vendors.macro_data` | often `"claw"` | **`"default"`** (FRED-capable tool path optional) |
| `data_vendors.news_data` | `"claw_events_and_vn_rss"` | **`"claw"`** |
| `data_vendors.prediction_markets` | `"claw"` | **`"default"`** |
| Product news truth | — | Django **prefetch** (`prefetch_news_rows_for_run`) + `vn_news.prefetched_rows`, not the snapshot label string |

**Implication:** Onboarding must read **runtime.py**, not only the snapshot written at create-run. VN macro still arrives via **data pack** (`market_context` / `macro_markdown`); tool vendor `"default"` does not mean “no VN macro”.

### D. Free path still includes full risk trio (**As-is**)

| Item | Detail |
|------|--------|
| **Finding** | `brief_debate` and `full`: `use_risk=True` → Aggressive / Neutral / Conservative after Trader. Only `slim` skips bull/bear/**and** risk. |
| **Seed** | Free profiles inherit `AI_MAX_DEBATE_ROUNDS` / `AI_MAX_RISK_DISCUSS_ROUNDS` (settings default **1**). Premium seed forces **2 / 2**. Env can raise free rounds above 1. |
| **Implication** | Free timeout debugging must include risk phase, not only Bull/Bear. |

### E. Debate history is capped per turn, not globally (**As-is**)

| Item | Detail |
|------|--------|
| **Finding** | `short_debate_turn` caps each argument (~1200 chars); `history` still concatenates every turn. |
| **Implication** | Premium multi-round still grows context; better than full essays, not a hard global bound. |

### F. Snapshot fields in brief ⊂ pack FIXED_INDICATORS (**As-is**)

| Item | Detail |
|------|--------|
| **Pack** | `close_10_ema`, `close_50_sma`, `close_200_sma`, `macd`, `macdh`, `rsi`, `boll`, `boll_ub`, `boll_lb`, `atr`, `vwma` |
| **Brief JSON subset** | date, close, volume, ema10, sma50/200, rsi, macd, macdh, boll, atr (no boll bands / vwma in brief keys list) |
| **Implication** | Debate may not “see” band edges/vwma unless analyst essay or tool fills them. |

### G. Industry / peers (**Proposal only** — §7)

| Item | Detail |
|------|--------|
| **Finding** | No `peers`, `industry_pack`, or ICB peer table in `data_pack.py`. Bull/Bear prompts are generic (growth/moat/news), not mandatory industry/peer axes. |
| **Dependency** | Phase A needs CLAW profile fields + a peer selection query (same ICB / comparable mcap) before prompt work matters. |
| **Order** | Prefer news-in-brief (gap A) and pack completeness before peer/industry expansion. |

### H. Priority after this audit (engineering order)

```text
1. News bullets → compile_research_brief (+ tests) — free cap N≤5–8; premium higher
2. Measure tool_call rate with full pack (Market/News/Funda)
3. Align docs/onboarding on runtime vs snapshot vendors (or align code)
4. Free reliability: risk load / slim levers if timeouts remain
5. Phase A peers + brief sections + debate bullets (free 0–2 peers; premium 3–5)
6. Phase B industry analyst (premium-only) only if narrative still thin
   (never add Phase B node on free — see §4.2 J)
```

### I. Open data / evidence still needed (for the next quality pass)

See §11 — items the team should collect before claiming free/premium quality parity or finishing industry debate.

### J. Free vs premium data budget — do **not** push “more data” equally (**Primary design note — focus**)

> **Read this section before expanding packs, news, peers, or search for free tier.**  
> Canonical answer to: *“Có nên chia logic free vs premium khi đưa nhiều dữ liệu?”* → **Có: chia budget/payload; không chia triết lý quyết định.**

**Lưu ý quan trọng:** Đưa **quá nhiều** dữ liệu (full statements, long news dumps, peers table lớn, multi-query AnySearch, industry essay…) vào **cùng** graph free có nguy cơ:

| Failure mode | Vì sao free dễ vỡ hơn |
|--------------|------------------------|
| **Context length / 502 / timeout** | Free models + proxy limits (see `FREE_TIER_LLM_BACKEND_ANALYSIS.md`); debate + **risk trio** already consume turns |
| **Extra LLM calls** | Fat context → model tool-chases or re-summarizes; multi-round history still concatenates |
| **Worse decisions** | Noise drowns the brief; free loses the reliability win of briefing |
| **Cost / quota** | Free tiers have low daily/monthly concurrent limits; wasted calls hurt users first |

**As-is (already differentiated somewhat):**

| Lever | Free (typical) | Premium (typical) |
|-------|----------------|-------------------|
| Graph variant | `brief_debate` | `full` (same edges; deeper rounds) |
| Debate / risk rounds | seed default **1** (`AI_MAX_*`) | seed **2 / 2** |
| Models | free slots (`AI_FREE_MODEL_*`) | stronger quick/deep |
| Fundamentals pack | fewer quarters in pack builder | up to 8 quarters |
| AnySearch queries | **1** (if enabled) | **12 default, configurable** |
| Risk trio | **still on** (1 round) | on (2 rounds) |

**Recommendation — yes, split logic by tier (shared contract, different budgets):**

| Layer | Free / Standard | Premium |
|-------|-----------------|---------|
| **Truth pack** | Same *schema* (snapshot + key funda + macro flags) | Same schema, richer optional fields |
| **Payload size** | Hard caps: slim quarters, top **N≤5–8** news bullets, **0–2** peers, short excerpts | Higher N: more bullets, 3–5 peers, optional industry analyst |
| **Brief** | Target **≤~1k–1.2k tokens**; no raw statement dumps | Up to ~1.5k+; optional extra sections |
| **Analyst essays** | Short / UI-oriented; do not feed full essay to debate | Longer OK for UI; debate still on **brief** |
| **Tools** | Prefer pack-only; strip or strongly discourage tools when pack complete | Optional 0–1 tools if pack incomplete |
| **Search** | 0–1 AnySearch query; fail open | 1–3 queries; still non-fatal |
| **Adversarial depth** | Keep brief_debate **or** slim risk if p95 timeouts | Keep multi-agent + more rounds |
| **Industry / peers (§7)** | Phase A **only** (tiny peer table in brief) — **no** extra LLM industry node | Phase A + optional Phase B industry analyst |

**Do not:**

- Mirror premium pack thickness onto free “for fairness”.  
- Add industry analyst + fat AnySearch + full funda to free in one step.  
- Grow `compiled_brief` without a **per-tier max_chars** and tests.  
- Assume more context ⇒ better free quality (often the opposite under free model limits).

**Do:**

- Keep **one decision contract** (structured PM/Trader fields, `data_quality`, phase events).  
- Differentiate **budget knobs** (chars, rows, rounds, models, optional nodes) via `model_tier` / profile / `graph_variant`.  
- Measure free p95 latency + completion rate after every pack expansion (news-in-brief, peers, etc.).  
- Prefer **one** high-value free addition at a time (e.g. news bullets **before** peers **before** industry node).

**Product framing:** Free = *reliable, VN-true, short path*; Premium = *deeper adversarial + richer evidence under higher call/context budget* — not two unrelated products, but **not** equal payload.

**Suggested numeric budgets (targets for implement — adjust after measure):**

| Knob | Free / Standard | Premium |
|------|-----------------|---------|
| Brief max (approx tokens) | 1000–1200 | 1500–2000 |
| News bullets in brief | 5–8 | 10–12 |
| Peers in pack/brief | 0–2 | 3–5 |
| AnySearch queries / run | 0–1 | 12 default (configurable) |
| Statement quarters in pack | ~4 | up to ~8 |
| Industry LLM node | **No** | Optional (Phase B) |
| Expansion rule | +1 free feature → measure completion/p95 → only then next | Can stack more evidence if latency OK |

---

## 5. Indicator — hiện tại tính thế nào?

### 5.1 Path chính (product): prefetch một lần trong data pack

**File:** `backend/aiagents/data_pack.py` — `_compute_indicators_from_ohlcv`

Luồng:

1. OHLCV từ CLAW: `get_ai_ohlcv(symbol, start, end)` — lookback mặc định **~260 ngày**.  
2. Chuẩn hóa cột → DataFrame (`Date/Open/High/Low/Close/Volume`).  
3. Lọc `Date <= analysis_date`.  
4. Bọc **`stockstats.wrap()`**, lấy bộ **FIXED_INDICATORS**:

```text
close_10_ema, close_50_sma, close_200_sma,
macd, macdh, rsi,
boll, boll_ub, boll_lb, atr, vwma
```

5. Ghi vào pack:
   - `verified_snapshot` — nến + indicator **dòng cuối** (source of truth cho số)  
   - `indicator_series_tail` — ~15 phiên gần nhất  
   - `market_markdown` đưa vào context LLM  

Market analyst được prompt: **ưu tiên pack**; chỉ tool-call nếu pack thiếu field. Nếu tool conflict với snapshot → ưu tiên snapshot.  
**Status:** **prompt policy** — tools remain bound; zero tool-calls is not enforced when the pack is complete (see §4.2 B).

### 5.2 Path phụ (LLM vẫn gọi tool)

Config runtime (`build_tradingagents_config`):

```text
data_vendors.technical_indicators = claw
tool_vendors.get_indicators = claw
```

→ `get_claw_indicators` (vendor `dataflows/claw_adapter.py`) cũng dùng **stockstats** trên OHLCV CLAW — cùng thư viện, nhưng **không** phải path “tính một lần đã precompute”.

### 5.3 Không dùng (trên happy path VN)

- Không lấy indicator “có sẵn” từ bảng DB CLAW (tính on-the-fly từ OHLCV).  
- Không Alpha Vantage / yfinance trên path product (trừ khi đổi vendor config).  

**Tóm lại:** path chính = một lần tính deterministic bằng **pandas + stockstats** trên OHLCV CLAW → `verified_snapshot`. Path tool vẫn có thể chạy song song nếu LLM gọi tool.

---

## 6. AnySearch — đã dùng chưa?

### 6.1 Code: đã wire sẵn

| Bước | File | Hành vi |
|------|------|---------|
| Client | `backend/aiagents/anysearch_client.py` | POST search API (default base `https://api.anysearch.dev/v1/`) |
| Prefetch news | `news_cache.collect_news_rows_from_sources` | Gọi `fetch_anysearch_rows_for_run` |
| Merge precedence | Cùng module | **CLAW events → RSS → AnySearch → Google News** |
| Runtime | `runtime` trước khi chạy graph | Prefetch news; meta `anysearch` |

Budget query (`anysearch_queries_for_run`):

| Tier | Queries |
|------|---------|
| Free | 1 — `{ticker} {name} chứng khoán` (hoặc `{ticker} chứng khoán Việt Nam`) |
| Premium | tới 3 — thêm tin tài chính / tên công ty |

Fail **non-fatal**: lỗi API không crash run; quality `error` / `partial`.

Tests: `backend/aiagents/tests.py` (normalize, merge, failure non-fatal).

Capabilities UI: `graph_variant_features` advertise `anysearch` trong `news_sources` **khi** enabled + có key (không phải live health probe).

### 6.2 Runtime thực tế: thường chưa bật

`backend/config/settings.py`:

```text
ANYSEARCH_ENABLED  default = false
ANYSEARCH_API_KEY  default = ""
ANYSEARCH_BASE_URL optional override
```

`anysearch_enabled()` = `ENABLED` **và** có API key.  
Không set env → meta quality = **`disabled`**, không gọi API.

### 6.3 Bật AnySearch

```env
ANYSEARCH_ENABLED=true
ANYSEARCH_API_KEY=...
# optional:
# ANYSEARCH_BASE_URL=https://api.anysearch.dev/v1/
```

Restart Celery worker (`aiagents` queue) sau khi đổi env. Kiểm tra meta prefetch / log; UI feature list có thể hiện anysearch khi configured.

**Tóm lại:** implement + test xong; **production chỉ “đang dùng” khi env bật đúng**.

---

## 7. Mở rộng debate: nghiệp vụ ngành, triển vọng ngành, đối thủ

### 7.1 Nguyên tắc

Tách **evidence (data)** và **argument (debate roles)**.  
Không chỉ sửa prompt Bull/Bear kiểu “hãy nói về ngành” nếu không có fact — model sẽ hallucinate.

**Status (code audit):** Entire §7 is **proposal**. No industry/peer pack fields, no industry analyst node, no schema `industry_view` fields in product path yet. Prerequisite: CLAW profile + peer selection data (see §4.2 G, §11).

### 7.2 Kiến trúc đề xuất

```text
[Prefetch]  industry_pack + competitor_pack + news/AnySearch
     ↓
[Analyst optional]  industry_report / competitive_report
     ↓
[Briefing]  sections: business model, industry outlook, peers
     ↓
[Bull / Bear / Risk]  cãi trên 3 trục, dùng brief (không full essay)
     ↓
[Research Manager / PM]  structured fields optional
```

### 7.3 Phase A — Nhanh, ít đụng graph (ưu tiên implement trước)

**Mục tiêu:** debate “có nói” về ngành/đối thủ trên evidence gọn.

1. **Mở rộng data pack** (`data_pack.py` / CLAW profile):
   - `get_ai_company_profile`: ICB/sector, mô tả (nếu có).  
   - Peers: cùng ngành (ICB gần nhất), cap tương đương — top 3–5 ticker.  
   - Mỗi peer: close + vài ratio (P/E, ROE, margin nếu có).

2. **AnySearch queries thêm** (khi bật), ví dụ:
   - `{ticker} triển vọng ngành`  
   - `{sector} Việt Nam 2025 2026`  
   - `{ticker} cạnh tranh {peer1}`  
   Cap theo tier (free 1–2, premium 3–5).

3. **`compile_research_brief`** thêm section cố định:
   - `## Business / industry`  
   - `## Industry outlook (facts only)`  
   - `## Peers / competitive position`  
   Truncate cứng như brief hiện tại.

4. **Prompt Bull/Bear** (và optional risk) thêm bullet bắt buộc:
   - Nghiệp vụ cốt lõi & moat  
   - Triển vọng ngành / chu kỳ  
   - Vị thế vs peers  
   Vẫn giữ “~250 words” + `short_debate_turn`.

| Ưu | Nhược |
|----|--------|
| Không thêm LLM node; free vẫn sống | Không có Industry Analyst riêng; outlook phụ thuộc news/search |

### 7.4 Phase B — Chất lượng research (multi-agent hơn)

| Option | Topology | Khi nào |
|--------|----------|---------|
| **B1. Industry & competitive analyst** | Sau news/funda, trước Briefing | Muốn section UI riêng + essay riêng |
| **B2. Broaden fundamentals prompt** | Không thêm node | Ít latency |

Khuyến nghị product VN: **B1 slim trên premium**; free chỉ Phase A (pack + brief).

Sketch node:

```text
create_industry_analyst(llm)
  input: industry_pack + peer table + news bullets (prefer prefetched)
  output: state["industry_report"]  # ngắn, structured bullets
```

Wire `setup.py` sau fundamentals → Briefing đọc excerpt `industry_report`.  
UI: thêm `SECTION_ORDER` key `industry` / `competitive`.

### 7.5 Phase C — Schema quyết định

Mở rộng `ResearchPlan` / `PortfolioDecision` (vendor `agents/schemas.py`), ví dụ:

- `industry_view`: positive | mixed | negative  
- `competitive_position`: leader | mid | weak | unknown  
- `key_industry_risks`: list ngắn  

Map UI/product để user thấy “debate ngành” không chỉ prose.

### 7.6 Nguồn evidence (thứ tự ưu tiên)

| Nguồn | Dùng cho | Ghi chú |
|-------|----------|---------|
| CLAW profile + ICB + peers ratios | Nghiệp vụ, peers định lượng | Ít hallucinate |
| BCTC slim (đã có) | Margin, growth vs peers | Đã trong pack |
| Corporate events | M&A, giấy phép, tăng vốn | Prefetch news |
| AnySearch (bật env) | Outlook, tin cạnh tranh | Cần cap query |
| LLM “hiểu ngành” thuần | Chỉ diễn giải | **Không** dùng làm fact |

Tránh: bắt Bull/Bear “phân tích đối thủ” **không** có bảng peers.

### 7.7 Free vs Premium (tránh vỡ free-tier)

| | Free | Premium |
|--|------|---------|
| Industry pack | Profile + **0–2** peers + **0–1** search | Full peers + 3–5 search |
| Node industry analyst | **Không** (chỉ brief) | Có (1 LLM call) — premium only |
| Debate | 1 round; brief có 3 trục **rút gọn** | 2 rounds; trục ngành bắt buộc |
| Risk | Bullet ngành optional; watch total free latency | Aggressive/Conservative cãi chu kỳ ngành |
| Payload discipline | See **§4.2 J** — never mirror premium pack size onto free | Richer evidence under higher budget |

Adding industry evidence must **not** re-introduce free 502s: expand free pack only with hard caps and a completion-rate gate after each change.

### 7.8 Thứ tự implement gợi ý

0. **Before industry:** news bullets in brief (§4.2 A) + measure tool_call rate (§4.2 B).  
1. Bật/verify AnySearch + log `meta.anysearch` (only if product wants search).  
2. Confirm CLAW can supply ICB + peer candidates (data dependency).  
3. Phase A: peer table + brief sections + prompt debate.  
4. Đo 2–3 ticker (bank / BĐS / thép): brief length + peer hallucinate.  
5. Nếu narrative mỏng → Phase B industry analyst (premium-only).  
6. Schema fields (Phase C) khi UI/product cần filter/compare.

---

## 8. Tóm tắt cực ngắn

| Câu hỏi | Trả lời |
|---------|---------|
| Khác gốc ở đâu (chất lượng)? | Data pack VN + briefing/gọn debate + tier depth/models; không phải “hai engine khác hẳn” |
| Indicator? | OHLCV CLAW → **stockstats** một lần trong `data_pack` → `verified_snapshot` (tools still optional) |
| AnySearch? | **Code đã tích hợp**; **default tắt** (`ANYSEARCH_ENABLED=false` / thiếu key) |
| News in brief? | **Gap** — not yet; only short news_report excerpt |
| Free graph? | `brief_debate` = briefing + bull/bear + **risk trio** (default 1 round); not slim |
| Debate ngành / peers? | **Proposal** — pack peers + news/AnySearch + brief sections + prompt; then optional analyst/schema |
| Free vs premium data? | **Shared contract, different budgets** (§4.2 J) — do not feed free the same fat pack as premium |

---

## 9. File / module tham chiếu nhanh

| Chủ đề | Module |
|--------|--------|
| Graph variants | `vendor/.../graph/setup.py`, `aiagents/graph_variant.py` |
| Briefing / debate context | `vendor/.../agents/briefing.py` |
| Bull/Bear (gọn) | `vendor/.../agents/researchers/*` |
| Data pack + indicators | `aiagents/data_pack.py` |
| Config run / vendors | `aiagents/runtime.py` |
| News merge + AnySearch hook | `aiagents/news_cache.py`, `anysearch_client.py`, `news_sources.py` |
| Settings AnySearch | `config/settings.py` (`ANYSEARCH_*`) |
| CLAW AI entry | `clawdata/ai_services.py` |
| Conditional rounds | `vendor/.../graph/conditional_logic.py` |

---

## 10. Changelog tài liệu

| Date | Note |
|------|------|
| 2026-07-09 | Initial: workflow quality map, indicators, AnySearch status, industry/competitive debate roadmap |
| 2026-07-09 | **Code audit:** §4.2 gaps (news-in-brief, tool policy vs guarantee, snapshot vs runtime vendors, free risk trio, history caps, industry still proposal); §4/5/7/8 clarifications; §11 data still needed |
| 2026-07-09 | **§4.2 J + header product decision:** Free vs premium data budget — more data can break free (context/calls); shared contract, tiered payload; industry free caps |
| 2026-07-09 | Cross-link budget rule into implement plan, IMPROVEMENT_ADVICE product table §15, TRADINGAGENTS_INTEGRATION_CONTEXT decisions |
| 2026-07-10 | Mark this file **canonical focus**; doc map; elevate §4.2 J as primary free/premium budget design; numeric budget targets table |
| 2026-07-10 | Link agent handoff `TRADINGAGENTS_QUALITY_HANDOFF.md` |
| 2026-07-10 | Live DB/datapack audit: quarterly CF coverage 81–83% vs FY2025 96.5%; peer rule ICB L3 + L4 preference + market-cap distance; local P0/P2 Phase A implementation pending deploy |
| 2026-07-10 | Local SSI free/premium product-path A/B completed; official AnySearch endpoint/response fixed; premium 12-query symbol/sector planner; evidence-first prefetched news; model policy DeepSeek free and UI-selectable Grok 4.5 or GPT-5.5 premium with 2/2 rounds |

---

## 11. Dữ liệu / evidence còn cần (để audit quality tiếp — không đoán)

Thu thập trước khi claim free/premium quality, “1 LLM market call”, hoặc ship Phase A industry.

### 11.1 Runtime traces (bắt buộc cho quality gate)

| # | Dữ liệu | Cách lấy (gợi ý) | Dùng để |
|---|---------|------------------|---------|
| 1 | 1 free + 1 premium run trên **cùng ticker + ngày** (SSI hoặc FPT) | Celery product path, không chỉ smoke script | So sánh topology/model apples-to-apples |
| 2 | `compiled_brief` full text + char/token count | Log / `AnalysisResult` / partial state | Brief đang đủ fact hay over-compress |
| 3 | Lengths: `market_report`, `news_report`, `fundamentals_report` | State dump end of analysts | Essay có còn “nuôi” debate hay chỉ UI |
| 4 | Per-phase: timing, model id, **tool_call count**, tokens, errors | Phase events + worker logs | Validate prefetch win; free timeout attribution |
| 5 | Final structured fields + Django `decision_label` | Result payload | Lossy 5-tier → BUY/HOLD/SELL |
| 6 | `data_quality` pack + `meta.anysearch` | Pack + news prefetch return | CLAW miss vs search miss |

### 11.2 Env / ops (prod & local)

| # | Dữ liệu | Ghi chú |
|---|---------|---------|
| 7 | List **keys only** from `/etc/tradingweb/backend.env` | AI_*, REDIS_*, CELERY_*, ANYSEARCH_*, OIDC_*, RESEND_* |
| 8 | `AI_GRAPH_VARIANT` forced or empty? | Empty → free `brief_debate`, premium `full` |
| 9 | Free/premium model IDs actually seeded | `AiModelProfile` after `seed_ai_model_profiles` |
| 10 | Redis up + celery `aiagents` queue healthy? | Required if `AI_WORKER_ENABLED` |
| 11 | AnySearch: enabled? key present? sample `meta.anysearch` | `disabled` vs `ok`/`error` |

### 11.3 CLAW data feasibility (industry Phase A)

| # | Dữ liệu | Ghi chú |
|---|---------|---------|
| 12 | Sample `get_ai_company_profile(ticker)` keys | ICB, sector name, description present? |
| 13 | Peer selection: SQL or API that returns top N same-ICB peers with PE/ROE/mcap | If missing, Phase A blocked |
| 14 | 3 sector fixtures (e.g. bank / RE / steel): ticker list | Hallucination + brief size tests |

### 11.4 Optional but high value

| # | Dữ liệu | Ghi chú |
|---|---------|---------|
| 15 | Cost per run from `AnalysisUsage` / price table | Free vs premium $ |
| 16 | Celery soft/hard limits vs p95 duration | Avoid mid-graph kill |
| 17 | A/B: `legacy` vs `brief_debate` same model | Isolate architecture vs model skill |

**Minimum to proceed on next engineering sprint:** items **1–6** (one free + one premium trace) and **7–11** (env honesty). Industry Phase A additionally needs **12–13**.
