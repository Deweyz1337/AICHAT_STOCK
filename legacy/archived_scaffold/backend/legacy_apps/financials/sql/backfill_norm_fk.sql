-- ============================================================
-- BACKFILL: Set norm_id FK on all existing financial_report_value records
-- Matches report_norm_id + business_type to find report_norm_definition.id
-- Safe to run multiple times (only updates NULL norm_id records)
-- ============================================================

-- Backfill ALL records (both API-crawled and derived)
UPDATE financial_report_value frv
SET norm_id = rnd.id
FROM financial_report fr
JOIN report_norm_definition rnd
  ON rnd.report_norm_id = frv.report_norm_id
  AND rnd.business_type = fr.business_type
  AND rnd.report_type = fr.report_type
WHERE frv.report_id = fr.id
  AND frv.norm_id IS NULL;

-- Report results
DO $$
DECLARE
    total_count INTEGER;
    fixed_count INTEGER;
    remaining_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO total_count FROM financial_report_value;
    SELECT COUNT(*) INTO fixed_count FROM financial_report_value WHERE norm_id IS NOT NULL;
    SELECT COUNT(*) INTO remaining_count FROM financial_report_value WHERE norm_id IS NULL;
    
    RAISE NOTICE 'Backfill complete:';
    RAISE NOTICE '  Total records: %', total_count;
    RAISE NOTICE '  With norm_id FK: %', fixed_count;
    RAISE NOTICE '  Still NULL: %', remaining_count;
END $$;
