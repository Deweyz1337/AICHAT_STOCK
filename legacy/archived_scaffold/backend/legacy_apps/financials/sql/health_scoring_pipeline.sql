-- ============================================================
-- HEALTH SCORING PIPELINE
-- Bucket function + 4 Materialized Views + Refresh function
-- No triggers (force_all refresh after crawl batch)
-- ============================================================

-- 1. BUCKET FUNCTION: percentile → score 0.5–5.0
CREATE OR REPLACE FUNCTION bucket(p FLOAT) RETURNS FLOAT AS $$
BEGIN
    IF p >= 0.9 THEN RETURN 5.0;
    ELSIF p >= 0.8 THEN RETURN 4.5;
    ELSIF p >= 0.7 THEN RETURN 4.0;
    ELSIF p >= 0.6 THEN RETURN 3.5;
    ELSIF p >= 0.5 THEN RETURN 3.0;
    ELSIF p >= 0.4 THEN RETURN 2.5;
    ELSIF p >= 0.3 THEN RETURN 2.0;
    ELSIF p >= 0.2 THEN RETURN 1.5;
    ELSIF p >= 0.1 THEN RETURN 1.0;
    ELSE RETURN 0.5;
    END IF;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ============================================================
-- 2. MATERIALIZED VIEWS
-- ============================================================

-- 2a. Percentile per metric per industry/year/period
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_financial_percentiles AS
WITH mapped_metrics AS (
    SELECT DISTINCT metric_name
    FROM metric_pillar_mapping
),
metric_data AS (
    SELECT
        c.id AS company_id,
        c.ticker,
        c.icb_level2_id AS industry_id,
        fr.year,
        fr.period,
        fr.report_type,
        frv.report_norm_id,
        rnd.name AS metric_name,
        frv.value AS metric_value
    FROM financial_report_value frv
    JOIN financial_report fr ON frv.report_id = fr.id
    JOIN companies c ON fr.company_id = c.id
    JOIN report_norm_definition rnd ON frv.norm_id = rnd.id
    JOIN mapped_metrics mm ON mm.metric_name = rnd.name
    WHERE frv.value IS NOT NULL
      AND fr.report_type = 'CSTC'
)
SELECT
    md.*,
    COUNT(*) OVER (
        PARTITION BY md.industry_id, md.year, md.period, md.report_norm_id
    ) AS peer_count,
    PERCENT_RANK() OVER (
        PARTITION BY md.industry_id, md.year, md.period, md.report_norm_id
        ORDER BY md.metric_value ASC
    ) AS percentile
FROM metric_data md;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_fp_pk
    ON mv_financial_percentiles(company_id, year, period, report_type, report_norm_id);

CREATE INDEX IF NOT EXISTS idx_mv_fp_lookup
    ON mv_financial_percentiles(ticker, year, period);

-- 2b. Adjusted percentile (inverse metrics flipped)
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_financial_percentiles_adj AS
SELECT
    fp.*,
    CASE
        WHEN im.metric_name IS NOT NULL THEN 1 - fp.percentile
        ELSE fp.percentile
    END AS percentile_adj
FROM mv_financial_percentiles fp
LEFT JOIN inverse_metrics im ON fp.metric_name = im.metric_name
WHERE fp.peer_count >= 5;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_fpa_pk
    ON mv_financial_percentiles_adj(company_id, year, period, report_type, report_norm_id);

CREATE INDEX IF NOT EXISTS idx_mv_fpa_lookup
    ON mv_financial_percentiles_adj(ticker, year, period);

