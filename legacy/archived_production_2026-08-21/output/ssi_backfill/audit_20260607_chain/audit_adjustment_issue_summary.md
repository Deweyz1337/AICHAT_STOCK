# SSI Adjustment Issue Dry-Run Audit

## Parse

- Total: 490
- By classification: {'recovered': 311, 'recovered_type_changed': 164, 'still_needs_review': 15}
- Remaining symbols: BWS, CNN, FMC, GLT, HVN, IPA, KDH, LHG, MGG, MNB, PGV, SAV, TDM, TPS, VRC

## Factor

- Total: 38
- By classification: {'still_outlier': 9, 'chain_blocked_by_later_manual': 18, 'still_failed': 7, 'recoverable': 4}
- Symbols by classification: {'still_outlier': ['BIG', 'HWS', 'PDV', 'VNX'], 'chain_blocked_by_later_manual': ['BIG', 'CHC', 'HWS', 'PDV', 'PTX', 'VNX'], 'still_failed': ['CHC', 'PTX', 'VNX'], 'recoverable': ['HWS', 'MSB', 'TA6']}

## Recommendation

- Review audit_parse_dry_run.csv for remaining blocked_by_parse_review rows before rerun.
- Rerun corporate-action normalization/crawl with the fixed parser, then recompute factors and reapply adjustments.
- Keep still_failed/still_outlier symbols quarantined unless a manual policy is approved.
