from django.urls import path, include
from rest_framework.routers import DefaultRouter
from clawdata.views import (
    ClawCompanyDetailView,
    ClawDailyCandlesView,
    ClawHealthScorePeriodsView,
    ClawHealthScoreView,
    ClawIntradayStatisticsView,
    ClawMacroHeatmapView,
    ClawStockOverviewView,
)
from .views import (
    CompanyViewSet,
    ICBLevel1ViewSet,
    ICBLevel2ViewSet,
    ICBLevel3ViewSet,
    ICBLevel4ViewSet,
    ICBLevel5ViewSet,
    StockOverviewViewSet
)

router = DefaultRouter()
router.register(r'companies', CompanyViewSet, basename='company')
router.register(r'icb-level1', ICBLevel1ViewSet, basename='icb-level1')
router.register(r'icb-level2', ICBLevel2ViewSet, basename='icb-level2')
router.register(r'icb-level3', ICBLevel3ViewSet, basename='icb-level3')
router.register(r'icb-level4', ICBLevel4ViewSet, basename='icb-level4')
router.register(r'icb-level5', ICBLevel5ViewSet, basename='icb-level5')
# Backward compatibility
router.register(r'sectors', ICBLevel1ViewSet, basename='sector')
router.register(r'industries', ICBLevel5ViewSet, basename='industry')
router.register(r'stocks/overview', StockOverviewViewSet, basename='stock-overview')

urlpatterns = [
    path('stocks/overview/', ClawStockOverviewView.as_view(), name='claw-stock-overview'),
    path('statistics/intraday/', ClawIntradayStatisticsView.as_view(), name='claw-intraday-statistics'),
    path('macro/heatmap/', ClawMacroHeatmapView.as_view(), name='claw-macro-heatmap'),
    path('companies/<str:ticker>/', ClawCompanyDetailView.as_view(), name='claw-company-detail'),
    path('companies/<str:ticker>/daily-candles/', ClawDailyCandlesView.as_view(), name='claw-daily-candles'),
    path('companies/<str:ticker>/health-score/', ClawHealthScoreView.as_view(), name='claw-health-score'),
    path('companies/<str:ticker>/health-score-periods/', ClawHealthScorePeriodsView.as_view(), name='claw-health-score-periods'),
    path('', include(router.urls)),
]

