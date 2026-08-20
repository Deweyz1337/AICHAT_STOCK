"""
Management command: compute Factor IC and write to materialized tables.

Usage:
  python manage.py compute_factor_ic                     # dry-run
  python manage.py compute_factor_ic --write-db          # backfill (full range)
  python manage.py compute_factor_ic --write-db --mode daily  # daily incremental
  python manage.py compute_factor_ic --factors Alpha034 GTJA048  # subset
"""
from __future__ import annotations

import json
import logging
import time
import numpy as np
import pandas as pd
from django.core.management.base import BaseCommand
from django.db import connection
from datetime import date, datetime, timedelta

from clawdata.factor_ic.engine import FactorEngine
from clawdata.factor_ic.factor_definitions import (
    ALL_DEFINITIONS,
    FACTOR_FAMILIES,
    VWAP_FACTORS,
)
from clawdata.factor_ic.ic import (
    LAGS,
    compute_ic_series,
    decay_status,
    forward_returns,
    ic_ir,
    # neutralize,       # TODO: not wired into pipeline yet (dead code)
    # quintile_metrics,  # TODO: not wired into pipeline yet
    rolling_ic,
)
from clawdata.factor_ic.loader import load_panel, load_universe
# from clawdata.factor_ic.loader import load_industry_map  # unused — neutralize not wired
from clawdata.factor_ic.ranking import composite_rank

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# SQL: create tables if not exists
# ---------------------------------------------------------------------------

CREATE_TABLES_SQL = """
-- NOTE: Schema tradingweb_ref must already exist (created by DBA).
-- tradingweb_writer has CREATE privilege on the schema but not on the database.

CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_ic_daily (
    factor      VARCHAR NOT NULL,
    horizon     INTEGER NOT NULL,
    trading_date DATE NOT NULL,
    ic          DOUBLE PRECISION,
    rank_ic     DOUBLE PRECISION,
    n_symbols   INTEGER,
    PRIMARY KEY (factor, horizon, trading_date)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_ic_summary (
    factor          VARCHAR NOT NULL,
    horizon         INTEGER NOT NULL,
    ic_mean         DOUBLE PRECISION,
    rank_ic_mean    DOUBLE PRECISION,
    ic_std_adj      DOUBLE PRECISION,
    ic_ir           DOUBLE PRECISION,
    t_stat          DOUBLE PRECISION,
    p_ic_gt_002     DOUBLE PRECISION,
    p_ic_lt_002     DOUBLE PRECISION,
    monotonicity    DOUBLE PRECISION,
    quintile_spread DOUBLE PRECISION,
    rolling_ic_60d  DOUBLE PRECISION,
    baseline_ic     DOUBLE PRECISION,
    baseline_ic_ir  DOUBLE PRECISION,
    drop_pct        DOUBLE PRECISION,
    status          VARCHAR,
    family          VARCHAR,
    computed_at     TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (factor, horizon)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_ic_decay_curve (
    factor      VARCHAR NOT NULL,
    lag         INTEGER NOT NULL,
    rank_ic_mean DOUBLE PRECISION,
    PRIMARY KEY (factor, lag)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_rank (
    trading_date DATE NOT NULL,
    symbol       VARCHAR NOT NULL,
    ic_score     DOUBLE PRECISION,
    rank         INTEGER,
    quintile     INTEGER,
    top_factors  TEXT,
    eval_horizon INTEGER DEFAULT 20,
    computed_at  TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (trading_date, symbol)
);

CREATE TABLE IF NOT EXISTS tradingweb_ref.factor_stock_signal (
    trading_date DATE NOT NULL,
    symbol       VARCHAR NOT NULL,
    factor       VARCHAR NOT NULL,
    z_score      DOUBLE PRECISION,
    raw_value    DOUBLE PRECISION,
    family       VARCHAR,
    computed_at  TIMESTAMPTZ DEFAULT NOW(),
    PRIMARY KEY (trading_date, symbol, factor)
);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_factor_date
ON tradingweb_ref.factor_stock_signal (factor, trading_date);

CREATE INDEX IF NOT EXISTS idx_factor_stock_signal_date_symbol
ON tradingweb_ref.factor_stock_signal (trading_date, symbol);
"""


