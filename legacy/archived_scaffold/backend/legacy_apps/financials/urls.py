from django.urls import path, include
from rest_framework.routers import DefaultRouter
from clawdata.views import ClawFinancialReportsView
from .views import FinancialReportViewSet

router = DefaultRouter()
router.register(r'reports', FinancialReportViewSet, basename='financial-reports')

urlpatterns = [
    path('financials/reports/', ClawFinancialReportsView.as_view(), name='claw-financial-reports'),
    path('financials/', include(router.urls)),
]
