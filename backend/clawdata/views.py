from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .cache import (
    cached_view,
    TTL_ICB,
    TTL_STOCK_OVERVIEW,
    TTL_COMPANY_DETAIL,
    TTL_DAILY_CANDLES,
    TTL_HEALTH_SCORE,
    TTL_FINANCIALS,
    TTL_INTRADAY,
    TTL_MACRO,
    TTL_FUNDAMENTAL,
    TTL_BIG_SNAPSHOT,
)
from .queries import (
    CompanyEventParams,
    DailyCandleParams,
    FinancialReportParams,
    FundamentalParams,
    StockOverviewParams,
    fetch_adjustment_status,
    fetch_company_detail,
    fetch_company_dividends,
    fetch_company_events,
    fetch_daily_candles,
    fetch_financial_reports,
    fetch_fundamental_analysis,
    fetch_icb_levels,
    fetch_stock_overview,
)
from .intraday_queries import IntradayStatisticsParams, fetch_intraday_statistics
from .macro_queries import MacroHeatmapParams, fetch_macro_heatmap
from .health_scoring import (
    build_health_score_response,
    build_industry_ranking_response,
    calculate_health_score,
    fetch_available_periods,
)
from .index_groups import fetch_index_group
from .microstructure_queries import (
    FlowBarsParams,
    MicrostructureScannerParams,
    fetch_flow_bars,
    fetch_microstructure_scanner,
)
from .moneyflow_queries import (
    fetch_foreign_moneyflow,
    fetch_moneyflow_dates,
    fetch_moneyflow_overview,
    fetch_proprietary_moneyflow,
    fetch_sector_moneyflow,
    fetch_sector_moneyflow_detail,
)
from .derivatives_queries import (
    fetch_derivatives_overview,
    fetch_statistics_dates,
    fetch_volume_profile,
)
from .footprint_queries import FootprintParams, fetch_footprint
from .big_snapshot_queries import BigSnapshotParams, fetch_big_snapshot


class ClawBigSnapshotView(APIView):
    permission_classes = []

    @cached_view('big_snapshot', TTL_BIG_SNAPSHOT)
    def get(self, request):
        try:
            params = BigSnapshotParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_big_snapshot(params))


class ClawStockOverviewView(APIView):
    permission_classes = []

    @cached_view('stocks', TTL_STOCK_OVERVIEW)
    def get(self, request):
        try:
            params = StockOverviewParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(fetch_stock_overview(params))


class ClawCompanyDetailView(APIView):
    permission_classes = []

    @cached_view('company', TTL_COMPANY_DETAIL, key_args=['ticker'])
    def get(self, request, ticker):
        payload = fetch_company_detail(ticker.upper())
        if payload is None:
            return Response(
                {
                    'error': {
                        'code': 'not_found',
                        'message': 'Company not found',
                        'details': {'ticker': ticker.upper()},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(payload)


class ClawDailyCandlesView(APIView):
    permission_classes = []

    @cached_view('candles', TTL_DAILY_CANDLES, key_args=['ticker'])
    def get(self, request, ticker):
        try:
            params = DailyCandleParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_daily_candles(ticker.upper(), params))


class ClawCompanyEventsView(APIView):
    permission_classes = []

    def get(self, request, ticker):
        try:
            params = CompanyEventParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_company_events(ticker.upper(), params))


class ClawCompanyDividendsView(APIView):
    permission_classes = []

    def get(self, request, ticker):
        try:
            params = CompanyEventParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_company_dividends(ticker.upper(), params))


class ClawFundamentalView(APIView):
    permission_classes = []

    @cached_view('fundamental', TTL_FUNDAMENTAL, key_args=['ticker'])
    def get(self, request, ticker):
        params = FundamentalParams.from_query(request.query_params)
        return Response(fetch_fundamental_analysis(ticker, params))


class ClawAdjustmentStatusView(APIView):
    permission_classes = []

    def get(self, request, ticker):
        return Response(fetch_adjustment_status(ticker.upper()))


class ClawFinancialReportsView(APIView):
    permission_classes = []

    @cached_view('financials', TTL_FINANCIALS)
    def get(self, request):
        try:
            params = FinancialReportParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_financial_reports(params))