-- 2c. Pillar scores with profile-aware weight re-normalization
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_pillar_scores AS
WITH company_profile AS (
    SELECT c.id AS company_id, c.ticker, c.icb_level2_id AS industry_id,
           COALESCE(ipm.profile_name, 'cong_ty_co_phan') AS profile_name
    FROM companies c
    LEFT JOIN industry_profile_mapping ipm ON c.icb_level2_id = ipm.icb_level2_id
),
pillar_raw AS (
    SELECT
        fpa.company_id, fpa.ticker, fpa.industry_id,
        fpa.year, fpa.period,
        cp.profile_name, mpm.pillar,
        SUM(bucket(fpa.percentile_adj) * mpm.weight) AS weighted_score_sum,
        SUM(mpm.weight) AS available_weight,
        COUNT(*) AS metrics_available,
        (SELECT COUNT(*) FROM metric_pillar_mapping m2
         WHERE m2.profile_name = cp.profile_name AND m2.pillar = mpm.pillar) AS metrics_expected
    FROM mv_financial_percentiles_adj fpa
    JOIN company_profile cp ON fpa.company_id = cp.company_id
    JOIN metric_pillar_mapping mpm
        ON fpa.metric_name = mpm.metric_name
        AND mpm.profile_name = cp.profile_name
    GROUP BY fpa.company_id, fpa.ticker, fpa.industry_id, fpa.year, fpa.period,
             cp.profile_name, mpm.pillar
)
SELECT
    company_id, ticker, industry_id, year, period, profile_name, pillar,
    CASE
        WHEN available_weight > 0
        -- Pillar score must stay on 0.5-5.0 scale from bucket()
        THEN LEAST(5.0, ROUND((weighted_score_sum / available_weight)::NUMERIC, 4))
        ELSE NULL
    END AS pillar_score,
    ROUND((metrics_available::NUMERIC / NULLIF(metrics_expected, 0))::NUMERIC, 2) AS metric_coverage,
    metrics_available, metrics_expected
FROM pillar_raw;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_ps_pk
    ON mv_pillar_scores(company_id, year, period, profile_name, pillar);

-- 2d. Final health scores with weight re-normalization + confidence
CREATE MATERIALIZED VIEW IF NOT EXISTS mv_final_scores AS
WITH pivoted AS (
    SELECT
        company_id, ticker, industry_id, year, period,
        MAX(CASE WHEN pillar = 'profitability' THEN pillar_score END) AS profitability_score,
        MAX(CASE WHEN pillar = 'growth'        THEN pillar_score END) AS growth_score,
        MAX(CASE WHEN pillar = 'leverage'      THEN pillar_score END) AS leverage_score,
        MAX(CASE WHEN pillar = 'efficiency'    THEN pillar_score END) AS efficiency_score,
        MAX(CASE WHEN pillar = 'valuation'     THEN pillar_score END) AS valuation_score,
        COUNT(DISTINCT pillar) AS pillar_count,
        ROUND(AVG(metric_coverage)::NUMERIC, 2) AS avg_metric_coverage
    FROM mv_pillar_scores
    GROUP BY company_id, ticker, industry_id, year, period
),
weighted AS (
    SELECT p.*,
        COALESCE(iw.profitability_weight, 20) AS w_prof,
        COALESCE(iw.growth_weight,        20) AS w_growth,
        COALESCE(iw.leverage_weight,      20) AS w_lev,
        COALESCE(iw.efficiency_weight,    20) AS w_eff,
        COALESCE(iw.valuation_weight,     20) AS w_val
    FROM pivoted p
    LEFT JOIN industry_weights iw ON p.industry_id = iw.icb_level2_id
)
SELECT
    company_id, ticker, industry_id, year, period,
    profitability_score, growth_score, leverage_score,
    efficiency_score, valuation_score,
    pillar_count, avg_metric_coverage,

    -- Health score: weight re-normalization (NOT COALESCE to 0)
    CASE
        WHEN pillar_count < 3 THEN NULL
        WHEN (CASE WHEN profitability_score IS NOT NULL THEN w_prof   ELSE 0 END +
              CASE WHEN growth_score        IS NOT NULL THEN w_growth ELSE 0 END +
              CASE WHEN leverage_score      IS NOT NULL THEN w_lev   ELSE 0 END +
              CASE WHEN efficiency_score    IS NOT NULL THEN w_eff   ELSE 0 END +
              CASE WHEN valuation_score     IS NOT NULL THEN w_val   ELSE 0 END) = 0
        THEN NULL
        ELSE ROUND((
            COALESCE(profitability_score * w_prof,   0) +
            COALESCE(growth_score        * w_growth, 0) +
            COALESCE(leverage_score      * w_lev,   0) +
            COALESCE(efficiency_score    * w_eff,   0) +
            COALESCE(valuation_score     * w_val,   0)
        )::NUMERIC / NULLIF(
            CASE WHEN profitability_score IS NOT NULL THEN w_prof   ELSE 0 END +
            CASE WHEN growth_score        IS NOT NULL THEN w_growth ELSE 0 END +
            CASE WHEN leverage_score      IS NOT NULL THEN w_lev   ELSE 0 END +
            CASE WHEN efficiency_score    IS NOT NULL THEN w_eff   ELSE 0 END +
            CASE WHEN valuation_score     IS NOT NULL THEN w_val   ELSE 0 END
        , 0), 2)
    END AS health_score,

    -- Confidence level
    CASE
        WHEN pillar_count = 5 AND avg_metric_coverage >= 0.8 THEN 'HIGH'
        WHEN pillar_count >= 3 THEN 'MEDIUM'
        ELSE 'LOW'
    END AS confidence_level,

    NOW() AS calculated_at
