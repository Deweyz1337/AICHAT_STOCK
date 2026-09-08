# R3 corpus release execution — 2026-09-07

## Outcome

- The local PostgreSQL corpus is healthy on `127.0.0.1:15434`.
- The existing immutable release `r3-fpt-initial-20260905-v1` remains the only
  active graph release: 21 relations and 21 evidence bindings.
- No unreviewed relation was published.
- FRT extractor fixes were staged only. FRT is still served by R2 until its
  identity, temporal, rights, relation and completeness gates are accepted and
  a new corpus release is activated.

## Architecture changes

1. `publish_graph_release` can select a versioned multi-company manifest or all
   eligible tickers; repeated per-ticker arguments are no longer required.
2. `--activate --replace-active` retires the old active pointer and activates
   the new immutable release in one transaction.
3. Release manifests list only tickers that actually contribute eligible
   relations and separately report requested-but-excluded tickers.
4. Routing telemetry separates attempted, coverage-qualified and answering
   routes. `selected_routes` remains a compatibility alias for attempted routes.
5. Restaging preserves reviewed complete coverage. Cardinality drift aborts
   instead of silently downgrading the review decision.
6. Batch pilot staging continues past per-ticker extraction failures and exposes
   `extraction_errors`; `--strict` restores fail-the-wave CI behavior.
7. Deterministic extractor v2 handles title-case bold relation sections and
   aligned HTML `<br>` name/role rows; ambiguous mismatched columns fail closed.

## Data findings

The v2 dry-run processed all 15 pilot companies and extracted 847 deduplicated
candidates. This is a recall-oriented staging count, not an approval count.
The current gate audit still has zero fully passed pilot companies outside the
already selected FPT relation sets. Before v2 restaging, the audit showed 405
pending relations, 252 pending identities, 25 temporal decisions, 25 rights
decisions and 47 completeness decisions.

FRT was inspected against its 2026-Q1 source chunk. The parser now separates the
closed roster into five board members and four executives. Persisting the FRT
v2 staging created 15 new candidate rows; none is graph eligible or published.
The source metadata still lacks an official publication URL/date and the 2026-Q1
identity metadata lacks a tax code, so automatic approval would be unsafe.

## Verification

- Django R1/R2/R3 suite: 753 tests total, 750 passed and 3 skipped.
- Focused release/parser/batch tests: passed.
- `git diff --check`: no whitespace errors (line-ending warnings only).
- API smoke:
  - FPT board at 2025-12-31: full, evidence-bound, answering route R3.
  - FRT board at 2026-03-31: full, evidence-bound, answering route R2.
- Manual UI: `http://127.0.0.1:5173/ai`.

The GLM semantic planner remains shadow-only. Both smoke requests reported
`request_error` and used deterministic fallback; these results alone do not
establish whether the cause was sandbox networking or the provider.
Running the server with outbound access requires explicit approval because user
queries would be sent to the configured external model endpoint.

## Remaining release gate

Do not activate a multi-issuer release until a precision sample of the 847 v2
candidates is reviewed, official source time/rights metadata is resolved, bad
legacy merged candidates are rejected, accepted relation sets have exact
cardinality, and the diversified R3 live catalog passes with evidence-bound
answers.
