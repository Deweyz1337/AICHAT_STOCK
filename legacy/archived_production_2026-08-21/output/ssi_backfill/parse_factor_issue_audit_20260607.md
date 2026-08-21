# Parse And Factor Issue Audit - 2026-06-07

## Scope

Audit artifacts:

- `review_parse_issues_20260607.csv`
- `review_factor_issues_20260607.csv`
- live VPS `tradingweb_events` context for failed factor rows

No database recompute was run during this audit.

## Parse Issues

Current exported parse issues:

- Total rows: 490
- Severity: 490 warning, 0 error
- Issue type: 490 `parse_needs_review`
- Affected symbols: 352
- Original action types:
  - `rights_issue`: 269
  - `cash_dividend`: 133
  - `stock_dividend`: 55
  - `bonus_issue`: 33

Root causes found:

- SSI often returns `value=0` and `ratio=0` while the economic terms are present only in `eventTitle` or HTML `eventDescription`.
- Stock/bonus events with text such as `cho cổ đông hiện hữu` were often misclassified as `rights_issue`.
- Stock/bonus ratios such as `1:1`, `10:1`, and `20:1` were not parsed by the stock-ratio path.
- Cash dividends such as `700 đồng/cổ phiếu`, `700VND/cổ phiếu`, and `3.000VND/CP` were not always parsed.
- Rights prices such as `Giá phát hành: 14.000 đồng/cổ phiếu` and title-only `... 10.000 đồng/cp` needed broader parsing.

Parser fixes added locally:

- Classify stock dividend and bonus issue before rights issue when text clearly says stock dividend/bonus/source-capital increase.
- Parse stock/bonus ratios from pair text as well as percent text.
- Parse cash dividends from common `đồng/VND per share` phrases.
- Parse rights price from `giá phát hành` phrases and title-only VND per share phrases.
- Parse Vietnamese ratio numbers such as `10.100:775,7`.
- Preserve decimal comma cash amounts such as `802,7766 VND/CP`.
- Prefer text cash amount when SSI raw value appears to have lost a decimal comma.

Simulation result with the fixed parser:

- Recovered from `needs_review` to `parsed`: 475 / 490
- Still `needs_review`: 15 / 490
- Action type changes: 164 / 490, mostly correcting old `rights_issue` classifications into `stock_dividend` or `bonus_issue`

Remaining parse issues after simulation:

- 11 rights-like rows missing issue price or otherwise ambiguous:
  `BWS`, `CNN`, `FMC`, `HVN`, `KDH`, `LHG`, `MGG`, `SAV`, `TDM`, `TPS`, `VRC`
- 4 cash-dividend-like rows still ambiguous or likely provider/event-code mismatch:
  `GLT`, `IPA`, `MNB`, `PGV`

Interpretation:

- Current parse issues do not directly corrupt applied factors because `compute_and_write_factors` only uses `parse_status = 'parsed'`.
- The current risk is missing adjustment/yield/timeline coverage for affected events.
- A parser rerun will materially change the event set, so factors must be recomputed and adjustments reapplied after rerun.

## Factor Issues

Current exported factor issues:

- Total rows: 38
- Failed rows: 8
- Needs-review rows: 30
- Affected symbols: 8
  `BIG`, `CHC`, `HWS`, `MSB`, `PDV`, `PTX`, `TA6`, `VNX`

Root cause summary:

- `HWS`: cash dividend `802,7766 VND/CP` was parsed as `8,027,766`, causing an extreme factor. Fixed parser recovers this.
- `MSB`: ratio `10.100:775,7` was parsed with `10.100` as decimal instead of thousands, causing rights ratio `76.8`. Fixed parser recovers this.
- `TA6`: cash dividend `1073,437 VND/CP` raw value appeared as `1073437`; fixed parser prefers the title amount and recovers this.
- `BIG`, `CHC`, `PDV`, `PTX`: rights issue price is far above the previous market price, causing out-of-money/negative or >2 factor. These should remain quarantined pending manual policy.
- `VNX`: cash dividend `13,000 VND/share` against very low previous close creates factor `< 0.05`. Keep quarantined pending manual review.

Fixed-parser factor simulation for failed rows:

- Recoverable:
  - `HWS 2020-06-05`: single factor about `0.9513`
  - `MSB 2021-01-28`: single factor about `0.9746`
  - `TA6 2019-09-23`: single factor about `0.8733`
- Still quarantined/manual:
  - `BIG 2026-02-04`
  - `CHC 2022-01-19`
  - `PDV 2019-07-02`
  - `PTX 2023-07-21`
  - `VNX 2026-04-13`

## Recommended Next Step

1. Rerun corporate-action normalization from preserved raw payloads if available, or rerun SSI corporate-action crawl if not.
2. Recompute factors for the full market.
3. Reapply adjustments after clearing stale adjustment columns for the same policy/version.
4. Re-export `review_parse_issues` and `review_factor_issues`.
5. Expected post-fix target:
   - Parse issues: about 15 remaining.
   - Failed factor symbols: about 5 remaining, assuming no new recovered parse event introduces a new factor review.

