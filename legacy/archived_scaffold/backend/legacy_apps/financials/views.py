from rest_framework import viewsets, filters
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from .models import FinancialReport, FinancialReportValue
from .serializers import FinancialReportSerializer, FinancialReportListSerializer


class FinancialReportViewSet(viewsets.ReadOnlyModelViewSet):
    """
    API endpoint for financial reports.
    
    Filters:
    - ticker: Company ticker symbol (required)
    - type: Report type (BCTT, KQKD, CDKT, LCTT, CSTC, CTKH)
    - year: Filter by year
    - period: Filter by period (Q1, Q2, Q3, Q4)
    - limit: Number of recent reports to return
    
    Special: type=BCTT returns combined KQKD + CDKT + CSTC data.
    """
    queryset = FinancialReport.objects.select_related('company').prefetch_related('values', 'values__norm')
    serializer_class = FinancialReportSerializer
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    ordering_fields = ['year', 'period']
    ordering = ['-year', '-period']
    
    def get_queryset(self):
        queryset = super().get_queryset()
        
        # Filter by ticker (required)
        ticker = self.request.query_params.get('ticker')
        if ticker:
            queryset = queryset.filter(company__ticker__iexact=ticker)
        
        # Filter by report type
        report_type = self.request.query_params.get('type')
        if report_type:
            # BCTT is a virtual type that combines KQKD, CDKT, CSTC
            if report_type.upper() == 'BCTT':
                queryset = queryset.filter(report_type__in=['KQKD', 'CDKT', 'CSTC'])
            else:
                queryset = queryset.filter(report_type=report_type.upper())
        
        # Filter by year
        year = self.request.query_params.get('year')
        if year:
            queryset = queryset.filter(year=year)
        
        # Filter by period
        period = self.request.query_params.get('period')
        if period:
            queryset = queryset.filter(period=period.upper())
        
        # Filter by term_type (1=yearly, 2=quarterly)
        term_type = self.request.query_params.get('term_type')
        if term_type:
            try:
                term_type_int = int(term_type)
            except (TypeError, ValueError):
                raise ValidationError({'term_type': 'term_type must be 1 or 2'})
            if term_type_int not in (1, 2):
                raise ValidationError({'term_type': 'term_type must be 1 or 2'})
            queryset = queryset.filter(term_type=term_type_int)
        
        return queryset
    
    def get_serializer_class(self):
        # Use lightweight serializer for list view
        if self.action == 'list' and not self.request.query_params.get('type'):
            return FinancialReportListSerializer
        return FinancialReportSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx['display_unit'] = self.request.query_params.get('display_unit', 'auto')
        return ctx
    
    def list(self, request, *args, **kwargs):
        """
        Override list to handle BCTT aggregation and limit.
        For BCTT, group results by year/period and combine report types.
        """
        queryset = self.filter_queryset(self.get_queryset())
        
        # Apply limit AFTER ordering (which happens in filter_queryset)
        limit = request.query_params.get('limit')
        if limit:
            try:
                queryset = queryset[:int(limit)]
            except ValueError:
                pass
        
        report_type = request.query_params.get('type', '').upper()
        
        if report_type == 'BCTT':
            # Group by year/period
            grouped = {}
            for report in queryset:
                key = f"{report.year}_{report.period}"
                if key not in grouped:
                    grouped[key] = {
                        'year': report.year,
                        'period': report.period,
                        'ticker': report.company.ticker,
                        'reports': {}
                    }
                grouped[key]['reports'][report.report_type] = FinancialReportSerializer(report).data
            
            # Convert to list sorted by year/period descending
            result = sorted(grouped.values(), key=lambda x: (x['year'], x['period']), reverse=True)
            return Response(result)
        
        # Standard list response with pagination
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
