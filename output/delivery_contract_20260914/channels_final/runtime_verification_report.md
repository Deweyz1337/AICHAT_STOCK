# Answer contract runtime verification

Generated `2026-09-14T09:41:08.352558+00:00` from `output/delivery_contract_20260914/live_final_v2`.

This runner reads saved turns and, when requested, performs GET-only history and SSE replay reads with the saved cookie jar. It does not submit turns or restart the server.

Saved rows: **10**; local statuses: **{"pass": 10}**; history exact equality: **True**; replay exact suffix equality: **True**; accepted-claim baseline comparison: **blocked**; SSI numeric control: **blocked** (0 ungraded).

| Case | Status | Stream | Numeric display reference | Trace observers | Failures |
|---|---|---|---|---|---|
| `Q321` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q322` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q323` | **pass** | 3 events / `True` text | `blocked` | protocol `pass`, presentation `False`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q324` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q325` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q326` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q327` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q328` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q331` | **pass** | 3 events / `True` text | `blocked` | protocol `pass`, presentation `False`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q332` | **pass** | 3 events / `True` text | `blocked` | protocol `pass`, presentation `False`, authority `True`, guard `True` / pass `True` before publish `True` | — |

## HTTP equality

The history comparison compares status, sequence, capability, error, answer text/state, evidence IDs, and claims exactly (with hashes in the artifact). Replay compares every parsed event after the requested cursor, including sequence, event, and data.

| Case | History | Replay |
|---|---|---|
| `Q321` | `True` | `True` (2 / 2) |
| `Q322` | `True` | `True` (2 / 2) |
| `Q323` | `True` | `True` (2 / 2) |
| `Q324` | `True` | `True` (2 / 2) |
| `Q325` | `True` | `True` (2 / 2) |
| `Q326` | `True` | `True` (2 / 2) |
| `Q327` | `True` | `True` (2 / 2) |
| `Q328` | `True` | `True` (2 / 2) |
| `Q331` | `True` | `True` (2 / 2) |
| `Q332` | `True` | `True` (2 / 2) |

## Limitations

- A blocked trace observer means the saved artifact did not prove the final presentation policy, authority/composer, and post-presentation guard path; it is not treated as a pass from static source presence.
- Baseline comparison is only made for questions present in the selected baseline. Numeric semantic fields must match; claim/evidence IDs and source-cell coordinates are reported separately so request-local identity changes remain visible without becoming automatic semantic failures.
- The SSI value is the sole financial gold control. Completion, stream equality, and identifier stability are operational evidence, not independent financial verification.
