"""
Composite IC-weighted stock ranking.

Uses IC-weighted factor z-scores to produce a single composite score per stock,
then ranks stocks by that score.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _direction(rank_ic_mean: float | None) -> int:
    if rank_ic_mean is None:
        return 1
    if np.isnan(rank_ic_mean):
        return 1
    return 1 if rank_ic_mean >= 0 else -1


def _assign_rank_columns(out: pd.DataFrame, score_col: str = "score") -> pd.DataFrame:
    out = out.dropna(subset=[score_col]).copy()
    if out.empty:
        out["rank"] = pd.Series(dtype=int)
        out["quintile"] = pd.Series(dtype=int)
        return out

    out["rank"] = out[score_col].rank(ascending=False, method="first").astype(int)
    try:
        out["quintile"] = pd.qcut(
            out[score_col].rank(method="first"), 5, labels=False
        ).astype(int) + 1
    except ValueError:
        out["quintile"] = 0

    return out.sort_values("rank")


def single_factor_rank(
    signals: pd.DataFrame,
    factor: str,
    rank_ic_mean: float | None,
    ic_ir: float | None = None,
    status: str | None = None,
) -> pd.DataFrame:
    required = {"symbol", "z_score"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {sorted(missing)}")

    direction = _direction(rank_ic_mean)
    out = signals[["symbol", "z_score"]].copy()
    out["factor"] = factor
    out["direction"] = direction
    out["score"] = out["z_score"] * direction
    out["rank_ic_mean"] = rank_ic_mean
    out["ic_ir"] = ic_ir
    out["status"] = status
    return _assign_rank_columns(out, "score")


WEAK_FACTOR_STATUSES = {"CRITICAL_DECAY", "DIRECTION_FLIP", "insufficient_history"}


def _quality_weight(ic_ir: float | None) -> float:
    if ic_ir is None:
        return 1.0
    if np.isnan(ic_ir):
        return 1.0
    return min(abs(float(ic_ir)), 2.0) / 2.0


def custom_combo_rank(
    signals: pd.DataFrame,
    factor_quality: dict[str, dict],
    combo: list[dict],
) -> tuple[pd.DataFrame, dict]:
    required = {"symbol", "factor", "z_score"}
    missing = required - set(signals.columns)
    if missing:
        raise ValueError(f"signals missing columns: {sorted(missing)}")

    score_parts: list[pd.Series] = []
    excluded: list[str] = []
    warnings: list[str] = []
    contribution_frames: list[pd.DataFrame] = []

    for leg in combo:
        factor = str(leg["factor"])
        user_weight = float(leg["weight"])
        factor_signals = signals[signals["factor"] == factor].copy()
        if factor_signals.empty:
            excluded.append(factor)
            continue

        quality = factor_quality.get(factor, {})
        status = quality.get("status")
        if status in WEAK_FACTOR_STATUSES:
            warnings.append(f"{factor}: status={status}")

        direction = _direction(quality.get("rank_ic_mean"))
        quality_weight = _quality_weight(quality.get("ic_ir"))
        factor_signals["contribution"] = (
            factor_signals["z_score"] * user_weight * direction * quality_weight
        )
        contribution_frames.append(
            factor_signals[["symbol", "factor", "contribution"]]
        )
        score_parts.append(factor_signals.set_index("symbol")["contribution"])

    if not score_parts:
        empty = pd.DataFrame(columns=["symbol", "score", "rank", "quintile", "top_factors"])
        return empty, {"excluded_factors": excluded, "warnings": warnings}

    score = pd.concat(score_parts, axis=1).sum(axis=1, min_count=1)
    out = pd.DataFrame({"symbol": score.index, "score": score.values})

    contributions = pd.concat(contribution_frames, ignore_index=True)

    def top_factors(symbol: str) -> str:
        rows = contributions[contributions["symbol"] == symbol].copy()
        rows = rows.reindex(rows["contribution"].abs().sort_values(ascending=False).index)
        return "|".join(
            f"{row.factor}:{row.contribution:+.3f}"
            for row in rows.head(3).itertuples(index=False)
        )

    out["top_factors"] = [top_factors(symbol) for symbol in out["symbol"]]
    out = _assign_rank_columns(out, "score")
    return out, {"excluded_factors": excluded, "warnings": warnings}


def composite_rank(
    ic_weights: dict[str, float],
    z_panel: dict[str, pd.DataFrame],
    date,
) -> pd.DataFrame:
    """Compute IC-weighted composite score and rank stocks.

    Args:
        ic_weights: dict {factor_name -> rolling rank_ic at chosen horizon}.
                    Sign matters: + = Long, - = Short.
        z_panel: dict {factor_name -> DataFrame[date × symbol]} of
                 neutralized+zscore factor values.
        date: the date to rank.

    Returns:
        DataFrame with columns [ic_score, rank, quintile, top_factors],
        index = symbol, sorted by rank ascending.
    """
    contrib: dict[str, pd.Series] = {}
    for f, w in ic_weights.items():
        if f not in z_panel:
            continue
        if date not in z_panel[f].index:
            continue
        contrib[f] = w * z_panel[f].loc[date]

    if not contrib:
        return pd.DataFrame(
            columns=['ic_score', 'rank', 'quintile', 'top_factors']
        )

    C = pd.DataFrame(contrib)  # [symbol × factor]
    score = C.sum(axis=1)

    out = pd.DataFrame({'ic_score': score})
    out = out.dropna(subset=['ic_score'])

    if len(out) == 0:
        out['rank'] = pd.Series(dtype=int)
        out['quintile'] = pd.Series(dtype=int)
        out['top_factors'] = pd.Series(dtype=str)
        return out

    out['rank'] = out['ic_score'].rank(ascending=False, method='first').astype(int)

    try:
        out['quintile'] = pd.qcut(
            out['ic_score'].rank(method='first'), 5, labels=False
        ).astype(int) + 1
    except ValueError:
        out['quintile'] = 0

    # Top 3 contributing factors (by |weight*z|)
    def _top3(sym):
        if sym not in C.index:
            return ''
        s = C.loc[sym].dropna()
        s = s.reindex(s.abs().sort_values(ascending=False).index)
        return '|'.join(f'{f}:{v:+.3f}' for f, v in s.head(3).items())

    out['top_factors'] = [_top3(s) for s in out.index]

    return out.sort_values('rank')
