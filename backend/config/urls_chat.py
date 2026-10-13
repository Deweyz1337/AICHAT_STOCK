from django.urls import include, path

from ai_chat.views import health_view, readiness_view
from ai_chat.research_chat_integration import research_chat_urlpatterns


urlpatterns = [
    path("health/", health_view, name="ai-chat-health"),
    # The standalone Chat frontend bootstraps the shared API-session cookie
    # through the same path used by the main backend. Keep it on this minimal
    # process so local R2 E2E does not require the unrelated application DB.
    path("api/v1/core/health/", health_view, name="ai-chat-api-session-health"),
    path("ready/", readiness_view, name="ai-chat-readiness"),
    path("api/v2/ai/chat/", include("ai_chat.urls")),
    *research_chat_urlpatterns(),
]
