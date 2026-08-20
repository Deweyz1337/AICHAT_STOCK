from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DailyCandleViewSet

router = DefaultRouter()
router.register(r'candles', DailyCandleViewSet, basename='candle')

urlpatterns = [
    path('', include(router.urls)),
]