FROM weighted;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_fs_pk
    ON mv_final_scores(company_id, year, period);

CREATE INDEX IF NOT EXISTS idx_mv_fs_lookup
    ON mv_final_scores(ticker, year, period);

-- ============================================================
-- 3. REFRESH FUNCTION — cascade refresh all MVs
-- ============================================================
CREATE OR REPLACE FUNCTION refresh_scores(force_all BOOLEAN DEFAULT FALSE)
RETURNS TABLE(action TEXT, detail TEXT) AS $$
DECLARE
    pending_count INTEGER;
    start_ts TIMESTAMPTZ;
    lock_acquired BOOLEAN := FALSE;
    refresh_lock_key BIGINT := 2026030201;
BEGIN
    start_ts := clock_timestamp();

    lock_acquired := pg_try_advisory_lock(refresh_lock_key);
    IF NOT lock_acquired THEN
        RETURN QUERY SELECT 'SKIP'::TEXT, 'Refresh already running'::TEXT;
        RETURN;
    END IF;

    -- Low-memory settings for small instances (e.g., 2GB RAM VPS)
    PERFORM set_config('work_mem', '4MB', true);
    PERFORM set_config('maintenance_work_mem', '96MB', true);
    PERFORM set_config('max_parallel_workers_per_gather', '0', true);
    PERFORM set_config('statement_timeout', '1800000', true); -- 30 minutes

    SELECT COUNT(*) INTO pending_count
    FROM scoring_refresh_log
    WHERE refreshed_at IS NULL;

    IF pending_count = 0 AND NOT force_all THEN
        RETURN QUERY SELECT 'SKIP'::TEXT, 'No pending changes'::TEXT;
        PERFORM pg_advisory_unlock(refresh_lock_key);
        RETURN;
    END IF;

    REFRESH MATERIALIZED VIEW mv_financial_percentiles;
    RETURN QUERY SELECT 'REFRESHED'::TEXT, 'mv_financial_percentiles'::TEXT;

    REFRESH MATERIALIZED VIEW mv_financial_percentiles_adj;
    RETURN QUERY SELECT 'REFRESHED'::TEXT, 'mv_financial_percentiles_adj'::TEXT;

    REFRESH MATERIALIZED VIEW mv_pillar_scores;
    RETURN QUERY SELECT 'REFRESHED'::TEXT, 'mv_pillar_scores'::TEXT;

    REFRESH MATERIALIZED VIEW mv_final_scores;
    RETURN QUERY SELECT 'REFRESHED'::TEXT, 'mv_final_scores'::TEXT;

    UPDATE scoring_refresh_log
    SET refreshed_at = NOW()
    WHERE refreshed_at IS NULL;

    RETURN QUERY SELECT 'COMPLETED'::TEXT,
        format('Processed %s changes in %s',
            pending_count,
            clock_timestamp() - start_ts
        )::TEXT;
    PERFORM pg_advisory_unlock(refresh_lock_key);
EXCEPTION
    WHEN OTHERS THEN
        IF lock_acquired THEN
            PERFORM pg_advisory_unlock(refresh_lock_key);
        END IF;
        RAISE;
END;
$$ LANGUAGE plpgsql;

-- ============================================================
-- 4. MONITORING VIEW
-- ============================================================
CREATE OR REPLACE VIEW v_scoring_pipeline_status AS
SELECT
    'Pending Changes' AS metric,
    COUNT(*) FILTER (WHERE refreshed_at IS NULL)::TEXT AS value
FROM scoring_refresh_log
UNION ALL
SELECT 'Last Refresh', MAX(refreshed_at)::TEXT
FROM scoring_refresh_log WHERE refreshed_at IS NOT NULL
UNION ALL
SELECT 'Total Companies Scored', COUNT(DISTINCT company_id)::TEXT
FROM mv_final_scores WHERE health_score IS NOT NULL
UNION ALL
SELECT 'High Confidence', COUNT(*) FILTER (WHERE confidence_level = 'HIGH')::TEXT
FROM mv_final_scores
UNION ALL
SELECT 'Medium Confidence', COUNT(*) FILTER (WHERE confidence_level = 'MEDIUM')::TEXT
FROM mv_final_scores;
