"""
Query functions for Factor IC materialized tables.

Pattern follows moneyflow_queries.py: raw SQL via django.db.connection.
"""
from __future__ import annotations

from typing import Any

from clawdata.db import structured_connection


def _date_to_string(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


def _number_to_float(value: Any) -> float | None:
    if value is None:
        return None
    f = float(value)
    # NaN / Inf are not valid JSON — convert to None
    if f != f or f == float('inf') or f == float('-inf'):
        return None
    return f


def fetch_factor_ic_summary(
    horizon: int | None = None,
    family: str | None = None,
) -> dict[str, Any]:
    """Fetch IC summary for all factors.

    Returns list of factor summary rows, sorted by |IC-IR| descending.
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")

        clauses = []
        params: list[Any] = []

        if horizon is not None:
            clauses.append("horizon = %s")
            params.append(horizon)
        if family:
            clauses.append("family = %s")
            params.append(family)

        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""

        cursor.execute(f"""
            SELECT
                factor, horizon, family,
                ic_mean, rank_ic_mean, ic_std_adj, ic_ir,
                t_stat, p_ic_gt_002, p_ic_lt_002,
                rolling_ic_60d, baseline_ic, baseline_ic_ir,
                drop_pct, status, computed_at
            FROM tradingweb_ref.factor_ic_summary
            {where}
            ORDER BY ABS(ic_ir) DESC NULLS LAST
        """, params)

        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    return {
        'count': len(rows),
        'rows': [
            {
                'factor': r['factor'],
                'horizon': r['horizon'],
                'family': r.get('family'),
                'ic_mean': _number_to_float(r.get('ic_mean')),
                'rank_ic_mean': _number_to_float(r.get('rank_ic_mean')),
                'ic_std_adj': _number_to_float(r.get('ic_std_adj')),
                'ic_ir': _number_to_float(r.get('ic_ir')),
                't_stat': _number_to_float(r.get('t_stat')),
                'p_ic_gt_002': _number_to_float(r.get('p_ic_gt_002')),
                'p_ic_lt_002': _number_to_float(r.get('p_ic_lt_002')),
                'rolling_ic_60d': _number_to_float(r.get('rolling_ic_60d')),
                'baseline_ic': _number_to_float(r.get('baseline_ic')),
                'baseline_ic_ir': _number_to_float(r.get('baseline_ic_ir')),
                'drop_pct': _number_to_float(r.get('drop_pct')),
                'status': r.get('status'),
                'computed_at': _date_to_string(r.get('computed_at')),
            }
            for r in rows
        ],
    }


def fetch_factor_ic_decay(factor: str) -> dict[str, Any]:
    """Fetch IC decay curve for a single factor (rank_ic_mean at each lag)."""
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute("""
            SELECT lag, rank_ic_mean
            FROM tradingweb_ref.factor_ic_decay_curve
            WHERE factor = %s
            ORDER BY lag
        """, [factor])

        points = [
            {'lag': row[0], 'rank_ic_mean': _number_to_float(row[1])}
            for row in cursor.fetchall()
        ]

    return {
        'factor': factor,
        'points': points,
    }


def fetch_factor_stock_rank(
    trading_date: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Fetch stock ranking for a given date."""
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")

        if trading_date:
            date_clause = "WHERE trading_date = %s"
            params: list[Any] = [trading_date]
        else:
            date_clause = "WHERE trading_date = (SELECT MAX(trading_date) FROM tradingweb_ref.factor_stock_rank)"
            params = []

        cursor.execute(f"""
            SELECT
                trading_date, symbol, ic_score, rank, quintile,
                top_factors, eval_horizon
            FROM tradingweb_ref.factor_stock_rank
            {date_clause}
            ORDER BY rank
            LIMIT %s
        """, params + [limit])

        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    actual_date = rows[0]['trading_date'] if rows else trading_date

    # Fetch available dates for navigation (last 30 trading dates)
    with structured_connection().cursor() as cursor:
        cursor.execute("""
            SELECT DISTINCT trading_date
            FROM tradingweb_ref.factor_stock_rank
            ORDER BY trading_date DESC
            LIMIT 30
        """)
        available_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

    return {
        'date': _date_to_string(actual_date),
        'count': len(rows),
        'available_dates': available_dates,
        'rows': [
            {
                'symbol': r['symbol'],
                'ic_score': _number_to_float(r.get('ic_score')),
                'rank': r.get('rank'),
                'quintile': r.get('quintile'),
                'top_factors': r.get('top_factors'),
                'eval_horizon': r.get('eval_horizon'),
            }
            for r in rows
        ],
    }


def fetch_factor_ranking(
    mode: str = "composite",
    trading_date: str | None = None,
    limit: int = 100,
    horizon: int = 20,
    factor: str | None = None,
    combo: list[dict] | None = None,
) -> dict[str, Any]:
    """Fetch stock ranking by composite, single factor, or custom factor combo."""
    if mode not in {"composite", "single", "custom"}:
        raise ValueError("mode must be composite, single, or custom")
    if mode == "single" and not factor:
        raise ValueError("factor is required for single ranking mode")
    if mode == "custom" and not combo:
        raise ValueError("combo is required for custom ranking mode")

    from clawdata.factor_ic.ranking import custom_combo_rank, single_factor_rank
    import pandas as pd

    requested_factors: list[str] = []
    if mode == "single":
        requested_factors = [str(factor)]
    elif mode == "custom":
        requested_factors = [str(leg["factor"]) for leg in combo or []]

    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")

        if trading_date:
            date_sql = "%s"
            date_params: list[Any] = [trading_date]
        else:
            date_sql = "(SELECT MAX(trading_date) FROM tradingweb_ref.factor_stock_signal)"
            date_params = []

        signal_params = list(date_params)
        factor_filter = ""
        if requested_factors:
            factor_filter = "AND factor = ANY(%s)"
            signal_params.append(requested_factors)

        cursor.execute(f"""
            SELECT trading_date, symbol, factor, z_score, family
            FROM tradingweb_ref.factor_stock_signal
            WHERE trading_date = {date_sql}
              {factor_filter}
              AND z_score IS NOT NULL
            ORDER BY symbol, factor
        """, signal_params)
        signal_columns = [col[0] for col in cursor.description]
        signal_rows = [dict(zip(signal_columns, row)) for row in cursor.fetchall()]

        quality_params: list[Any] = [horizon]
        quality_filter = ""
        if requested_factors:
            quality_filter = "AND factor = ANY(%s)"
            quality_params.append(requested_factors)

        cursor.execute(f"""
            SELECT factor, rank_ic_mean, ic_ir, status, family
            FROM tradingweb_ref.factor_ic_summary
            WHERE horizon = %s
              {quality_filter}
        """, quality_params)
        quality_columns = [col[0] for col in cursor.description]
        quality_rows = [dict(zip(quality_columns, row)) for row in cursor.fetchall()]

        cursor.execute("""
            SELECT DISTINCT trading_date
            FROM tradingweb_ref.factor_stock_signal
            ORDER BY trading_date DESC
            LIMIT 30
        """)
        available_dates = [_date_to_string(r[0]) for r in cursor.fetchall()]

    signals = pd.DataFrame(
        signal_rows,
        columns=["trading_date", "symbol", "factor", "z_score", "family"],
    )
    actual_date = _date_to_string(signal_rows[0]["trading_date"]) if signal_rows else trading_date
    quality = {
        row["factor"]: {
            **row,
            "rank_ic_mean": _number_to_float(row.get("rank_ic_mean")),
            "ic_ir": _number_to_float(row.get("ic_ir")),
        }
        for row in quality_rows
    }

    if mode == "composite":
        combo_all = [{"factor": row["factor"], "weight": 1.0} for row in quality_rows]
        ranked, meta = custom_combo_rank(signals, quality, combo_all)
    elif mode == "single":
        q = quality.get(factor or "", {})
        ranked = single_factor_rank(
            signals=signals,
            factor=factor or "",
            rank_ic_mean=q.get("rank_ic_mean"),
            ic_ir=q.get("ic_ir"),
            status=q.get("status"),
        )
        meta = {"warnings": [], "excluded_factors": []}
    else:
        ranked, meta = custom_combo_rank(signals, quality, combo or [])

    ranked = ranked.head(limit)
    return {
        "mode": mode,
        "horizon": horizon,
        "factor": factor,
        "combo": combo or [],
        "date": actual_date,
        "count": len(ranked),
        "available_dates": available_dates,
        "warnings": meta.get("warnings", []),
        "excluded_factors": meta.get("excluded_factors", []),
        "rows": [
            {
                "symbol": row.symbol,
                "ic_score": _number_to_float(getattr(row, "score", None)),
                "rank": int(row.rank) if getattr(row, "rank", None) == getattr(row, "rank", None) else None,
                "quintile": int(row.quintile) if getattr(row, "quintile", None) == getattr(row, "quintile", None) else None,
                "top_factors": getattr(row, "top_factors", None),
                "eval_horizon": horizon,
                "factor": getattr(row, "factor", factor),
                "z_score": _number_to_float(getattr(row, "z_score", None)),
                "direction": getattr(row, "direction", None),
            }
            for row in ranked.itertuples(index=False)
        ],
    }


def fetch_factor_ic_heatmap() -> dict[str, Any]:
    """Fetch heatmap data: rank_ic_mean per factor × horizon.

    Returns a matrix-like structure for the frontend heatmap.
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '15s'")
        cursor.execute("""
            SELECT factor, horizon, rank_ic_mean, ic_ir, status, family
            FROM tradingweb_ref.factor_ic_summary
            ORDER BY factor, horizon
        """)

        columns = [col[0] for col in cursor.description]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    # Group by factor
    factors: dict[str, dict] = {}
    horizons = set()

    for r in rows:
        fname = r['factor']
        h = r['horizon']
        horizons.add(h)

        if fname not in factors:
            factors[fname] = {
                'factor': fname,
                'family': r.get('family'),
                'ic_by_horizon': {},
                'ic_ir_by_horizon': {},
                'status_by_horizon': {},
            }
        factors[fname]['ic_by_horizon'][str(h)] = _number_to_float(r.get('rank_ic_mean'))
        factors[fname]['ic_ir_by_horizon'][str(h)] = _number_to_float(r.get('ic_ir'))
        factors[fname]['status_by_horizon'][str(h)] = r.get('status')

    # Fetch freshness metadata
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '5s'")
        cursor.execute("""
            SELECT
                (SELECT MAX(trading_date)
                 FROM tradingweb_ref.factor_ic_daily
                 WHERE horizon = 1
                   AND rank_ic IS NOT NULL
                   AND rank_ic::text != 'NaN'
                ) AS last_ic_date,
                (SELECT MAX(trading_date)
                 FROM tradingweb_ref.factor_stock_rank
                ) AS last_ranking_date,
                (SELECT MAX(computed_at)
                 FROM tradingweb_ref.factor_ic_summary
                ) AS computed_at
        """)
        meta_row = cursor.fetchone()

    return {
        'horizons': sorted(horizons),
        'factors': list(factors.values()),
        'last_ic_date': _date_to_string(meta_row[0]) if meta_row else None,
        'last_ranking_date': _date_to_string(meta_row[1]) if meta_row else None,
        'computed_at': _date_to_string(meta_row[2]) if meta_row else None,
    }


def fetch_factor_ic_daily_series(
    factor: str,
    horizon: int,
    start_date: str | None = None,
) -> dict[str, Any]:
    """Fetch daily IC time-series with rolling 60-day IC-IR.

    Returns arrays for chart rendering:
    - dates: trading dates
    - rank_ic: daily rank IC values
    - rolling_ic_ir_60d: rolling 60-day IC-IR (avg/stddev)
    """
    with structured_connection().cursor() as cursor:
        cursor.execute("SET statement_timeout TO '30s'")

        date_clause = ""
        params: list[Any] = [factor, horizon]
        if start_date:
            date_clause = "AND trading_date >= %s"
            params.append(start_date)

        cursor.execute(f"""
            SELECT
                trading_date,
                rank_ic,
                AVG(rank_ic) OVER w / NULLIF(STDDEV(rank_ic) OVER w, 0)
                    AS rolling_ic_ir_60d
            FROM tradingweb_ref.factor_ic_daily
            WHERE factor = %s
              AND horizon = %s
              AND rank_ic IS NOT NULL
              AND rank_ic::text != 'NaN'
              {date_clause}
            WINDOW w AS (
                ORDER BY trading_date
                ROWS BETWEEN 59 PRECEDING AND CURRENT ROW
            )
            ORDER BY trading_date
        """, params)

        dates = []
        rank_ic = []
        rolling_ic_ir = []
        for row in cursor.fetchall():
            dates.append(_date_to_string(row[0]))
            rank_ic.append(_number_to_float(row[1]))
            rolling_ic_ir.append(_number_to_float(row[2]))

    return {
        'factor': factor,
        'horizon': horizon,
        'count': len(dates),
        'data': {
            'dates': dates,
            'rank_ic': rank_ic,
            'rolling_ic_ir_60d': rolling_ic_ir,
        },
    }


def _parse_top_factors_text(raw: Any) -> list[dict[str, Any]]:
    """Parse ``CF150:+0.265|CF106:+0.225`` style text into structured list."""
    if raw is None:
        return []
    if isinstance(raw, list):
        out: list[dict[str, Any]] = []
        for item in raw:
            if isinstance(item, dict) and item.get("factor"):
                out.append(
                    {
                        "factor": str(item["factor"]),
                        "contribution": _number_to_float(item.get("contribution") or item.get("value")),
                    }
                )
            elif isinstance(item, str) and item.strip():
                out.extend(_parse_top_factors_text(item))
        return out
    text = str(raw).strip()
    if not text:
        return []
    parts: list[dict[str, Any]] = []
    for token in text.split("|"):
        token = token.strip()
        if not token:
            continue
        if ":" in token:
            name, _, val = token.partition(":")
            parts.append({"factor": name.strip(), "contribution": _number_to_float(val.strip())})
        else:
            parts.append({"factor": token, "contribution": None})
    return parts


def fetch_factor_ic_stock_snapshot(
    symbol: str,
    trading_date: str | None = None,
    eval_horizon: int = 20,
    top_n_factors: int = 8,
    include_rank_history: int = 5,
    include_peer_reference: bool = True,
    peer_n: int = 3,
) -> dict[str, Any]:
    """Read-only Factor IC stock snapshot for chat (K26/K28/K29).

    Never invents rank/score. Returns structured coverage:
    - IN_UNIVERSE when symbol is on the board
    - OUT_OF_UNIVERSE / FACTOR_IC_NOT_IN_UNIVERSE when board exists but symbol missing
    - BOARD_UNAVAILABLE / FACTOR_IC_UNAVAILABLE when no board rows
    """
    ticker = (symbol or "").strip().upper()
    horizon = int(eval_horizon or 20)
    top_n = max(1, min(int(top_n_factors or 8), 8))
    history_n = max(0, min(int(include_rank_history or 0), 10))
    peer_limit = max(0, min(int(peer_n or 0), 10))

    base: dict[str, Any] = {
        "ticker": ticker,
        "as_of": None,
        "eval_horizon": horizon,
        "universe": "VN100",
        "universe_size": 0,
        "rank": None,
        "quintile": None,
        "ic_score": None,
        "percentile_approx": None,
        "top_factors": [],
        "rank_history": [],
        "warnings": [],
        "freshness": {"age_sessions_est": None, "stale": None, "computed_at": None},
    }

    if not ticker:
        return {
            **base,
            "ok": False,
            "coverage": "TICKER_REQUIRED",
            "error": "TICKER_REQUIRED",
            "message": "Ticker is required for Factor IC stock snapshot.",
            "top_factors": [],
        }

    try:
        with structured_connection().cursor() as cursor:
            cursor.execute("SET statement_timeout TO '15s'")

            if trading_date:
                board_as_of = trading_date
            else:
                cursor.execute(
                    "SELECT MAX(trading_date) FROM tradingweb_ref.factor_stock_rank"
                )
                row = cursor.fetchone()
                board_as_of = _date_to_string(row[0]) if row and row[0] is not None else None

            if not board_as_of:
                return {
                    **base,
                    "ok": False,
                    "coverage": "BOARD_UNAVAILABLE",
                    "error": "FACTOR_IC_UNAVAILABLE",
                    "message": "Factor IC board is unavailable (no ranking dates).",
                    "suggested_pillars": [
                        "get_fundamentals",
                        "get_health_score",
                        "get_ohlcv_summary",
                    ],
                }

            base["as_of"] = board_as_of

            cursor.execute(
                """
                SELECT COUNT(*) FROM tradingweb_ref.factor_stock_rank
                WHERE trading_date = %s
                """,
                [board_as_of],
            )
            universe_size = int(cursor.fetchone()[0] or 0)
            base["universe_size"] = universe_size

            if universe_size <= 0:
                return {
                    **base,
                    "ok": False,
                    "coverage": "BOARD_UNAVAILABLE",
                    "error": "FACTOR_IC_UNAVAILABLE",
                    "message": "Factor IC board is empty for this as_of.",
                    "suggested_pillars": [
                        "get_fundamentals",
                        "get_health_score",
                        "get_ohlcv_summary",
                    ],
                }

            cursor.execute(
                """
                SELECT trading_date, symbol, ic_score, rank, quintile, top_factors, eval_horizon
                FROM tradingweb_ref.factor_stock_rank
                WHERE trading_date = %s AND UPPER(symbol) = %s
                LIMIT 1
                """,
                [board_as_of, ticker],
            )
            columns = [col[0] for col in cursor.description]
            rank_row = cursor.fetchone()
            rank_data = dict(zip(columns, rank_row)) if rank_row else None

            peer_ref = None
            if include_peer_reference and peer_limit > 0:
                cursor.execute(
                    """
                    SELECT symbol, rank, quintile, ic_score
                    FROM tradingweb_ref.factor_stock_rank
                    WHERE trading_date = %s
                    ORDER BY rank ASC NULLS LAST
                    LIMIT %s
                    """,
                    [board_as_of, peer_limit],
                )
                top_peers = [
                    {
                        "symbol": r[0],
                        "rank": r[1],
                        "quintile": r[2],
                        "ic_score": _number_to_float(r[3]),
                    }
                    for r in cursor.fetchall()
                ]
                cursor.execute(
                    """
                    SELECT symbol, rank, quintile, ic_score
                    FROM tradingweb_ref.factor_stock_rank
                    WHERE trading_date = %s
                    ORDER BY rank DESC NULLS LAST
                    LIMIT %s
                    """,
                    [board_as_of, peer_limit],
                )
                bottom_peers = [
                    {
                        "symbol": r[0],
                        "rank": r[1],
                        "quintile": r[2],
                        "ic_score": _number_to_float(r[3]),
                    }
                    for r in cursor.fetchall()
                ]
                peer_ref = {
                    "label": "VN100 Factor IC board reference only — not a score for the queried ticker",
                    "top": top_peers,
                    "bottom": bottom_peers,
                }

            if rank_data is None:
                payload = {
                    **base,
                    "ok": False,
                    "coverage": "OUT_OF_UNIVERSE",
                    "error": "FACTOR_IC_NOT_IN_UNIVERSE",
                    "message_key": "factor_ic.not_in_universe",
                    "message": (
                        "Ticker is outside the Factor IC VN100 board for this as_of; "
                        "no stock rank/score is available."
                    ),
                    "rank": None,
                    "quintile": None,
                    "ic_score": None,
                    "top_factors": [],
                    "suggested_pillars": [
                        "get_fundamentals",
                        "get_health_score",
                        "get_ohlcv_summary",
                    ],
                }
                if peer_ref is not None:
                    payload["peer_universe_reference"] = peer_ref
                return payload

            # IN_UNIVERSE path
            rank_val = rank_data.get("rank")
            quintile_val = rank_data.get("quintile")
            ic_score = _number_to_float(rank_data.get("ic_score"))
            percentile = None
            if rank_val is not None and universe_size > 0:
                try:
                    percentile = round(100.0 * (1.0 - (float(rank_val) - 1.0) / float(universe_size)), 1)
                except (TypeError, ValueError, ZeroDivisionError):
                    percentile = None

            parsed_factors = _parse_top_factors_text(rank_data.get("top_factors"))[:top_n]
            factor_names = [f["factor"] for f in parsed_factors if f.get("factor")]

            quality_by_factor: dict[str, dict[str, Any]] = {}
            if factor_names:
                cursor.execute(
                    """
                    SELECT factor, family, rank_ic_mean, ic_ir, status, computed_at
                    FROM tradingweb_ref.factor_ic_summary
                    WHERE horizon = %s AND factor = ANY(%s)
                    """,
                    [horizon, factor_names],
                )
                for r in cursor.fetchall():
                    quality_by_factor[str(r[0])] = {
                        "factor": str(r[0]),
                        "family": r[1],
                        "rank_ic_mean": _number_to_float(r[2]),
                        "ic_ir": _number_to_float(r[3]),
                        "status": r[4],
                        "computed_at": _date_to_string(r[5]),
                    }

            z_by_factor: dict[str, float | None] = {}
            raw_by_factor: dict[str, float | None] = {}
            if factor_names:
                cursor.execute(
                    """
                    SELECT factor, z_score, raw_value
                    FROM tradingweb_ref.factor_stock_signal
                    WHERE trading_date = %s
                      AND UPPER(symbol) = %s
                      AND factor = ANY(%s)
                    """,
                    [board_as_of, ticker, factor_names],
                )
                for r in cursor.fetchall():
                    z_by_factor[str(r[0])] = _number_to_float(r[1])
                    raw_by_factor[str(r[0])] = _number_to_float(r[2])

            warnings: list[str] = []
            top_factors: list[dict[str, Any]] = []
            computed_at = None
            for item in parsed_factors:
                fname = item["factor"]
                q = quality_by_factor.get(fname) or {}
                status = q.get("status")
                ic_ir = q.get("ic_ir")
                rank_ic_mean = q.get("rank_ic_mean")
                if ic_ir is None and fname in quality_by_factor:
                    warnings.append(f"NaN_or_missing_ic_ir:{fname}")
                if status in {"CRITICAL_DECAY", "DIRECTION_FLIP", "WARNING"}:
                    warnings.append(f"{status}:{fname}")
                direction_note = "positive_ic"
                if rank_ic_mean is not None and rank_ic_mean < 0:
                    direction_note = "negative_ic"
                if q.get("computed_at") and not computed_at:
                    computed_at = q.get("computed_at")
                top_factors.append(
                    {
                        "factor": fname,
                        "family": q.get("family"),
                        "contribution": item.get("contribution"),
                        "z_score": z_by_factor.get(fname),
                        # Often NULL in prod — prefer z_score when raw is missing
                        "raw_value": raw_by_factor.get(fname),
                        "rank_ic_mean": rank_ic_mean,
                        "ic_ir": ic_ir,
                        "status": status,
                        "direction_note": direction_note,
                    }
                )

            rank_history: list[dict[str, Any]] = []
            if history_n > 0:
                cursor.execute(
                    """
                    SELECT trading_date, rank, quintile, ic_score
                    FROM tradingweb_ref.factor_stock_rank
                    WHERE UPPER(symbol) = %s
                      AND trading_date <= %s
                    ORDER BY trading_date DESC
                    LIMIT %s
                    """,
                    [ticker, board_as_of, history_n],
                )
                for r in cursor.fetchall():
                    rank_history.append(
                        {
                            "as_of": _date_to_string(r[0]),
                            "rank": r[1],
                            "quintile": r[2],
                            "ic_score": _number_to_float(r[3]),
                        }
                    )

            # Freshness: calendar-day age of board as_of vs server local date (K28)
            age_sessions_est = None
            stale = False
            try:
                from datetime import date as date_cls

                as_of_date = date_cls.fromisoformat(str(board_as_of)[:10])
                today = date_cls.today()
                age_sessions_est = max(0, (today - as_of_date).days)
                # Boards older than ~3 calendar days are treated as stale for chat
                stale = age_sessions_est > 3
                if stale:
                    warnings.append(f"stale_board:age_days={age_sessions_est}")
            except Exception:
                age_sessions_est = None
                stale = None

            return {
                **base,
                "ok": True,
                "coverage": "IN_UNIVERSE",
                "rank": rank_val,
                "quintile": quintile_val,
                "ic_score": ic_score,
                "percentile_approx": percentile,
                "top_factors": top_factors,
                "rank_history": rank_history,
                "warnings": warnings,
                "freshness": {
                    "age_sessions_est": age_sessions_est,
                    "stale": stale,
                    "computed_at": computed_at,
                },
                "eval_horizon": rank_data.get("eval_horizon") or horizon,
            }
    except Exception as exc:
        return {
            **base,
            "ok": False,
            "coverage": "BOARD_UNAVAILABLE",
            "error": "FACTOR_IC_UNAVAILABLE",
            "message": "Factor IC snapshot query failed.",
            "warnings": [f"query_error:{type(exc).__name__}"],
            "suggested_pillars": [
                "get_fundamentals",
                "get_health_score",
                "get_ohlcv_summary",
            ],
        }


def _rank_row_slim(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "symbol": r.get("symbol"),
        "rank": r.get("rank"),
        "quintile": r.get("quintile"),
        "ic_score": r.get("ic_score"),
    }


def _compute_rank_movers(
    current_rows: list[dict[str, Any]],
    *,
    trading_date: str | None,
    available_dates: list[str] | None,
    top_n: int,
) -> list[dict[str, Any]]:
    """Optional 5-session-ish movers: compare latest board vs prior available date (cheap)."""
    if not current_rows or not available_dates:
        return []
    as_of = trading_date or (available_dates[0] if available_dates else None)
    # available_dates is newest-first from fetch_factor_stock_rank
    prior = None
    for d in available_dates:
        if as_of and d == as_of:
            continue
        if as_of is None or d < as_of:
            prior = d
            break
        if d != as_of:
            prior = d
            break
    if not prior:
        return []
    try:
        prev_board = fetch_factor_stock_rank(trading_date=prior, limit=100)
    except Exception:
        return []
    prev_map = {
        (r.get("symbol") or "").upper(): r.get("rank")
        for r in (prev_board.get("rows") or [])
        if r.get("symbol")
    }
    if not prev_map:
        return []
    movers: list[dict[str, Any]] = []
    for r in current_rows:
        sym = (r.get("symbol") or "").upper()
        if not sym or sym not in prev_map:
            continue
        cur_rank = r.get("rank")
        prev_rank = prev_map[sym]
        if cur_rank is None or prev_rank is None:
            continue
        try:
            delta = int(prev_rank) - int(cur_rank)  # positive = improved (rank number down)
        except (TypeError, ValueError):
            continue
        if delta == 0:
            continue
        movers.append(
            {
                "symbol": sym,
                "rank": cur_rank,
                "prior_rank": prev_rank,
                "rank_delta": delta,
                "prior_as_of": prior,
            }
        )
    # Largest absolute moves first; cap small for payload
    movers.sort(key=lambda m: abs(m.get("rank_delta") or 0), reverse=True)
    return movers[: max(top_n, 5)]


def fetch_factor_ic_market_overview(
    horizon: int = 20,
    top_n: int = 10,
    trading_date: str | None = None,
    include_rank_movers: bool = True,
) -> dict[str, Any]:
    """Full market overview (Gate B): STRONG/STABLE by |ic_ir|, caution lists, top/bottom ranks.

    Read-only from materialized tables — never recomputes FactorEngine.
    """
    horizon = int(horizon or 20)
    top_n = max(1, min(int(top_n or 10), 20))
    try:
        summary = fetch_factor_ic_summary(horizon=horizon)
        board = fetch_factor_stock_rank(trading_date=trading_date, limit=100)
        rows = board.get("rows") or []
        top = rows[:top_n]
        bottom = list(reversed(rows[-top_n:])) if rows else []
        usable: list[dict[str, Any]] = []
        caution: list[dict[str, Any]] = []
        other_status: list[dict[str, Any]] = []
        caution_by_status: dict[str, list[dict[str, Any]]] = {
            "CRITICAL_DECAY": [],
            "DIRECTION_FLIP": [],
            "WARNING": [],
            "INSUFFICIENT_HISTORY": [],
            "OTHER": [],
        }
        for r in summary.get("rows") or []:
            status_raw = r.get("status")
            status = (status_raw or "").upper()
            entry = {
                "factor": r.get("factor"),
                "family": r.get("family"),
                "ic_ir": r.get("ic_ir"),
                "rank_ic_mean": r.get("rank_ic_mean"),
                "status": status_raw,
            }
            if status in {"STRONG", "STABLE"}:
                usable.append(entry)
            elif status in {"WARNING", "CRITICAL_DECAY", "DIRECTION_FLIP"}:
                caution.append(entry)
                caution_by_status[status].append(entry)
            else:
                # insufficient_history and any other non-usable status — do not silently drop
                caution.append(entry)
                other_status.append(entry)
                if status == "INSUFFICIENT_HISTORY":
                    caution_by_status["INSUFFICIENT_HISTORY"].append(entry)
                else:
                    caution_by_status["OTHER"].append(entry)
        # Already sorted by |ic_ir| from summary query; re-sort for safety
        usable.sort(key=lambda e: abs(e.get("ic_ir") or 0.0), reverse=True)
        caution.sort(key=lambda e: abs(e.get("ic_ir") or 0.0), reverse=True)
        other_status.sort(key=lambda e: abs(e.get("ic_ir") or 0.0), reverse=True)
        for key in caution_by_status:
            caution_by_status[key] = caution_by_status[key][:10]

        rank_movers: list[dict[str, Any]] = []
        if include_rank_movers and rows:
            rank_movers = _compute_rank_movers(
                rows,
                trading_date=board.get("date") or trading_date,
                available_dates=list(board.get("available_dates") or []),
                top_n=top_n,
            )

        return {
            "ok": True,
            "as_of": board.get("date"),
            "eval_horizon": horizon,
            "universe": "VN100",
            "universe_size": board.get("count") or len(rows),
            "usable_factors": usable[:15],
            "caution_factors": caution[:15],
            "other_status_factors": other_status[:10],
            "caution_by_status": {
                "CRITICAL_DECAY": caution_by_status["CRITICAL_DECAY"],
                "DIRECTION_FLIP": caution_by_status["DIRECTION_FLIP"],
                "WARNING": caution_by_status["WARNING"],
                "INSUFFICIENT_HISTORY": caution_by_status["INSUFFICIENT_HISTORY"],
                "OTHER": caution_by_status["OTHER"],
            },
            "top": [_rank_row_slim(r) for r in top],
            "bottom": [_rank_row_slim(r) for r in bottom],
            "rank_movers": rank_movers,
            "interpretation_hints": [
                "Market Factor IC board — VN100 only",
                "STRONG/STABLE sorted by |ic_ir| at eval_horizon",
                "Quintile 5 = strongest fifth; quintile 1 = weakest fifth",
                "CRITICAL_DECAY / DIRECTION_FLIP / WARNING / insufficient_history are quality cautions — not trade signals",
                "Not expected return, win probability, or price target",
            ],
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": "FACTOR_IC_UNAVAILABLE",
            "message": "Factor IC market overview failed.",
            "warnings": [f"query_error:{type(exc).__name__}"],
            "top": [],
            "bottom": [],
            "usable_factors": [],
            "caution_factors": [],
            "other_status_factors": [],
            "caution_by_status": {
                "CRITICAL_DECAY": [],
                "DIRECTION_FLIP": [],
                "WARNING": [],
                "INSUFFICIENT_HISTORY": [],
                "OTHER": [],
            },
            "rank_movers": [],
            "interpretation_hints": [],
        }
