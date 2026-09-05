# R3 smoke test — 2026-09-04

## Result

R3 is not runnable through Chat yet. The offline foundation passes its tests,
but the automatic router selected R3 for **0/240** catalog questions and the
public capability catalog exposes no R3 capability.

## Tests executed

### 1. R3 foundation, model, gate, reconciliation and routing safety

Command:

```powershell
.\.venv\Scripts\python.exe backend\manage.py test `
  ai_knowledge.tests_graph_foundation `
  ai_knowledge.tests_graph_models `
  ai_knowledge.tests_graph_data_gates `
  ai_knowledge.tests_graph_reconciliation `
  ai_chat.tests_coverage_first `
  --settings=config.test_sqlite_settings --noinput
```

Result: **49/49 passed**. SQLite emitted the expected warning that it cannot
enforce PostgreSQL `NULLS DISTINCT` unique constraints; the PostgreSQL suite is
still required before publication.

### 2. Automatic-routing probe over the 240-question R3 catalog

The probe injected the known ten-ticker universe and document coverage, then
compiled and planned every question.

| Measurement | Result |
|---|---:|
| Questions | 240 |
| Questions containing an R3 step | 0 |
| Questions without an R3 step | 240 |
| R2 steps | 166 |
| R1 steps | 84 |
| Relationship obligations | 0 |
| Document obligations | 166 |
| Structured obligations | 74 |
| Education obligations | 10 |

There are 250 steps for 240 questions because ten questions compile into two
obligations. The central defect is that `ObligationCompiler` never emits a
`relationship` obligation for these natural-language questions. Relationship
phrases are instead interpreted as R2 document requests or generic R1 facts.

### 3. Deterministic relation extractor over ten diverse reports

This smoke test passed each full Markdown report directly through
`extract_relation_rows`. It is a parser diagnostic, not an exact replacement
for chunk-based staging.

| Ticker | Raw rows | What was extracted | Main gap |
|---|---:|---|---|
| FPT | 10 | 7 board, 3 executive | No subsidiaries or associates |
| VCB | 33 | Board and executive rows | Duplicates/current-vs-former unresolved; no organization relations |
| SSI | 9 | 7 board, 2 executive | Incomplete executive roster; no organization relations |
| MWG | 0 | Nothing | `Thành viên` headers/roles and organization structure not recognized |
| VNM | 0 | Nothing | Minimal table headers such as `Tên` and blank governance headers not recognized |
| REE | 19 | Associates only | No board, executives or 36-company subsidiary structure |
| GMD | 50 | Some governance, subsidiaries and associates | Plain `Thành viên` board roles omitted; temporal status unresolved |
| PVD | 20 | 8 subsidiaries, 12 raw JV/associate rows | Bullet governance ignored; six associate objects duplicated |
| HPG | 0 | Nothing | Bullet governance and `Cấu trúc doanh nghiệp` table not recognized |
| BVH | 4 | Four subsidiaries | Governance, two subsidiaries and associate table omitted |

Parser causes observed:

- section detection requires Markdown headings containing a narrow phrase;
- person table headers only accept variants of `Họ và tên`, not `Thành viên` or
  two-column blank headers;
- plain role `Thành viên` is not accepted as board membership;
- bullet-list governance sections are ignored;
- organization tables headed `Công ty con`, `Tên` or `Công ty được đầu tư` are
  not consistently recognized;
- group-structure headings do not carry a subsidiary predicate into the table;
- appointment/removal dates are not converted to validity intervals;
- repeated report sections can create duplicate raw relations;
- ownership, voting rights, direct/indirect scope and control rationale are not
  captured as typed attributes.

### 4. HTTP end-to-end smoke

The disposable SQLite dev database was migrated, the local API was started at
`127.0.0.1:8001`, and four representative questions were submitted through the
real Chat v2 admission/events/snapshot flow.

| Question class | Actual route | Result |
|---|---|---|
| FPT full board roster | R2 | `insufficient_data` |
| SSI board/executive intersection | R2 | `insufficient_data` |
| MWG complete subsidiary list | R2 | `insufficient_data` |
| PVD joint ventures/associates | R1 | `unknown_metric` |

All four requests completed at the transport layer. None used R3. The local
capability endpoint returned zero capabilities with `release_train=R3`.

## Real-corpus blocker

- The R3 profile expects PostgreSQL on port `15434`; no server is listening
  there and Docker Desktop is unavailable.
- Native PostgreSQL 17 is running on port `5432`, but the R3 restore-profile
  credentials do not authenticate against it.
- No password, role or server configuration was changed during this test.
- Consequently, `stage_graph_candidates`, `audit_graph_pilot_gates` and the
  PostgreSQL migration suite could not be rerun against the restored corpus.

## Decision

Do not label the current chatbot as R3-enabled. The next implementation slice
must, in order:

1. compile typed relationship obligations and emit R3 candidates;
2. expand extraction for the report structures above and add temporal/scope
   attributes;
3. reconnect the restored knowledge PostgreSQL profile;
4. rerun staging and the identity/temporal/rights/relation/completeness gates;
5. publish an immutable eligible graph release;
6. add the R3 repository/executor and only then enable Chat routing;
7. rerun the 240-question suite, grading route, gate state and evidence rather
   than transport completion.
