"""
IC computation: forward returns, daily IC, IC-IR, neutralization, quintile metrics.

All functions operate on pandas DataFrames/Series. No DB access.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Standard horizons (trading days)
LAGS = [0, 1, 2, 3, 5, 10, 20, 60]


# ---------------------------------------------------------------------------
# Forward returns - next-open proxy convention
# ---------------------------------------------------------------------------

def forward_returns(
    open_panel: pd.DataFrame,
    close_proxy_panel: pd.DataFrame,
    lags: list[int] | None = None,
) -> dict[int, pd.DataFrame]:
    """Compute forward returns for multiple horizons.

    Next-open proxy convention:
      P0  = close_proxy[T] / open[T] - 1
      P1+ = close_proxy[T+lag] / close_proxy[T] - 1

    In Phase 1, close_proxy_panel is adjusted close_price. In Phase 3 it
    should become COALESCE(ic_prereference_close, close_price).

    Args:
        open_panel: DataFrame [date × symbol] of open prices.
        close_proxy_panel: DataFrame of next-open proxy prices.
        lags: list of horizon periods. Default = LAGS.

    Returns:
        dict[lag -> DataFrame[date × symbol]] of forward returns.
    """
    if lags is None:
        lags = LAGS
    out = {}
    for lag in lags:
        if lag == 0:
            out[lag] = close_proxy_panel / open_panel - 1.0
        else:
            out[lag] = close_proxy_panel.shift(-lag) / close_proxy_panel - 1.0
    return out


# ---------------------------------------------------------------------------
# Daily IC
# ---------------------------------------------------------------------------

def daily_ic(
    factor_row: pd.Series,
    ret_row: pd.Series,
    min_symbols: int = 10,
) -> dict[str, float]:
    """Compute IC for a single date (cross-sectional).

    Returns both Pearson IC and Spearman rank_ic.
    """
    s = pd.concat([factor_row, ret_row], axis=1).dropna()
    n = len(s)
    if n <= min_symbols:
        return {'ic': np.nan, 'rank_ic': np.nan, 'n': n}

    f, r = s.iloc[:, 0], s.iloc[:, 1]
    ic = float(f.corr(r))                          # Pearson
    rank_ic = float(f.rank().corr(r.rank()))        # Spearman
    return {'ic': ic, 'rank_ic': rank_ic, 'n': n}


def compute_ic_series(
    factor_panel: pd.DataFrame,
    fwd_ret_panel: pd.DataFrame,
    min_symbols: int = 10,
) -> pd.DataFrame:
    """Compute daily IC series for one factor × one horizon.

    Args:
        factor_panel: DataFrame [date × symbol] factor values.
        fwd_ret_panel: DataFrame [date × symbol] forward returns.

    Returns:
        DataFrame with columns ['ic', 'rank_ic', 'n'], index = dates.
    """
    # Align indices
    common_dates = factor_panel.index.intersection(fwd_ret_panel.index)
    records = []

    for dt in common_dates:
        f_row = factor_panel.loc[dt]
        r_row = fwd_ret_panel.loc[dt]
        row = daily_ic(f_row, r_row, min_symbols)
        row['trading_date'] = dt
        records.append(row)

    if not records:
        return pd.DataFrame(columns=['trading_date', 'ic', 'rank_ic', 'n'])

    df = pd.DataFrame(records).set_index('trading_date')
    return df


# ---------------------------------------------------------------------------
# IC-IR (non-overlapping subsample)
# ---------------------------------------------------------------------------

def ic_ir(
    ic_series: pd.Series,
    period: int,
) -> dict[str, float]:
    """Compute IC-IR using non-overlapping subsample for std.

    Args:
        ic_series: Series of daily IC values.
        period: horizon period for subsampling.

    Returns:
        dict with ic_mean, ic_std_adj, ic_ir, t_stat, p_ic_gt_002, p_ic_lt_002.
    """
    ic_clean = ic_series.dropna()
    if len(ic_clean) < 5:
        return {
            'ic_mean': np.nan,
            'ic_std_adj': np.nan,
            'ic_ir': np.nan,
            't_stat': np.nan,
            'p_ic_gt_002': np.nan,
            'p_ic_lt_002': np.nan,
        }

    step = max(1, period)
    sub = ic_clean.iloc[::step]
    std_adj = float(sub.std())
    mean_all = float(ic_clean.mean())

    std_all = float(ic_clean.std())
    t_stat = (mean_all / (std_all / np.sqrt(len(ic_clean)))) if std_all > 0 else 0.0

    return {
        'ic_mean': mean_all,
        'ic_std_adj': std_adj,
        'ic_ir': (mean_all / std_adj) if std_adj > 0 else 0.0,
        't_stat': t_stat,
        'p_ic_gt_002': float((ic_clean > 0.02).mean()),
        'p_ic_lt_002': float((ic_clean < -0.02).mean()),
    }


# ---------------------------------------------------------------------------
# Neutralization pipeline — DEAD CODE
# Not wired into compute_factor_ic pipeline. The main pipeline uses
# cross-section z-scoring instead (simpler, sufficient for v1).
# Kept for future use when full mcap+industry OLS neutralization is needed.
# ---------------------------------------------------------------------------

# def neutralize(
#     df: pd.DataFrame,
#     factor_col: str = 'factor_value',
#     mcap_col: str = 'market_cap',
#     industry_col: str = 'industry',
# ) -> pd.DataFrame:
#     """Neutralize factor values: MAD-clip → mcap-OLS → industry-OLS → z-score.
#
#     Args:
#         df: DataFrame with columns [date, symbol, factor_value, market_cap, industry].
#             Must have these columns; date is used for grouping.
#
#     Returns:
#         DataFrame with neutralized factor_value, fillna(0).
#     """
#     df = df.copy()
#     df[factor_col] = df[factor_col].replace([np.inf, -np.inf], np.nan)
#
#     for fn in (_mad_clip, _mcap_neut, _ind_neut, _zscore):
#         df = df.groupby('date', group_keys=False).apply(
#             fn, factor_col=factor_col, mcap_col=mcap_col, industry_col=industry_col
#         )
#
#     df[factor_col] = df[factor_col].fillna(0.0)
#     return df
#
#
# def _mad_clip(g, factor_col='factor_value', **kwargs):
#     """Median absolute deviation clipping (3σ equivalent)."""
#     f = g[factor_col]
#     med = f.median()
#     mad = (f - med).abs().median()
#     if mad == 0:
#         return g
#     s = 1.4826 * mad
#     g = g.copy()
#     g[factor_col] = f.clip(med - 3 * s, med + 3 * s)
#     return g
#
#
# def _mcap_neut(g, factor_col='factor_value', mcap_col='market_cap', **kwargs):
#     """Market-cap neutralization via OLS residual on log(mcap)."""
#     v = g[mcap_col].notna() & (g[mcap_col] > 0) & g[factor_col].notna()
#     if v.sum() < 3:
#         return g
#
#     y = g.loc[v, factor_col].values.astype(float)
#     X = np.log(g.loc[v, mcap_col].values.astype(float))
#     X = np.column_stack([np.ones(len(X)), X])
#
#     try:
#         beta = np.linalg.lstsq(X, y, rcond=None)[0]
#         resid = y - X @ beta
#     except np.linalg.LinAlgError:
#         return g
#
#     g = g.copy()
#     g[factor_col] = np.nan
#     g.loc[g.index[v], factor_col] = resid
#     return g
#
#
# def _ind_neut(g, factor_col='factor_value', industry_col='industry', **kwargs):
#     """Industry neutralization via OLS residual on industry dummies."""
#     v = g[factor_col].notna()
#     ind = g.loc[v, industry_col].fillna('UNK')
#     dummies = pd.get_dummies(ind, prefix='ind', dtype=float)
#
#     if v.sum() < dummies.shape[1] + 2:
#         return g
#
#     y = g.loc[v, factor_col].values.astype(float)
#     X = dummies.values
#
#     try:
#         beta = np.linalg.lstsq(X, y, rcond=None)[0]
#         resid = y - X @ beta
#     except np.linalg.LinAlgError:
#         return g
#
#     g = g.copy()
#     g[factor_col] = np.nan
#     g.loc[g.index[v], factor_col] = resid
#     return g
#
#
# def _zscore(g, factor_col='factor_value', **kwargs):
#     """Cross-sectional z-score."""
#     f = g[factor_col]
#     s = f.std()
#     g = g.copy()
#     if s > 0:
#         g[factor_col] = (f - f.mean()) / s
#     else:
#         g[factor_col] = 0.0
#     return g


