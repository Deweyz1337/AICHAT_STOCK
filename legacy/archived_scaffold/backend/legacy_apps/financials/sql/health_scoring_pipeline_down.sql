-- ============================================================
-- ROLLBACK: Drop health scoring pipeline objects
-- Run in REVERSE order of creation
-- ============================================================

DROP VIEW IF EXISTS v_scoring_pipeline_status;
DROP FUNCTION IF EXISTS refresh_scores(BOOLEAN);
DROP MATERIALIZED VIEW IF EXISTS mv_final_scores;
DROP MATERIALIZED VIEW IF EXISTS mv_pillar_scores;
DROP MATERIALIZED VIEW IF EXISTS mv_financial_percentiles_adj;
DROP MATERIALIZED VIEW IF EXISTS mv_financial_percentiles;
DROP FUNCTION IF EXISTS bucket(FLOAT);
