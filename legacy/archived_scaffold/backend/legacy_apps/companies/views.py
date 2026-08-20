from rest_framework import viewsets, filters, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from django.db import connection
from django.db.models import Max
from django_filters.rest_framework import DjangoFilterBackend

from .models import Company, ICBLevel1, ICBLevel2, ICBLevel3, ICBLevel4, ICBLevel5
from financials.models import HealthCurrentPeriod, IndustryWeight
from .serializers import (
    CompanyListSerializer,
    CompanyDetailSerializer,
    ICBLevel1Serializer,
    ICBLevel2Serializer,
    ICBLevel3Serializer,
    ICBLevel4Serializer,
    ICBLevel5Serializer
)
from .filters import CompanyFilter
from core.pagination import StandardResultsSetPagination

# Backward compatibility aliases
Sector = ICBLevel1
Industry = ICBLevel5
SectorSerializer = ICBLevel1Serializer
IndustrySerializer = ICBLevel5Serializer


def _fetch_claw_icb_levels(level: int, parent_code: str | None = None):
    clauses = ['icb_level = %s']
    params = [level]
    if parent_code:
        clauses.append('parent_icb_code = %s')
        params.append(parent_code)

    sql = f"""
        SELECT icb_code, icb_name, parent_icb_code
        FROM equity_core.icb_industry
        WHERE {' AND '.join(clauses)}
        ORDER BY icb_code
    """
    with connection.cursor() as cursor:
        cursor.execute("SET statement_timeout TO '10s'")
        cursor.execute(sql, params)
        rows = cursor.fetchall()

    return [
        {
            'id': row[0],
            'name': row[1],
            'name_en': None,
            'name_cn': None,
            'name_tw': None,
            'parent_icb_code': row[2],
        }
        for row in rows
    ]


class ICBLevel1ViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for ICB Level 1 (Industry)
    
    list: Get all ICB Level 1 entries (no pagination for reference data)
    retrieve: Get ICB Level 1 details by id
    """
    queryset = ICBLevel1.objects.all()
    serializer_class = ICBLevel1Serializer
    pagination_class = None

    def list(self, request, *args, **kwargs):
        return Response(_fetch_claw_icb_levels(1))


class ICBLevel2ViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for ICB Level 2 (Supersector)
    """
    queryset = ICBLevel2.objects.select_related('icb_level1').all()
    serializer_class = ICBLevel2Serializer
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['icb_level1']

    def list(self, request, *args, **kwargs):
        parent = request.query_params.get('icb_level1')
        return Response(_fetch_claw_icb_levels(2, parent))


class ICBLevel3ViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for ICB Level 3 (Sector)
    """
    queryset = ICBLevel3.objects.select_related('icb_level2').all()
    serializer_class = ICBLevel3Serializer
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['icb_level2']

    def list(self, request, *args, **kwargs):
        parent = request.query_params.get('icb_level2')
        return Response(_fetch_claw_icb_levels(3, parent))


class ICBLevel4ViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for ICB Level 4 (Subsector)
    """
    queryset = ICBLevel4.objects.select_related('icb_level3').all()
    serializer_class = ICBLevel4Serializer
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['icb_level3']

    def list(self, request, *args, **kwargs):
        parent = request.query_params.get('icb_level3')
        return Response(_fetch_claw_icb_levels(4, parent))


