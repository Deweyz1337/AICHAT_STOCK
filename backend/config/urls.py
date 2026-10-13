"""
URL configuration for TRADINGWEB project.

API v1 endpoints:
- /api/v1/companies/ - Company management
- /api/v1/sectors/ - Sectors (ICB Level 1)
- /api/v1/icb-level1..4/ - ICB hierarchy levels 1 to 4
- /api/v1/candles/ - Daily market data
- /api/v1/financials/reports/ - Financial reports (KQKD, CDKT, LCTT, CSTC, CTKH)
- /api/v1/stocks/overview/ - Stock overview table
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from ai_chat.research_chat_integration import research_chat_urlpatterns
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    # Admin
    path(settings.ADMIN_PATH, admin.site.urls),
    
    # Health check
    path('', include('core.urls')),
    
    # API v1
    path('api/v1/', include([
        path('', include('clawdata.urls')),    # active CLAW canonical data API
        path('core/', include('core.urls')),    # health check, exchange rates
        path('auth/', include('accounts.urls')),  # authentication
        path('user/', include('userdata.urls')),   # user features (watchlist, history, saved filters)
        path('policies/', include('policies.urls')),  # policy timeline data
        path('ai/', include('aiagents.urls')),  # TradingAgents-backed customer AI analysis
        # path('', include('news.urls')),       # Disabled - can be re-enabled later
    ])),

    # R1 clean Chat runtime. Feature-gated until the v2 cutover gate is signed.
    path('api/v2/ai/chat/', include('ai_chat.urls')),
    # Source preparation is separate from model jobs and stays opt-in.
    *research_chat_urlpatterns(),
    
    # API Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