# ---------------------------------------------------------------------------
# Quintile spread + monotonicity
# ---------------------------------------------------------------------------

def quintile_metrics(
    df: pd.DataFrame,
    factor_col: str = 'factor_value',
    ret_col: str = 'fwd_ret',
    n: int = 5,
) -> dict[str, float]:
    """Quintile spread and monotonicity for a factor.

    Args:
        df: DataFrame with columns [date, factor_col, ret_col].
    """
    d = df.dropna(subset=[factor_col, ret_col]).copy()
    if len(d) < n * 5:
        return {'spread': 0.0, 'monotonicity': 0.0}

    def _assign_q(g):
        g = g.copy()
        try:
            g['_q'] = pd.qcut(
                g[factor_col].rank(method='first'), n, labels=False
            ) + 1
        except ValueError:
            g['_q'] = np.nan
        return g

    d = d.groupby('date', group_keys=False).apply(_assign_q)
    d = d.dropna(subset=['_q'])

    qret = d.groupby('_q')[ret_col].mean()
    if len(qret) < n:
        return {'spread': 0.0, 'monotonicity': 0.0}

    spread = float(qret.iloc[-1] - qret.iloc[0])
    mono = abs(float(pd.Series(np.arange(1, n + 1)).corr(qret.reset_index(drop=True))))
    return {'spread': spread, 'monotonicity': mono}


# ---------------------------------------------------------------------------
# Rolling IC + decay status
# ---------------------------------------------------------------------------

def rolling_ic(ic_by_date: pd.Series, roll_days: int = 60) -> float:
    """Mean IC over last roll_days dates."""
    s = ic_by_date.dropna()
    if len(s) == 0:
        return 0.0
    return float(s.iloc[-roll_days:].mean())


def decay_status(
    rolling_val: float,
    baseline: float,
) -> tuple[str, float]:
    """Classify IC health vs baseline.

    Returns (status, drop_pct).
    """
    if abs(baseline) < 0.005:
        return 'insufficient_history', 0.0

    drop_pct = (rolling_val - baseline) / abs(baseline) * 100

    if (rolling_val < 0) != (baseline < 0):
        return 'DIRECTION_FLIP', drop_pct
    if abs(rolling_val) < 0.015:
        return 'CRITICAL_DECAY', drop_pct
    if drop_pct < -50:
        return 'WARNING', drop_pct
    if abs(drop_pct) < 30:
        return 'STABLE', drop_pct
    return 'STRONG', drop_pct
