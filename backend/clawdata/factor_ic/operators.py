"""
Vectorized operator library for factor computation on wide-panel DataFrames.

Convention:
  - Panel = DataFrame with index=trading_date, columns=symbol.
  - Time-series ops (X, d) roll along axis=0 (dates) per symbol column.
  - Cross-section ops apply per row (single date, all symbols).
  - NaN propagates naturally; min_periods defaults to window size d.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Cross-section operators (per-date, across symbols)
# ---------------------------------------------------------------------------

def RANK(X: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional percentile rank, 0..1."""
    return X.rank(axis=1, pct=True)


def SCALE(X: pd.DataFrame, k: float = 1.0) -> pd.DataFrame:
    """Cross-section: scale so sum of abs = k."""
    abs_sum = X.abs().sum(axis=1)
    abs_sum = abs_sum.replace(0, np.nan)
    return X.div(abs_sum, axis=0) * k


def IND_DEMEAN(X: pd.DataFrame) -> pd.DataFrame:
    """Cross-section demean: subtract row mean from each element.

    Replaces .groupby(level='date').transform(lambda x: x - x.mean())
    on multi-index Series. On wide panel, this is simply subtracting
    the row mean.
    """
    return X.sub(X.mean(axis=1), axis=0)


# ---------------------------------------------------------------------------
# Time-series operators (per-symbol, across dates)
# ---------------------------------------------------------------------------

