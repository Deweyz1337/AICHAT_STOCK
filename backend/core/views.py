from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.db import DatabaseError, connection
from core.runtime_identity import runtime_identity


class HealthCheckView(APIView):
    """
    API endpoint for health check
    Returns database connectivity status
    """
    permission_classes = []  # Public endpoint
    
    def get(self, request):
        try:
            # Test database connection
            connection.ensure_connection()
            
            return Response({
                "status": "healthy",
                "database": "connected",
                "version": "1.0.0",
                "runtime": runtime_identity(),
            }, status=status.HTTP_200_OK)
            
        except Exception:
            return Response({
                "status": "unhealthy",
                "database": "disconnected",
                "error": "SERVICE_UNAVAILABLE",
                "runtime": runtime_identity(),
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class ExchangeRateListView(APIView):
    """
    API endpoint to get all exchange rates.
    Returns rates for converting VND to other currencies.
    """
    permission_classes = []  # Public endpoint

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT currency, rate, updated_at
                    FROM tradingweb_ref.exchange_rates
                    WHERE base_currency = 'VND'
                      AND is_active = true
                    ORDER BY currency
                """)
                rows = cursor.fetchall()
        except DatabaseError as exc:
            if 'tradingweb_ref.exchange_rates' in str(exc) or 'exchange_rates' in str(exc):
                return Response([], status=status.HTTP_200_OK)
            raise

        return Response([
            {
                'currency': currency,
                'rate': str(rate),
                'updated_at': updated_at.isoformat() if updated_at else None,
            }
            for currency, rate, updated_at in rows
        ], status=status.HTTP_200_OK)
