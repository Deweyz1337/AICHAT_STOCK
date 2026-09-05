# R3 diverse financial-report review — 2026-09-04

## Purpose and source boundary

This review was completed before generating the 240-question R3 catalog. It
uses the repository's Markdown conversions of 2025 annual audited financial
reports, not external summaries and not raw PDFs. The review focuses on graph
relations that the current R3 contract can represent:

- `HAS_BOARD_MEMBER`
- `HAS_EXECUTIVE`
- `HAS_SUBSIDIARY`
- `HAS_ASSOCIATE`

The sample spans technology, banking, securities, retail, consumer goods,
utilities/infrastructure, logistics/ports, oilfield services, steel/industrial
and insurance.

## Reports reviewed

| Ticker | Industry | Report | R3-relevant observations |
|---|---|---|---|
| FPT | Technology | `FPT__2025-12-31__HN__ANNUAL_AUDITED.md` | Board/executive roster; direct subsidiaries and associates; control can exist below 50% ownership; FTEL has a future classification change. |
| VCB | Banking | `VCB__2025-12-31__HN__ANNUAL_AUDITED.md` | Appointment/removal dates; one person can have multiple roles; joint ventures may have ownership above 50%; a 16% holding may still be an associate; a forced-transfer entity is not automatically consolidated. |
| SSI | Securities | `SSI__2025-12-31__HN__ANNUAL_AUDITED.md` | Current and former CEO appear in one report; board/executive intersection; a generic accounting-policy section is not evidence of named associate edges. |
| MWG | Retail | `MWG__2025-12-31__HN__ANNUAL_AUDITED.md` | Direct and indirect subsidiaries, inactive/dissolving entities, a joint venture, and governance changes during the year. |
| VNM | Consumer/dairy | `VNM__2025-12-31__HN__ANNUAL_AUDITED.md` | Board changes on a precise date; multi-level subsidiaries; an indirect subsidiary can have low group economic interest; associate/joint-venture rows change between periods. |
| REE | Utilities/infrastructure | `REE__2025-12-31__HN__ANNUAL_AUDITED.md` | Board and CEO role changes in April 2025; 36 subsidiaries over multiple pages; 50% control requires narrative evidence; a long associate table supports filtering and comparisons. |
| GMD | Logistics/ports | `GMD__2025-12-31__HN__ANNUAL_AUDITED.md` | Ownership and voting rights differ; delegated votes create control below 50% economic interest; holdings above 50% economic interest can remain joint ventures when voting rights are 50%. |
| PVD | Oilfield services | `PVD__2025-12-31__HN__ANNUAL_AUDITED.md` | Lists are mainly narrative plus a typed ownership table; joint ventures can be owned 51%; `40/100` is a compound ownership/voting value that must not be parsed as one number. |
| HPG | Steel/industrial | `HPG__2025-12-31__HN__ANNUAL_AUDITED.md` | Board/executive overlap; 77 subsidiaries span several pages and sectors; partial page indexing would create false completeness. |
| BVH | Insurance | `BVH__2025-12-31__HN__ANNUAL_AUDITED.md` | Report-issuance roles differ from 31/12/2025 roles; direct and indirect subsidiaries; a fund and dependent units are distinct entity types and must not be treated as subsidiaries. |

## Findings that change the R3 evaluation design

### 1. Relation type cannot be inferred from ownership percentage

Examples include FPT/FTEL, REE's controlled 50% investment, GMD's delegated
voting control and PVD's 51%-owned joint ventures. The gold contract therefore
requires the relation classification found in the source, together with voting,
control or joint-control evidence when the percentage alone is misleading.

### 2. `as_of` is mandatory for governance answers

Many reports combine people who were appointed, removed or changed role during
the year. BVH also includes changes after 31 December but before report issuance.
R3 must evaluate the edge validity interval instead of returning every person
whose name appears in the section.

### 3. Complete-list claims require a reviewed coverage record

HPG's 77-company list, REE's 36-company list and multi-page MWG/GMD tables show
why retrieved rows alone are not proof of completeness. A missing page must
produce `partial`/`insufficient`, not a shorter list labelled `full`.

### 4. Direct, indirect and non-company scopes must stay distinct

VNM and BVH contain multi-level ownership. BVH separately describes a fund and
dependent units. MWG marks operating status and dissolution. These properties
are part of the relation/entity contract, not optional prose.

### 5. Retrieval is not the final operation

Questions about overlap, difference, count comparison, temporal changes or the
largest ownership percentage require verified input sets followed by a
deterministic operation. The catalog labels these `R2_R3_FUSION` when document
context or an operation layer is required; R3 is not treated as a blind fallback.

### 6. Negative answers must fail closed

Absence of an extracted edge does not prove absence of a real relation. Policy
text, related-party tables and broken OCR rows must not be promoted to graph
edges. Negative claims require identity, temporal, rights, relation-evidence and
where applicable completeness gates.

## Generated evaluation artifacts

- `evaluation/question_catalogs/r3_graph_readiness_240_vi.txt`: 240 numbered
  Vietnamese questions compatible with the existing catalog parser.
- `evaluation/question_catalogs/r3_graph_readiness_240_vi.jsonl`: the same 240
  cases with expected route, predicate, operation, as-of date, gates,
  completeness requirement, source reports, risk tags and multi-turn grouping.
- `tools/generate_r3_question_catalog.py`: deterministic generator and structural
  validator.

Distribution:

| Suite | Count |
|---|---:|
| Governance lookup | 40 |
| Ownership lookup | 32 |
| Temporal validity | 24 |
| Set operations | 24 |
| Scope/classification traps | 24 |
| Provenance/completeness | 16 |
| Fail-closed/adversarial | 16 |
| Paraphrase/entity resolution | 16 |
| Cross-company fusion | 16 |
| Stateful multi-turn | 32 |
| **Total** | **240** |

## Evaluation boundary

The catalog is a readiness suite, not a claim that all cases should already
return full answers. A correct result may be a verified answer, a partial answer,
a clarification or a fail-closed state, depending on gate and release status.
The evaluator must grade the declared contract rather than maximize answer rate.