def DELAY(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Lag by d periods."""
    return X.shift(d)


def DELTA(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """X - X.shift(d)."""
    return X - X.shift(d)


def RETURNS(X: pd.DataFrame, d: int = 1) -> pd.DataFrame:
    """Percentage return over d periods."""
    return X / X.shift(d) - 1


def SUM(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).sum()


def MEAN(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).mean()


SMA = MEAN
TS_MEAN = MEAN  # alias used by CF factors


def STDDEV(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).std()


STD = STDDEV


def TS_MAX(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).max()


def TS_MIN(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).min()


def TS_ARGMAX(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Index of max within rolling window (0 = most recent)."""
    return X.rolling(d, min_periods=d).apply(
        lambda v: d - 1 - np.argmax(v), raw=True
    )


def TS_ARGMIN(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Index of min within rolling window (0 = most recent)."""
    return X.rolling(d, min_periods=d).apply(
        lambda v: d - 1 - np.argmin(v), raw=True
    )


HIGHDAY = TS_ARGMAX
LOWDAY = TS_ARGMIN


def TS_RANK(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Rolling percentile rank of the last element within window d."""
    def _rank_last(v):
        s = pd.Series(v)
        return s.rank(pct=True).iloc[-1]
    return X.rolling(d, min_periods=d).apply(_rank_last, raw=False)


def PROD(X: pd.DataFrame, d: int) -> pd.DataFrame:
    return X.rolling(d, min_periods=d).apply(np.prod, raw=True)


def COUNT(cond: pd.DataFrame, d: int) -> pd.DataFrame:
    """Count True/1 values in rolling window."""
    return cond.astype(float).rolling(d, min_periods=d).sum()


# ---------------------------------------------------------------------------
# Element-wise operators
# ---------------------------------------------------------------------------

def SIGN(X: pd.DataFrame) -> pd.DataFrame:
    return np.sign(X)


def ABS(X: pd.DataFrame) -> pd.DataFrame:
    return X.abs()


def LOG(X: pd.DataFrame) -> pd.DataFrame:
    return np.log(X.clip(lower=1e-10))


def SIGNEDPOWER(X: pd.DataFrame, e) -> pd.DataFrame:
    """sign(X) * |X|^e."""
    return np.sign(X) * (X.abs() ** e)


def MAX(a, b):
    """Element-wise max. Handles DataFrame vs scalar."""
    if isinstance(b, (pd.DataFrame, pd.Series)):
        return a.where(a > b, b)
    return a.clip(lower=b)


def MIN(a, b):
    """Element-wise min. Handles DataFrame vs scalar."""
    if isinstance(b, (pd.DataFrame, pd.Series)):
        return a.where(a < b, b)
    return a.clip(upper=b)


def IF(cond, a, b):
    """Element-wise conditional: where cond is True → a, else → b."""
    if not isinstance(a, pd.DataFrame):
        a = pd.DataFrame(a, index=cond.index, columns=cond.columns)
    if not isinstance(b, pd.DataFrame):
        b = pd.DataFrame(b, index=cond.index, columns=cond.columns)
    return a.where(cond, b)


# ---------------------------------------------------------------------------
# Weighted / regression operators
# ---------------------------------------------------------------------------

def WMA(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Weighted moving average — linearly increasing weights (newest heaviest)."""
    w = np.arange(1, d + 1, dtype=float)
    return X.rolling(d, min_periods=d).apply(
        lambda v: np.dot(v, w) / w.sum(), raw=True
    )


def DECAY_LINEAR(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Alpha101 decay linear: weights d, d-1, ..., 1 (oldest heaviest)."""
    w = np.arange(d, 0, -1, dtype=float)
    w_sum = w.sum()
    return X.rolling(d, min_periods=d).apply(
        lambda v: np.dot(v, w) / w_sum, raw=True
    )


DECAYLINEAR = DECAY_LINEAR  # alias used by GTJA factors


def CORRELATION(X: pd.DataFrame, Y: pd.DataFrame, d: int) -> pd.DataFrame:
    """Rolling pairwise Pearson correlation."""
    return X.rolling(d, min_periods=d).corr(Y)


def COVARIANCE(X: pd.DataFrame, Y: pd.DataFrame, d: int) -> pd.DataFrame:
    """Rolling pairwise covariance."""
    return X.rolling(d, min_periods=d).cov(Y)


def REGBETA(X: pd.DataFrame, d: int) -> pd.DataFrame:
    """Slope of linear regression X vs time-index over window d."""
    idx = np.arange(d, dtype=float)
    idx_demean = idx - idx.mean()
    ss_idx = np.dot(idx_demean, idx_demean)

    def _slope(v):
        if np.isnan(v).any():
            return np.nan
        v_demean = v - v.mean()
        return np.dot(v_demean, idx_demean) / ss_idx

    return X.rolling(d, min_periods=d).apply(_slope, raw=True)


SLOPE = REGBETA  # alias used by GTJA116


def SEQUENCE(d: int) -> np.ndarray:
    return np.arange(1, d + 1)


# ---------------------------------------------------------------------------
# Convenience aliases for factor class-strings
# ---------------------------------------------------------------------------

def ADV(volume: pd.DataFrame, d: int) -> pd.DataFrame:
    """Average daily volume over d periods."""
    return MEAN(volume, d)


# ---------------------------------------------------------------------------
# Namespace dict for engine exec
# ---------------------------------------------------------------------------

def get_operator_namespace() -> dict:
    """Return dict of all operators for use in exec() namespace."""
    return {
        # Cross-section
        'RANK': RANK,
        'SCALE': SCALE,
        'IND_DEMEAN': IND_DEMEAN,
        # Time-series
        'DELAY': DELAY,
        'DELTA': DELTA,
        'RETURNS': RETURNS,
        'SUM': SUM,
        'MEAN': MEAN,
        'SMA': SMA,
        'TS_MEAN': TS_MEAN,
        'STDDEV': STDDEV,
        'STD': STD,
        'TS_MAX': TS_MAX,
        'TS_MIN': TS_MIN,
        'TS_ARGMAX': TS_ARGMAX,
        'TS_ARGMIN': TS_ARGMIN,
        'HIGHDAY': HIGHDAY,
        'LOWDAY': LOWDAY,
        'TS_RANK': TS_RANK,
        'PROD': PROD,
        'COUNT': COUNT,
        # Element-wise
        'SIGN': SIGN,
        'ABS': ABS,
        'LOG': LOG,
        'SIGNEDPOWER': SIGNEDPOWER,
        'MAX': MAX,
        'MIN': MIN,
        'IF': IF,
        # Weighted / regression
        'WMA': WMA,
        'DECAY_LINEAR': DECAY_LINEAR,
        'DECAYLINEAR': DECAYLINEAR,
        'CORRELATION': CORRELATION,
        'COVARIANCE': COVARIANCE,
        'REGBETA': REGBETA,
        'SLOPE': SLOPE,
        'SEQUENCE': SEQUENCE,
        # Aliases
        'ADV': ADV,
        # Builtins
        'np': np,
        'pd': pd,
    }