class ClawICBLevelView(APIView):
    permission_classes = []

    @cached_view('icb', TTL_ICB, key_args=['level'])
    def get(self, request, level):
        parent_params = {
            2: 'icb_level1',
            3: 'icb_level2',
            4: 'icb_level3',
            5: 'icb_level4',
        }
        parent_code = request.query_params.get(parent_params.get(level, ''))
        return Response(fetch_icb_levels(level, parent_code))


class ClawIndexGroupView(APIView):
    permission_classes = []

    def get(self, request, index_code):
        try:
            return Response(fetch_index_group(index_code))
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_index_group',
                        'message': str(exc),
                        'details': {'index_code': index_code},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )


class ClawIntradayStatisticsView(APIView):
    permission_classes = []

    @cached_view('intraday', TTL_INTRADAY)
    def get(self, request):
        try:
            params = IntradayStatisticsParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_intraday_statistics(params))


class ClawMacroHeatmapView(APIView):
    permission_classes = []

    @cached_view('macro', TTL_MACRO)
    def get(self, request):
        try:
            params = MacroHeatmapParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': str(exc),
                        'details': {'detail': str(exc)},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_macro_heatmap(params))


class ClawHealthScoreView(APIView):
    permission_classes = []

    @cached_view('health', TTL_HEALTH_SCORE, key_args=['ticker'])
    def get(self, request, ticker):
        period_type = request.query_params.get('period_type', 'quarterly')
        if period_type not in ('quarterly', 'yearly'):
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': 'period_type must be quarterly or yearly',
                        'details': {'period_type': period_type},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        year = request.query_params.get('year')
        if year is not None:
            try:
                year = int(year)
            except (TypeError, ValueError):
                return Response(
                    {
                        'error': {
                            'code': 'invalid_query',
                            'message': 'year must be an integer',
                            'details': {'year': year},
                        }
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        period = request.query_params.get('period')

        result = calculate_health_score(
            ticker=ticker.upper(),
            period_type=period_type,
            year=year,
            period=period,
        )
        if result is None:
            return Response(
                {
                    'error': {
                        'code': 'not_found',
                        'message': 'Health score data not available for this ticker',
                        'details': {'ticker': ticker.upper()},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(build_health_score_response(result))


class ClawHealthScorePeriodsView(APIView):
    permission_classes = []

    @cached_view('health-periods', TTL_HEALTH_SCORE, key_args=['ticker'])
    def get(self, request, ticker):
        period_type = request.query_params.get('period_type', 'quarterly')
        if period_type not in ('quarterly', 'yearly'):
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': 'period_type must be quarterly or yearly',
                        'details': {'period_type': period_type},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        periods = fetch_available_periods(ticker.upper(), period_type)
        return Response(periods)


class ClawHealthScoreRankingView(APIView):
    permission_classes = []

    @cached_view('health-ranking', TTL_HEALTH_SCORE, key_args=['ticker'])
    def get(self, request, ticker):
        period_type = request.query_params.get('period_type', 'quarterly')
        if period_type not in ('quarterly', 'yearly'):
            return Response(
                {
                    'error': {
                        'code': 'invalid_query',
                        'message': 'period_type must be quarterly or yearly',
                        'details': {'period_type': period_type},
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        year = request.query_params.get('year')
        if year is not None:
            try:
                year = int(year)
            except (TypeError, ValueError):
                return Response(
                    {
                        'error': {
                            'code': 'invalid_query',
                            'message': 'year must be an integer',
                            'details': {'year': year},
                        }
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        period = request.query_params.get('period')

        result = build_industry_ranking_response(
            ticker=ticker.upper(),
            period_type=period_type,
            year=year,
            period=period,
        )
        if result is None:
            return Response(
                {
                    'error': {
                        'code': 'not_found',
                        'message': 'Industry ranking not available for this ticker',
                        'details': {'ticker': ticker.upper()},
                    }
                },
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(result)


# ---------------------------------------------------------------------------
# Statistics sub-tabs (Microstructure, Money Flow, Derivatives)
# ---------------------------------------------------------------------------

class MicrostructureScannerView(APIView):
    permission_classes = []

    def get(self, request):
        try:
            params = MicrostructureScannerParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_microstructure_scanner(params))


class FlowBarsView(APIView):
    permission_classes = []

    def get(self, request):
        try:
            params = FlowBarsParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_flow_bars(params))


class FootprintView(APIView):
    permission_classes = []

    def get(self, request):
        try:
            params = FootprintParams.from_query(request.query_params)
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_footprint(params))


class MoneyflowOverviewView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        return Response(fetch_moneyflow_overview(date))


class MoneyflowDatesView(APIView):
    permission_classes = []

    def get(self, request):
        return Response(fetch_moneyflow_dates())


class MoneyflowSectorsView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        return Response(fetch_sector_moneyflow(date))


class MoneyflowSectorDetailView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        icb_code = request.query_params.get('icb_code')
        if not icb_code:
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'icb_code is required'}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_sector_moneyflow_detail(date, icb_code))


class MoneyflowForeignView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        return Response(fetch_foreign_moneyflow(date))


class MoneyflowProprietaryView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        return Response(fetch_proprietary_moneyflow(date))


class DerivativesOverviewView(APIView):
    permission_classes = []

    def get(self, request):
        date = request.query_params.get('date')
        return Response(fetch_derivatives_overview(date))


class VolumeProfileView(APIView):
    permission_classes = []

    def get(self, request):
        contract = request.query_params.get('contract')
        if not contract:
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'contract is required'}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        date = request.query_params.get('date')
        return Response(fetch_volume_profile(contract, date))


class StatisticsDatesView(APIView):
    permission_classes = []

    def get(self, request):
        return Response(fetch_statistics_dates())


# ---------------------------------------------------------------------------
# Factor IC sub-tab
# ---------------------------------------------------------------------------

class FactorICSummaryView(APIView):
    permission_classes = []

    @cached_view('factor-ic-summary', TTL_FUNDAMENTAL)
    def get(self, request):
        from .factor_ic_queries import fetch_factor_ic_summary
        horizon = request.query_params.get('horizon')
        family = request.query_params.get('family')
        if horizon:
            try:
                horizon = int(horizon)
            except (TypeError, ValueError):
                return Response(
                    {'error': {'code': 'invalid_query', 'message': 'horizon must be integer'}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response(fetch_factor_ic_summary(horizon, family))


class FactorICHeatmapView(APIView):
    permission_classes = []

    @cached_view('factor-ic-heatmap', TTL_FUNDAMENTAL)
    def get(self, request):
        from .factor_ic_queries import fetch_factor_ic_heatmap
        return Response(fetch_factor_ic_heatmap())


class FactorICDecayView(APIView):
    permission_classes = []

    @cached_view('factor-ic-decay', TTL_FUNDAMENTAL)
    def get(self, request):
        from .factor_ic_queries import fetch_factor_ic_decay
        factor = request.query_params.get('factor')
        if not factor:
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'factor is required'}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_factor_ic_decay(factor))


class FactorICRankingView(APIView):
    permission_classes = []

    @cached_view('factor-ic-ranking', TTL_FUNDAMENTAL)
    def get(self, request):
        import json
        from .factor_ic_queries import fetch_factor_ranking

        date = request.query_params.get('date')
        mode = request.query_params.get('mode', 'composite')
        factor = request.query_params.get('factor')
        combo_raw = request.query_params.get('combo')

        limit = request.query_params.get('limit', 100)
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            limit = 100

        try:
            horizon = int(request.query_params.get('horizon', 20))
        except (TypeError, ValueError):
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'horizon must be integer'}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        combo = None
        if combo_raw:
            try:
                combo = json.loads(combo_raw)
            except json.JSONDecodeError:
                return Response(
                    {'error': {'code': 'invalid_query', 'message': 'combo must be valid JSON'}},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            return Response(fetch_factor_ranking(mode, date, limit, horizon, factor, combo))
        except ValueError as exc:
            return Response(
                {'error': {'code': 'invalid_query', 'message': str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )


class FactorICDailySeriesView(APIView):
    permission_classes = []

    @cached_view('factor-ic-daily-series', TTL_FUNDAMENTAL)
    def get(self, request):
        from .factor_ic_queries import fetch_factor_ic_daily_series
        factor = request.query_params.get('factor')
        horizon = request.query_params.get('horizon')
        start_date = request.query_params.get('start_date')
        if not factor or not horizon:
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'factor and horizon are required'}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            horizon = int(horizon)
        except (TypeError, ValueError):
            return Response(
                {'error': {'code': 'invalid_query', 'message': 'horizon must be integer'}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(fetch_factor_ic_daily_series(factor, horizon, start_date))

