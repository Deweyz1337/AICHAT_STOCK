# SSI Adjustment Issue Dry-Run Audit

## Parse

- Total: 15
- By classification: {'still_needs_review': 15}
- Remaining symbols: BWS, CNN, FMC, GLT, HVN, IPA, KDH, LHG, MGG, MNB, PGV, SAV, TDM, TPS, VRC

## Factor

- Total: 52
- By classification: {'still_outlier': 14, 'chain_blocked_by_later_manual': 27, 'still_failed': 11}
- Symbols by classification: {'still_outlier': ['BIG', 'DHM', 'EVG', 'HWS', 'LPB', 'PDV', 'TNI', 'TTB', 'VNX'], 'chain_blocked_by_later_manual': ['BIG', 'CHC', 'DHM', 'DL1', 'G20', 'HWS', 'LPB', 'PDV', 'PTX', 'VNX'], 'still_failed': ['CHC', 'DL1', 'DLG', 'G20', 'PTX', 'TOP', 'VNX']}

## Recommendation

- Review audit_parse_dry_run.csv for remaining blocked_by_parse_review rows before rerun.
- Rerun corporate-action normalization/crawl with the fixed parser, then recompute factors and reapply adjustments.
- Keep still_failed/still_outlier symbols quarantined unless a manual policy is approved.