class Command(BaseCommand):
    help = "Compute Factor IC for VN100 universe and write to materialized tables."

    def add_arguments(self, parser):
        parser.add_argument(
            '--write-db', action='store_true',
            help='Write results to DB (default: dry-run, print summary only).',
        )
        parser.add_argument(
            '--start-date', type=str, default='2016-01-01',
            help='Start date for backfill (YYYY-MM-DD). Default: 2016-01-01.',
        )
        parser.add_argument(
            '--end-date', type=str, default=None,
            help='End date (YYYY-MM-DD). Default: today.',
        )
        parser.add_argument(
            '--factors', nargs='+', default=None,
            help='Subset of factor names to compute. Default: all 47.',
        )
        parser.add_argument(
            '--universe', type=str, default='VN100',
            help='Universe index code. Default: VN100.',
        )
        parser.add_argument(
            '--window', type=int, default=60,
            help='Rolling IC window in days. Default: 60.',
        )
        parser.add_argument(
            '--eval-horizon', type=int, default=20,
            help='Horizon for stock ranking (P20 default).',
        )
        parser.add_argument(
            '--rank-signal-history-days', type=int, default=30,
            help='Number of recent trading dates to persist in factor_stock_signal. Default: 30.',
        )
        parser.add_argument(
            '--mode', type=str, default='backfill', choices=['backfill', 'daily'],
            help='backfill=full range (slow, first run). daily=incremental (~2min).',
        )

    def handle(self, *args, **options):
        t_start = time.time()
        write_db = options['write_db']
        mode = options['mode']
        end_date = options['end_date'] or str(date.today())
        factor_names = options['factors']
        roll_days = options['window']
        eval_horizon = options['eval_horizon']
        signal_history_days = max(int(options.get('rank_signal_history_days') or 30), 1)

        # Daily mode: only load recent data (400 days warm-up for 250-day lookback)
        if mode == 'daily':
            start_date = str(date.today() - timedelta(days=400))
        else:
            start_date = options['start_date']

        self.stdout.write(self.style.NOTICE(
            f"{'WRITE' if write_db else 'DRY-RUN'} mode={mode} | "
            f"range={start_date}->{end_date} | "
            f"factors={factor_names or 'all 47'} | "
            f"roll={roll_days}d | eval_horizon=P{eval_horizon}"
        ))

        # ── 1. Load universe ──────────────────────────────────────────────
        self.stdout.write("\n[1/7] Loading universe...")
        symbols = load_universe(options['universe'])
        if not symbols:
            self.stderr.write(self.style.ERROR("No symbols found!"))
            return
        self.stdout.write(f"  Universe: {len(symbols)} symbols")

        # ── 2. Load panels ────────────────────────────────────────────────
        self.stdout.write("\n[2/7] Loading panel data from DB...")
        panels = load_panel(symbols, start_date, end_date)
        if not panels or 'close' not in panels:
            self.stderr.write(self.style.ERROR("Failed to load panel data!"))
            return

        n_dates = len(panels['close'].index)
        n_symbols = len(panels['close'].columns)
        self.stdout.write(f"  Panel: {n_dates} dates x {n_symbols} symbols")
        self.stdout.write(f"  Inputs: {sorted(panels.keys())}")

        # Load industry map — currently unused since neutralize() is not
        # wired into the pipeline. Kept as comment for future use.
        # industry_map = load_industry_map(list(panels['close'].columns))

        # ── 3. Compute factors ────────────────────────────────────────────
        self.stdout.write("\n[3/7] Computing factors...")
        engine = FactorEngine(factor_names)
        factor_values = engine.compute_all(panels)
        self.stdout.write(f"  Computed {len(factor_values)} factors")

        if not factor_values:
            self.stderr.write(self.style.ERROR("No factors computed!"))
            return

        # ── 3b. Cross-section z-score ─────────────────────────────────────
        # Z-score factor values per date (row) to remove scale differences
        # between factors. This ensures IC computation and composite_rank()
        # are not biased by absolute magnitude.
        self.stdout.write("\n[3b] Z-scoring factor values (cross-section)...")
        nan_inf_report: list[str] = []
        for name in sorted(factor_values):
            fv = factor_values[name]
            # Sanitize: replace inf with NaN before z-scoring
            inf_count = np.isinf(fv).sum().sum()
            if inf_count > 0:
                nan_inf_report.append(f"  {name}: {inf_count} inf values replaced")
                fv = fv.replace([np.inf, -np.inf], np.nan)
            # Cross-section z-score: (x - row_mean) / row_std
            row_mean = fv.mean(axis=1)
            row_std = fv.std(axis=1)
            # Guard: if std=0 for a date → all values identical → z=0
            row_std = row_std.replace(0, np.nan)
            z = fv.sub(row_mean, axis=0).div(row_std, axis=0)
            # Post-z NaN count (dates where only 1 symbol or all NaN)
            post_nan_pct = z.isna().mean().mean() * 100
            if post_nan_pct > 50:
                nan_inf_report.append(
                    f"  {name}: {post_nan_pct:.1f}% NaN after z-score (sparse factor)"
                )
            factor_values[name] = z

        if nan_inf_report:
            self.stdout.write("  Spot-check warnings:")
            for line in nan_inf_report:
                self.stdout.write(line)
        self.stdout.write(f"  Z-scored {len(factor_values)} factors")

        # ── 4. Forward returns ────────────────────────────────────────────
        self.stdout.write("\n[4/7] Computing forward returns (next-open proxy + P0)...")
        fwd_rets = forward_returns(panels['open'], panels['close'])
        for lag, df in fwd_rets.items():
            non_nan = df.notna().sum().sum()
            self.stdout.write(f"  P{lag}: {non_nan} non-NaN values")

        # ── 5. Compute IC ─────────────────────────────────────────────────
        self.stdout.write("\n[5/7] Computing IC series per factor x horizon...")

        ic_daily_records = []
        ic_summary_records = []
        decay_records = []

        for factor_name in sorted(factor_values):
            fv = factor_values[factor_name]
            family = FACTOR_FAMILIES.get(factor_name, 'unknown')

            # Per-horizon IC
            decay_curve = {}
            for lag in LAGS:
                if lag not in fwd_rets:
                    continue

                ic_series_df = compute_ic_series(fv, fwd_rets[lag])
                if ic_series_df.empty:
                    continue

                # Daily IC records
                for dt, row in ic_series_df.iterrows():
                    ic_daily_records.append({
                        'factor': factor_name,
                        'horizon': lag,
                        'trading_date': dt,
                        'ic': row.get('ic'),
                        'rank_ic': row.get('rank_ic'),
                        'n_symbols': int(row.get('n', 0)),
                    })

                # IC-IR summary
                rank_ic_s = ic_series_df['rank_ic']
                ir_stats = ic_ir(rank_ic_s, lag)
                roll_ic = rolling_ic(rank_ic_s, roll_days)

                # Decay curve data point
                decay_curve[lag] = ir_stats['ic_mean']

                # Status classification (baseline = 0 for now, can be loaded from registry)
                status_str, drop = decay_status(roll_ic, ir_stats['ic_mean'])
                if factor_name in VWAP_FACTORS and 'amount' not in panels:
                    status_str = 'insufficient_history'

                ic_summary_records.append({
                    'factor': factor_name,
                    'horizon': lag,
                    'ic_mean': ir_stats['ic_mean'],
                    'rank_ic_mean': ir_stats['ic_mean'],  # using rank_ic
                    'ic_std_adj': ir_stats['ic_std_adj'],
                    'ic_ir': ir_stats['ic_ir'],
                    't_stat': ir_stats['t_stat'],
                    'p_ic_gt_002': ir_stats['p_ic_gt_002'],
                    'p_ic_lt_002': ir_stats['p_ic_lt_002'],
                    'rolling_ic_60d': roll_ic,
                    'baseline_ic': 0.0,
                    'baseline_ic_ir': 0.0,
                    'drop_pct': drop,
                    'status': status_str,
                    'family': family,
                })

            # Decay curve records
            for lag_val, ric_mean in decay_curve.items():
                decay_records.append({
                    'factor': factor_name,
                    'lag': lag_val,
                    'rank_ic_mean': ric_mean,
                })

        self.stdout.write(f"  IC daily: {len(ic_daily_records)} records")
        self.stdout.write(f"  IC summary: {len(ic_summary_records)} records")
        self.stdout.write(f"  Decay curve: {len(decay_records)} records")

        # ── 6. Stock ranking ──────────────────────────────────────────────
        self.stdout.write(f"\n[6/7] Computing stock ranking (P{eval_horizon})...")

        # Get IC weights for ranking (rank_ic_mean at eval_horizon for each factor)
        ic_weights = {}
        for rec in ic_summary_records:
            if rec['horizon'] == eval_horizon and rec.get('rank_ic_mean') is not None:
                if not np.isnan(rec['rank_ic_mean']):
                    ic_weights[rec['factor']] = rec['rank_ic_mean']

        # Latest date ranking
        latest_date = panels['close'].index[-1]
        rank_df = composite_rank(ic_weights, factor_values, latest_date)

        signal_dates = list(panels['close'].index[-signal_history_days:])
        stock_signal_records = []
        for factor_name, z_frame in factor_values.items():
            family = FACTOR_FAMILIES.get(factor_name, 'unknown')
            for signal_date in signal_dates:
                if signal_date not in z_frame.index:
                    continue
                signal_values = z_frame.loc[signal_date].dropna()
                for symbol, z_score in signal_values.items():
                    stock_signal_records.append({
                        'trading_date': signal_date,
                        'symbol': symbol,
                        'factor': factor_name,
                        'z_score': float(z_score),
                        'raw_value': None,
                        'family': family,
                    })

        stock_rank_records = []
        for sym, row in rank_df.iterrows():
            stock_rank_records.append({
                'trading_date': latest_date,
                'symbol': sym,
                'ic_score': row['ic_score'],
                'rank': int(row['rank']),
                'quintile': int(row['quintile']),
                'top_factors': row['top_factors'],
                'eval_horizon': eval_horizon,
            })

        self.stdout.write(f"  Stock ranking: {len(stock_rank_records)} stocks")
        self.stdout.write(f"  Stock signals: {len(stock_signal_records)} rows")

        # ── 7. Summary + Write ────────────────────────────────────────────
        self.stdout.write("\n[7/7] Summary:")
        self._print_summary(ic_summary_records, eval_horizon)

        if rank_df is not None and len(rank_df) > 0:
            self.stdout.write(f"\n  Top 10 stocks (P{eval_horizon}):")
            for i, (sym, row) in enumerate(rank_df.head(10).iterrows()):
                self.stdout.write(
                    f"    {i+1:>3}. {sym:<8} score={row['ic_score']:+.4f}  "
                    f"Q{row['quintile']}  [{row['top_factors'][:60]}]"
                )

        if write_db:
            self.stdout.write("\n  Writing to DB...")
            self._write_to_db(
                ic_daily_records,
                ic_summary_records,
                decay_records,
                stock_rank_records,
                stock_signal_records,
                mode=mode,
            )
            self.stdout.write(self.style.SUCCESS("  Written to DB successfully."))
        else:
            self.stdout.write(
                f"\n  DRY-RUN complete. Re-run with --write-db to persist."
            )

        elapsed = time.time() - t_start
        self.stdout.write(f"\n  Total time: {elapsed:.1f}s")

    def _print_summary(self, records, eval_horizon):
        """Print IC summary table to stdout."""
        # Filter to eval_horizon
        h_recs = [r for r in records if r['horizon'] == eval_horizon]
        if not h_recs:
            self.stdout.write("  No IC data for horizon P{eval_horizon}")
            return

        h_recs.sort(key=lambda r: abs(r.get('ic_ir') or 0), reverse=True)

        self.stdout.write(f"\n  {'Factor':<12} {'Family':<12} {'IC_IR':>8} "
                         f"{'IC_mean':>8} {'Status':<18} {'t_stat':>8}")
        self.stdout.write(f"  {'-'*12} {'-'*12} {'-'*8} {'-'*8} {'-'*18} {'-'*8}")

        for r in h_recs[:20]:
            ic_ir_val = r.get('ic_ir') or 0
            ic_mean = r.get('ic_mean') or 0
            t_stat = r.get('t_stat') or 0
            self.stdout.write(
                f"  {r['factor']:<12} {r['family']:<12} {ic_ir_val:>8.3f} "
                f"{ic_mean:>8.4f} {r['status']:<18} {t_stat:>8.2f}"
            )

        if len(h_recs) > 20:
            self.stdout.write(f"  ... and {len(h_recs) - 20} more factors")

    def _write_to_db(self, ic_daily, ic_summary, decay, stock_rank, stock_signal=None, mode='backfill'):
        """Write all records to materialized tables using batch operations."""
        with connection.cursor() as cursor:
            # Ensure tables exist
            for stmt in CREATE_TABLES_SQL.split(';'):
                stmt = stmt.strip()
                if stmt and not stmt.startswith('--'):
                    cursor.execute(stmt)

            self.stdout.write("  Creating tables if needed... done")

            # --- Batch write: factor_ic_daily ---
            if ic_daily:
                self.stdout.write(f"  Writing {len(ic_daily)} ic_daily records...")
                if mode == 'daily':
                    dates = [r['trading_date'] for r in ic_daily]
                    factors = sorted({r['factor'] for r in ic_daily})
                    horizons = sorted({r['horizon'] for r in ic_daily})
                    cursor.execute("""
                        DELETE FROM tradingweb_ref.factor_ic_daily
                        WHERE trading_date BETWEEN %s AND %s
                          AND factor = ANY(%s)
                          AND horizon = ANY(%s)
                    """, [min(dates), max(dates), factors, horizons])
                else:
                    cursor.execute("TRUNCATE tradingweb_ref.factor_ic_daily")
                values = [
                    (r['factor'], r['horizon'], r['trading_date'],
                     r['ic'], r['rank_ic'], r['n_symbols'])
                    for r in ic_daily
                ]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_ic_daily
                        (factor, horizon, trading_date, ic, rank_ic, n_symbols)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, values)
                self.stdout.write(f"  ic_daily: {len(ic_daily)} rows written")

            # --- Batch write: factor_ic_summary ---
            if ic_summary:
                self.stdout.write(f"  Writing {len(ic_summary)} ic_summary records...")
                if mode == 'daily':
                    for factor, horizon in sorted({(r['factor'], r['horizon']) for r in ic_summary}):
                        cursor.execute(
                            "DELETE FROM tradingweb_ref.factor_ic_summary WHERE factor = %s AND horizon = %s",
                            [factor, horizon],
                        )
                else:
                    cursor.execute("TRUNCATE tradingweb_ref.factor_ic_summary")
                values = [
                    (r['factor'], r['horizon'],
                     r.get('ic_mean'), r.get('rank_ic_mean'),
                     r.get('ic_std_adj'), r.get('ic_ir'),
                     r.get('t_stat'), r.get('p_ic_gt_002'), r.get('p_ic_lt_002'),
                     r.get('rolling_ic_60d'), r.get('baseline_ic'), r.get('baseline_ic_ir'),
                     r.get('drop_pct'), r.get('status'), r.get('family'))
                    for r in ic_summary
                ]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_ic_summary
                        (factor, horizon, ic_mean, rank_ic_mean, ic_std_adj, ic_ir,
                         t_stat, p_ic_gt_002, p_ic_lt_002,
                         rolling_ic_60d, baseline_ic, baseline_ic_ir,
                         drop_pct, status, family, computed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                """, values)
                self.stdout.write(f"  ic_summary: {len(ic_summary)} rows written")

            # --- Batch write: factor_ic_decay_curve ---
            if decay:
                self.stdout.write(f"  Writing {len(decay)} decay_curve records...")
                if mode == 'daily':
                    for factor, lag in sorted({(r['factor'], r['lag']) for r in decay}):
                        cursor.execute(
                            "DELETE FROM tradingweb_ref.factor_ic_decay_curve WHERE factor = %s AND lag = %s",
                            [factor, lag],
                        )
                else:
                    cursor.execute("TRUNCATE tradingweb_ref.factor_ic_decay_curve")
                values = [(r['factor'], r['lag'], r['rank_ic_mean']) for r in decay]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_ic_decay_curve
                        (factor, lag, rank_ic_mean)
                    VALUES (%s, %s, %s)
                """, values)
                self.stdout.write(f"  decay_curve: {len(decay)} rows written")

            # --- Batch write: factor_stock_signal ---
            stock_signal = stock_signal or []
            if stock_signal:
                self.stdout.write(f"  Writing {len(stock_signal)} stock_signal records...")
                dates = [r['trading_date'] for r in stock_signal]
                cursor.execute("""
                    DELETE FROM tradingweb_ref.factor_stock_signal
                    WHERE trading_date BETWEEN %s AND %s
                """, [min(dates), max(dates)])
                values = [
                    (
                        r['trading_date'], r['symbol'], r['factor'],
                        r.get('z_score'), r.get('raw_value'), r.get('family'),
                    )
                    for r in stock_signal
                ]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_stock_signal
                        (trading_date, symbol, factor, z_score, raw_value, family, computed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, NOW())
                """, values)
                self.stdout.write(f"  stock_signal: {len(stock_signal)} rows written")

            # --- Batch write: factor_stock_rank ---
            if stock_rank:
                self.stdout.write(f"  Writing {len(stock_rank)} stock_rank records...")
                cursor.execute("""
                    DELETE FROM tradingweb_ref.factor_stock_rank
                    WHERE trading_date = %s
                """, [stock_rank[0]['trading_date']])
                values = [
                    (r['trading_date'], r['symbol'], r['ic_score'],
                     r['rank'], r['quintile'], r['top_factors'], r['eval_horizon'])
                    for r in stock_rank
                ]
                cursor.executemany("""
                    INSERT INTO tradingweb_ref.factor_stock_rank
                        (trading_date, symbol, ic_score, rank, quintile,
                         top_factors, eval_horizon, computed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                """, values)
                self.stdout.write(f"  stock_rank: {len(stock_rank)} rows written")

        logger.info(
            "DB write complete: %d daily, %d summary, %d decay, %d ranks, %d signals",
            len(ic_daily), len(ic_summary), len(decay), len(stock_rank), len(stock_signal or []),
        )