class ICBLevel5ViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for ICB Level 5 (Subsector)
    """
    queryset = ICBLevel5.objects.select_related('icb_level4').all()
    serializer_class = ICBLevel5Serializer
    pagination_class = None
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['icb_level4']

    def list(self, request, *args, **kwargs):
        parent = request.query_params.get('icb_level4')
        return Response(_fetch_claw_icb_levels(5, parent))


# Backward compatibility aliases
SectorViewSet = ICBLevel1ViewSet
IndustryViewSet = ICBLevel5ViewSet


class CompanyViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoints for companies
    
    list: Get all companies with filtering and search
    retrieve: Get company details by ID or ticker
    daily_candles: Get daily candles for a company
    ownership_data: Get ownership data for a company
    
    Financial reports (income, balance sheet, cash flow) are available via
    /api/v1/financials/reports/?company__ticker=XXX&report_type=KQKD|CDKT|LCTT
    """
    queryset = Company.objects.select_related('icb_level1')
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = CompanyFilter
    search_fields = ['ticker', 'name']
    ordering_fields = ['ticker', 'name', 'last_updated']
    ordering = ['ticker']
    pagination_class = StandardResultsSetPagination
    lookup_field = 'ticker'
    
    def get_serializer_class(self):
        """Use different serializers for list vs detail"""
        if self.action == 'list':
            return CompanyListSerializer
        return CompanyDetailSerializer
    
    def get_queryset(self):
        """Optimize queries based on action"""
        qs = super().get_queryset()
        
        if self.action == 'retrieve':
            qs = qs.prefetch_related(
                'daily_candles'
            )
        
        return qs
    
    @action(detail=True, methods=['get'], url_path='daily-candles')
    def daily_candles(self, request, ticker=None):
        """Get daily candles for a company"""
        company = self.get_object()
        
        from market.models import DailyCandle
        from market.serializers import DailyCandleListSerializer
        
        candles = DailyCandle.objects.filter(company=company).order_by('-date')
        
        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        
        if from_date:
            candles = candles.filter(date__gte=from_date)
        if to_date:
            candles = candles.filter(date__lte=to_date)
        
        limit_raw = request.query_params.get('limit')
        if limit_raw is None:
            limit = 100
        else:
            try:
                limit = int(limit_raw)
            except (TypeError, ValueError):
                raise ValidationError({'limit': 'limit must be a positive integer'})
            if limit <= 0:
                raise ValidationError({'limit': 'limit must be a positive integer'})
        candles = candles[:limit]
        
        serializer = DailyCandleListSerializer(candles, many=True)
        return Response(serializer.data)
    
    @action(detail=True, methods=['get'], url_path='ownership-data')
    def ownership_data(self, request, ticker=None):
        """Get ownership data for a company (subsidiaries, shareholders, ownership structure)"""
        company = self.get_object()
        
        from .models import CompanySubsidiary, CompanyShareholder, CompanyOwnership
        from .serializers import SubsidiarySerializer, ShareholderSerializer, OwnershipSerializer
        
        subsidiaries = CompanySubsidiary.objects.filter(company=company).order_by('-ownership_ratio')
        shareholders = CompanyShareholder.objects.filter(company=company).order_by('-ownership_ratio')
        ownerships = CompanyOwnership.objects.filter(company=company).select_related('ownership_type').order_by('-ratio')
        
        subs_date = subsidiaries.aggregate(max_date=Max('report_date'))['max_date']
        shr_date = shareholders.aggregate(max_date=Max('report_date'))['max_date']
        own_date = ownerships.aggregate(max_date=Max('report_date'))['max_date']
        
        return Response({
            'subsidiaries': SubsidiarySerializer(subsidiaries, many=True).data,
            'subsidiaries_date': subs_date,
            'shareholders': ShareholderSerializer(shareholders, many=True).data,
            'shareholders_date': shr_date,
            'ownership': OwnershipSerializer(ownerships, many=True).data,
            'ownership_date': own_date,
        })

    @action(detail=True, methods=['get'], url_path='health-score')
    def health_score(self, request, ticker=None):
        """
        Get health scoring snapshot for company detail page.
        Includes:
        - current period scores (anchored to latest global period by period_type)
        - previous period scores (strictly previous calendar period)
        - rank within same ICB L2 industry / year / period
        """
        company = self.get_object()
        period_type = request.query_params.get("period_type", "quarterly").strip().lower()
        if period_type not in {"quarterly", "yearly"}:
            raise ValidationError({"period_type": "Must be one of: quarterly, yearly"})

        # Optional: manually select year/period
        req_year = request.query_params.get("year")
        req_period = request.query_params.get("period")

        industry_name = None
        if getattr(company, "icb_level2_id", None):
            industry_name = getattr(getattr(company, "icb_level2", None), "name", None)
        pillar_keys = ("profitability", "growth", "leverage", "efficiency", "valuation")

        def response_no_data(reference_current=None, reference_previous=None):
            return Response({
                "available": False,
                "period_type": period_type,
                "reference_period": {
                    "current": reference_current,
                    "previous": reference_previous,
                },
                "industry": {
                    "id": company.icb_level2_id,
                    "name": industry_names.get("name"),
                    "name_en": industry_names.get("name_en"),
                    "name_cn": industry_names.get("name_cn"),
                    "name_tw": industry_names.get("name_tw"),
                },
                "current": None,
                "previous": None,
                "delta_vs_previous": None,
                "industry_rank": None,
                "pillar_details": {},
                "pillar_weights": None,
            })

        select_snapshot_cols = """
            SELECT
                mfs.industry_id,
                mfs.year,
                mfs.period,
                mfs.health_score,
                mfs.confidence_level,
                mfs.pillar_count,
                mfs.avg_metric_coverage,
                mfs.profitability_score,
                mfs.growth_score,
                mfs.leverage_score,
                mfs.efficiency_score,
                mfs.valuation_score
            FROM mv_final_scores mfs
        """

        try:
            latest_row = HealthCurrentPeriod.objects.filter(period_type=period_type).values_list('year', 'period').first()
        except Exception:
            latest_row = None

        try:
            # If year/period are explicitly requested, use them directly
            if req_year and (period_type == "yearly" or req_period):
                try:
                    current_year = int(req_year)
                except (TypeError, ValueError):
                    raise ValidationError({"year": "Must be a valid integer"})
                if period_type == "yearly":
                    current_period = "N"
                else:
                    if not req_period:
                        raise ValidationError({"period": "Required when year is specified for quarterly"})
                    current_period = req_period.upper()
                latest_row = (current_year, current_period)
            elif not latest_row:
                with connection.cursor() as cursor:
                    if period_type == "quarterly":
                        cursor.execute(
                            """
                            SELECT year, period
                            FROM mv_final_scores
                            WHERE period IN ('Q1', 'Q2', 'Q3', 'Q4')
                            ORDER BY
                                year DESC,
                                CASE period
                                    WHEN 'Q4' THEN 4
                                    WHEN 'Q3' THEN 3
                                    WHEN 'Q2' THEN 2
                                    WHEN 'Q1' THEN 1
                                    ELSE 0
                                END DESC,
                                calculated_at DESC
                            LIMIT 1
                            """
                        )
                        latest_row = cursor.fetchone()
                    else:
                        cursor.execute(
                            """
                            SELECT year, period
                            FROM mv_final_scores
                            WHERE period IN ('N', 'Y', 'YEAR')
                            ORDER BY year DESC, calculated_at DESC
                            LIMIT 1
                            """
                        )
                        latest_row = cursor.fetchone()
        except ValidationError:
            raise
        except Exception:
            return response_no_data()

        if not latest_row:
            return response_no_data()

        current_year, current_period = latest_row

        if period_type == "quarterly":
            previous_year, previous_period = current_year - 1, current_period
        else:
            previous_year, previous_period = current_year - 1, None

        reference_current = {"year": current_year, "period": current_period}
        reference_previous = (
            {"year": previous_year, "period": previous_period}
            if previous_year is not None
            else None
        )

        try:
            with connection.cursor() as cursor:
                if period_type == "quarterly":
                    cursor.execute(
                        f"""
                        {select_snapshot_cols}
                        WHERE mfs.company_id = %s
                          AND mfs.year = %s
                          AND mfs.period = %s
                        ORDER BY mfs.calculated_at DESC
                        LIMIT 1
                        """,
                        [company.id, current_year, current_period],
                    )
                    current_row = cursor.fetchone()
                else:
                    cursor.execute(
                        f"""
                        {select_snapshot_cols}
                        WHERE mfs.company_id = %s
                          AND mfs.year = %s
                          AND mfs.period IN ('N', 'Y', 'YEAR')
                        ORDER BY mfs.calculated_at DESC
                        LIMIT 1
                        """,
                        [company.id, current_year],
                    )
                    current_row = cursor.fetchone()

                if period_type == "quarterly":
                    cursor.execute(
                        f"""
                        {select_snapshot_cols}
                        WHERE mfs.company_id = %s
                          AND mfs.year = %s
                          AND mfs.period = %s
                        ORDER BY mfs.calculated_at DESC
                        LIMIT 1
                        """,
                        [company.id, previous_year, previous_period],
                    )
                    previous_row = cursor.fetchone()
                else:
                    cursor.execute(
                        f"""
                        {select_snapshot_cols}
                        WHERE mfs.company_id = %s
                          AND mfs.year = %s
                          AND mfs.period IN ('N', 'Y', 'YEAR')
                        ORDER BY mfs.calculated_at DESC
                        LIMIT 1
                        """,
                        [company.id, previous_year],
                    )
                    previous_row = cursor.fetchone()
        except Exception:
            return response_no_data(reference_current=reference_current, reference_previous=reference_previous)

        if not current_row:
            return response_no_data(reference_current=reference_current, reference_previous=reference_previous)

        (
            industry_id,
            year,
            period,
            health_score,
            confidence_level,
            pillar_count,
            avg_metric_coverage,
            profitability_score,
            growth_score,
            leverage_score,
            efficiency_score,
            valuation_score,
        ) = current_row

        (
            prev_year,
            prev_period,
            prev_health_score,
            prev_confidence_level,
            prev_profitability_score,
            prev_growth_score,
            prev_leverage_score,
            prev_efficiency_score,
            prev_valuation_score,
        ) = (None, None, None, None, None, None, None, None, None)

        if previous_row:
            (
                _prev_industry_id,
                prev_year,
                prev_period,
                prev_health_score,
                prev_confidence_level,
                _prev_pillar_count,
                _prev_avg_metric_coverage,
                prev_profitability_score,
                prev_growth_score,
                prev_leverage_score,
                prev_efficiency_score,
                prev_valuation_score,
            ) = previous_row

        def to_float(val):
            return float(val) if val is not None else None

        def build_empty_pillar_details():
            return {
                key: {
                    "score": None,
                    "delta_vs_previous": None,
                    "metrics": [],
                }
                for key in pillar_keys
            }

        industry_names = {"name": industry_name, "name_en": None, "name_cn": None, "name_tw": None}
        if industry_id is not None:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT name, name_en, name_cn, name_tw FROM icb_level2 WHERE id = %s",
                        [industry_id],
                    )
                    industry_row = cursor.fetchone()
                    if industry_row:
                        industry_names = {
                            "name": industry_row[0],
                            "name_en": industry_row[1],
                            "name_cn": industry_row[2],
                            "name_tw": industry_row[3],
                        }
            except Exception:
                pass

        rank_in_industry = None
        total_in_industry = None
        if industry_id is not None and health_score is not None:
            try:
                with connection.cursor() as cursor:
                    if period_type == "quarterly":
                        cursor.execute(
                            """
                            WITH ranked AS (
                                SELECT
                                    company_id,
                                    RANK() OVER (ORDER BY health_score DESC NULLS LAST, ticker) AS rank_in_industry,
                                    COUNT(*) OVER () AS total_in_industry
                                FROM mv_final_scores
                                WHERE industry_id = %s
                                  AND year = %s
                                  AND period = %s
                                  AND health_score IS NOT NULL
                            )
                            SELECT rank_in_industry, total_in_industry
                            FROM ranked
                            WHERE company_id = %s
                            """,
                            [industry_id, year, period, company.id],
                        )
                    else:
                        cursor.execute(
                            """
                            WITH ranked AS (
                                SELECT
                                    company_id,
                                    RANK() OVER (ORDER BY health_score DESC NULLS LAST, ticker) AS rank_in_industry,
                                    COUNT(*) OVER () AS total_in_industry
                                FROM mv_final_scores
                                WHERE industry_id = %s
                                  AND year = %s
                                  AND period = %s
                                  AND health_score IS NOT NULL
                            )
                            SELECT rank_in_industry, total_in_industry
                            FROM ranked
                            WHERE company_id = %s
                            """,
                            [industry_id, year, period, company.id],
                        )
                    rank_row = cursor.fetchone()
                    if rank_row:
                        rank_in_industry, total_in_industry = rank_row
            except Exception:
                rank_in_industry = None
                total_in_industry = None

        current_payload = {
            "year": year,
            "period": period,
            "health_score": to_float(health_score),
            "confidence_level": confidence_level,
            "pillar_count": pillar_count,
            "avg_metric_coverage": to_float(avg_metric_coverage),
            "pillars": {
                "profitability": to_float(profitability_score),
                "growth": to_float(growth_score),
                "leverage": to_float(leverage_score),
                "efficiency": to_float(efficiency_score),
                "valuation": to_float(valuation_score),
            },
        }

        previous_payload = None
        if prev_year is not None:
            previous_payload = {
                "year": prev_year,
                "period": prev_period,
                "health_score": to_float(prev_health_score),
                "confidence_level": prev_confidence_level,
                "pillars": {
                    "profitability": to_float(prev_profitability_score),
                    "growth": to_float(prev_growth_score),
                    "leverage": to_float(prev_leverage_score),
                    "efficiency": to_float(prev_efficiency_score),
                    "valuation": to_float(prev_valuation_score),
                },
            }

        delta_vs_previous = None
        if health_score is not None and prev_health_score is not None:
            delta_vs_previous = round(float(health_score) - float(prev_health_score), 2)

        rank_payload = None
        if rank_in_industry is not None and total_in_industry is not None:
            rank_payload = {
                "rank": int(rank_in_industry),
                "total": int(total_in_industry),
            }

        default_pillar_weights = {
            "profitability": 20.0,
            "growth": 20.0,
            "leverage": 20.0,
            "efficiency": 20.0,
            "valuation": 20.0,
        }
        pillar_weights = default_pillar_weights.copy()
        if industry_id is not None:
            try:
                iw = IndustryWeight.objects.filter(icb_level2_id=industry_id).values(
                    "profitability_weight",
                    "growth_weight",
                    "leverage_weight",
                    "efficiency_weight",
                    "valuation_weight",
                ).first()
                if iw:
                    pillar_weights = {
                        "profitability": float(iw["profitability_weight"]),
                        "growth": float(iw["growth_weight"]),
                        "leverage": float(iw["leverage_weight"]),
                        "efficiency": float(iw["efficiency_weight"]),
                        "valuation": float(iw["valuation_weight"]),
                    }
            except Exception:
                pillar_weights = default_pillar_weights.copy()

        pillar_details = build_empty_pillar_details()
        for pillar in pillar_keys:
            current_pillar_score = current_payload["pillars"].get(pillar)
            previous_pillar_score = (
                previous_payload["pillars"].get(pillar)
                if previous_payload and previous_payload.get("pillars")
                else None
            )
            delta_pillar_score = None
            if current_pillar_score is not None and previous_pillar_score is not None:
                delta_pillar_score = round(current_pillar_score - previous_pillar_score, 2)

            pillar_details[pillar]["score"] = current_pillar_score
            pillar_details[pillar]["delta_vs_previous"] = delta_pillar_score

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        mapped.pillar,
                        cur.report_norm_id,
                        cur.metric_name,
                        cur.metric_value,
                        cur.percentile_adj,
                        bucket(cur.percentile_adj) AS metric_score,
                        mapped.weight AS raw_metric_weight,
                        CASE
                            WHEN SUM(mapped.weight) OVER (PARTITION BY mapped.pillar) = 0 THEN NULL
                            ELSE mapped.weight / SUM(mapped.weight) OVER (PARTITION BY mapped.pillar)
                        END AS metric_weight_in_pillar,
                        prev.metric_value AS prev_metric_value,
                        prev.percentile_adj AS prev_percentile_adj,
                        CASE
                            WHEN prev.percentile_adj IS NULL THEN NULL
                            ELSE bucket(prev.percentile_adj)
                        END AS prev_metric_score,
                        rnd.name_cn AS metric_name_cn,
                        rnd.name_tw AS metric_name_tw,
                        rnd.name_en AS metric_name_en
                    FROM mv_financial_percentiles_adj cur
                    JOIN (
                        SELECT profile_name, metric_name, pillar, weight
                        FROM (
                            SELECT
                                mpm.profile_name,
                                mpm.metric_name,
                                mpm.pillar,
                                mpm.weight,
                                ROW_NUMBER() OVER (
                                    PARTITION BY mpm.profile_name, mpm.metric_name, mpm.pillar
                                    ORDER BY mpm.weight DESC
                                ) AS rn
                            FROM metric_pillar_mapping mpm
                        ) m
                        WHERE m.rn = 1
                    ) mapped
                      ON mapped.metric_name = cur.metric_name
                    JOIN (
                        SELECT COALESCE(ipm.profile_name, 'cong_ty_co_phan') AS profile_name
                        FROM companies c
                        LEFT JOIN industry_profile_mapping ipm ON c.icb_level2_id = ipm.icb_level2_id
                        WHERE c.id = %s
                        LIMIT 1
                    ) cp
                      ON cp.profile_name = mapped.profile_name
                    LEFT JOIN mv_financial_percentiles_adj prev
                      ON prev.company_id = cur.company_id
                     AND prev.report_norm_id = cur.report_norm_id
                     AND prev.year = %s
                     AND prev.period = %s
                    LEFT JOIN LATERAL (
                        SELECT name_cn, name_tw, name_en
                        FROM report_norm_definition
                        WHERE report_norm_id = cur.report_norm_id::text
                        LIMIT 1
                    ) rnd ON true
                    WHERE cur.company_id = %s
                      AND cur.year = %s
                      AND cur.period = %s
                    ORDER BY mapped.pillar, mapped.weight DESC, cur.metric_name
                    """,
                    [company.id, prev_year, prev_period, company.id, year, period],
                )
                metric_rows = cursor.fetchall()
        except Exception:
            metric_rows = []

        for (
            pillar,
            report_norm_id,
            metric_name,
            metric_value,
            percentile_adj,
            metric_score,
            raw_metric_weight,
            metric_weight_in_pillar,
            prev_metric_value,
            prev_percentile_adj,
            prev_metric_score,
            metric_name_cn,
            metric_name_tw,
            metric_name_en,
        ) in metric_rows:
            if pillar not in pillar_details:
                continue

            current_value = to_float(metric_value)
            previous_value = to_float(prev_metric_value)
            current_metric_score = to_float(metric_score)
            previous_metric_score = to_float(prev_metric_score)

            delta_value = None
            if current_value is not None and previous_value is not None:
                delta_value = round(current_value - previous_value, 4)

            delta_metric_score = None
            if current_metric_score is not None and previous_metric_score is not None:
                delta_metric_score = round(current_metric_score - previous_metric_score, 2)

            pillar_details[pillar]["metrics"].append({
                "report_norm_id": str(report_norm_id) if report_norm_id is not None else None,
                "metric_name": metric_name,
                "metric_name_en": metric_name_en,
                "metric_name_cn": metric_name_cn,
                "metric_name_tw": metric_name_tw,
                "weight": to_float(metric_weight_in_pillar),
                "raw_weight": to_float(raw_metric_weight),
                "current_value": current_value,
                "current_score": current_metric_score,
                "current_percentile_adj": to_float(percentile_adj),
                "previous_value": previous_value,
                "previous_score": previous_metric_score,
                "previous_percentile_adj": to_float(prev_percentile_adj),
                "delta_value": delta_value,
                "delta_score": delta_metric_score,
            })

        return Response({
            "available": True,
            "period_type": period_type,
            "reference_period": {
                "current": reference_current,
                "previous": reference_previous,
            },
            "industry": {
                "id": industry_id,
                "name": industry_names["name"],
                "name_en": industry_names["name_en"],
                "name_cn": industry_names["name_cn"],
                "name_tw": industry_names["name_tw"],
            },
            "current": current_payload,
            "previous": previous_payload,
            "delta_vs_previous": delta_vs_previous,
            "industry_rank": rank_payload,
            "pillar_details": pillar_details,
            "pillar_weights": pillar_weights,
        })

    @action(detail=True, methods=['get'], url_path='health-score-periods')
    def health_score_periods(self, request, ticker=None):
        """Return available (year, period) pairs for the health score selector."""
        company = self.get_object()
        period_type = request.query_params.get("period_type", "quarterly").strip().lower()
        if period_type not in {"quarterly", "yearly"}:
            raise ValidationError({"period_type": "Must be one of: quarterly, yearly"})

        try:
            with connection.cursor() as cursor:
                if period_type == "quarterly":
                    cursor.execute(
                        """
                        SELECT year, period
                        FROM mv_final_scores
                        WHERE company_id = %s
                          AND period IN ('Q1', 'Q2', 'Q3', 'Q4')
                          AND health_score IS NOT NULL
                        ORDER BY year DESC,
                            CASE period
                                WHEN 'Q4' THEN 4
                                WHEN 'Q3' THEN 3
                                WHEN 'Q2' THEN 2
                                WHEN 'Q1' THEN 1
                                ELSE 0
                            END DESC
                        """,
                        [company.id],
                    )
                else:
                    cursor.execute(
                        """
                        SELECT year, period
                        FROM mv_final_scores
                        WHERE company_id = %s
                          AND period IN ('N', 'Y', 'YEAR')
                          AND health_score IS NOT NULL
                        ORDER BY year DESC
                        """,
                        [company.id],
                    )
                rows = cursor.fetchall()
        except Exception:
            rows = []

        return Response([
            {"year": r[0], "period": r[1]}
            for r in rows
        ])


class StockOverviewViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for stock overview table
    
    Filters:
    - icb_level1__code: Filter by ICB Level 1 code
    - exchange: Filter by exchange (HOSE/HNX/UPCOM)
    - pe_ratio_min, pe_ratio_max: PE ratio range
    - pb_ratio_min, pb_ratio_max: PB ratio range
    - market_cap_min, market_cap_max: Market cap range
    - roe_min, roe_max: ROE range
    - roa_min, roa_max: ROA range
    
    Ordering: ticker, name, exchange (default: ticker)
    """
    from .filters_overview import StockOverviewFilter
    
    queryset = Company.objects.select_related(
        'icb_level1', 'icb_level5', 'stock_info'
    ).only(
        # Company fields
        'id', 'ticker', 'exchange', 'name', 'name_en', 'name_cn', 'name_tw',
        # ICB Level 1 fields
        'icb_level1__id', 'icb_level1__name', 'icb_level1__name_en', 'icb_level1__name_cn', 'icb_level1__name_tw',
        # ICB Level 5 fields
        'icb_level5__id', 'icb_level5__name', 'icb_level5__name_en', 'icb_level5__name_cn', 'icb_level5__name_tw',
        # Stock_info fields
        'stock_info__id',
        'stock_info__pe_ratio', 'stock_info__pb_ratio', 'stock_info__roe', 'stock_info__roa',
        'stock_info__market_cap', 'stock_info__change_1d', 'stock_info__change_1w',
        'stock_info__change_1m', 'stock_info__change_6m',
        'stock_info__change_1y', 'stock_info__change_3y',
        'stock_info__volume', 'stock_info__avg_volume_30d'
    ).filter(is_active=True)
    
    serializer_class = None
    
    from core.filters import NullsLastOrderingFilter
    filter_backends = [DjangoFilterBackend, NullsLastOrderingFilter]
    filterset_class = StockOverviewFilter
    
    
    ordering_fields = [
        'ticker', 'name', 'exchange',
        'stock_info__pe_ratio', 'stock_info__pb_ratio', 
        'stock_info__roe', 'stock_info__roa',
        'stock_info__market_cap', 'stock_info__volume',
        'stock_info__change_1d', 'stock_info__change_1w',
        'stock_info__change_1m', 'stock_info__change_6m',
        'stock_info__change_1y', 'stock_info__change_3y',
        'stock_info__avg_volume_30d',
    ]
    ordering = ['ticker']
    pagination_class = None

    def get_serializer_class(self):
        from .serializers import StockOverviewSerializer
        return StockOverviewSerializer

    def list(self, request, *args, **kwargs):
        """
        Override list() to bypass DRF serializer for 10x faster response.
        DRF ModelSerializer with SerializerMethodField takes ~3.7s for 1554 objects.
        Manual dict construction from values() takes <0.5s.
        """
        qs = self.filter_queryset(self.get_queryset())

        rows = qs.values(
            'ticker', 'exchange',
            'name', 'name_en', 'name_cn', 'name_tw',
            'icb_level1__id', 'icb_level1__name', 'icb_level1__name_en', 'icb_level1__name_cn', 'icb_level1__name_tw',
            'icb_level5__id', 'icb_level5__name', 'icb_level5__name_en', 'icb_level5__name_cn', 'icb_level5__name_tw',
            'stock_info__change_1d', 'stock_info__change_1w', 'stock_info__change_1m',
            'stock_info__change_6m', 'stock_info__change_1y', 'stock_info__change_3y',
            'stock_info__volume', 'stock_info__avg_volume_30d',
            'stock_info__market_cap', 'stock_info__pe_ratio', 'stock_info__pb_ratio',
            'stock_info__roe', 'stock_info__roa', 'stock_info__last_updated',
        )

        data = [
            {
                'ticker': r['ticker'],
                'exchange': r['exchange'],
                'names': {
                    'vn': r['name'], 'en': r['name_en'],
                    'cn': r['name_cn'], 'tw': r['name_tw'],
                },
                'icb_level1_id': r['icb_level1__id'],
                'icb_level1_name': r['icb_level1__name'],
                'icb_level1_names': {
                    'vn': r['icb_level1__name'], 'en': r['icb_level1__name_en'],
                    'cn': r['icb_level1__name_cn'], 'tw': r['icb_level1__name_tw'],
                } if r['icb_level1__id'] else None,
                'icb_level5_id': r['icb_level5__id'],
                'icb_level5_name': r['icb_level5__name'],
                'icb_level5_names': {
                    'vn': r['icb_level5__name'], 'en': r['icb_level5__name_en'],
                    'cn': r['icb_level5__name_cn'], 'tw': r['icb_level5__name_tw'],
                } if r['icb_level5__id'] else None,
                'change_1d': r['stock_info__change_1d'],
                'change_1w': r['stock_info__change_1w'],
                'change_1m': r['stock_info__change_1m'],
                'change_6m': r['stock_info__change_6m'],
                'change_1y': r['stock_info__change_1y'],
                'change_3y': r['stock_info__change_3y'],
                'volume': r['stock_info__volume'],
                'avg_volume_30d': r['stock_info__avg_volume_30d'],
                'market_cap': r['stock_info__market_cap'],
                'pe_ratio': r['stock_info__pe_ratio'],
                'pb_ratio': r['stock_info__pb_ratio'],
                'roe': r['stock_info__roe'],
                'roa': r['stock_info__roa'],
                'last_updated': r['stock_info__last_updated'],
            }
            for r in rows
        ]

        return Response(data)
