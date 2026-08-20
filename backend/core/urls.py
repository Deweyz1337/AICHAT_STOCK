from django.urls import path
from .views import HealthCheckView, ExchangeRateListView

urlpatterns = [
    path('health/', HealthCheckView.as_view(), name='health'),
    path('exchange-rates/', ExchangeRateListView.as_view(), name='exchange-rates'),
]
