from django.urls import include, path

from ai_chat.views import health_view, readiness_view


urlpatterns = [
    path("health/", health_view, name="ai-chat-health"),
    path("ready/", readiness_view, name="ai-chat-readiness"),
    path("api/v2/ai/chat/", include("ai_chat.urls")),
]
