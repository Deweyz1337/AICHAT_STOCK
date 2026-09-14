# Answer contract runtime verification

Generated `2026-09-14T09:42:20.821774+00:00` from `output/delivery_contract_20260914/withheld_final`.

This runner reads saved turns and, when requested, performs GET-only history and SSE replay reads with the saved cookie jar. It does not submit turns or restart the server.

Saved rows: **3**; local statuses: **{"pass": 3}**; history exact equality: **True**; replay exact suffix equality: **True**; accepted-claim baseline comparison: **blocked**; SSI numeric control: **blocked** (0 ungraded).

| Case | Status | Stream | Numeric display reference | Trace observers | Failures |
|---|---|---|---|---|---|
| `Q401` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q402` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |
| `Q403` | **pass** | 3 events / `True` text | `pass` | protocol `pass`, presentation `True`, authority `True`, guard `True` / pass `True` before publish `True` | — |

## HTTP equality

The history comparison compares status, sequence, capability, error, answer text/state, evidence IDs, and claims exactly (with hashes in the artifact). Replay compares every parsed event after the requested cursor, including sequence, event, and data.

| Case | History | Replay |
|---|---|---|
| `Q401` | `True` | `True` (2 / 2) |
| `Q402` | `True` | `True` (2 / 2) |
| `Q403` | `True` | `True` (2 / 2) |

## Limitations

- A blocked trace observer means the saved artifact did not prove the final presentation policy, authority/composer, and post-presentation guard path; it is not treated as a pass from static source presence.
- Baseline comparison is only made for questions present in the selected baseline. Numeric semantic fields must match; claim/evidence IDs and source-cell coordinates are reported separately so request-local identity changes remain visible without becoming automatic semantic failures.
- The SSI value is the sole financial gold control. Completion, stream equality, and identifier stability are operational evidence, not independent financial verification.
