"""Source-only API routes used by the opt-in Chat workspace bridge."""

from functools import wraps

from django.http import JsonResponse
from django.urls import path

from ..research_chat_integration import research_chat_workspace_enabled
from . import views


def _bridge_guard(view):
    """Recheck the opt-in on every request, including after URLConf loading."""

    @wraps(view)
    def guarded(request, *args, **kwargs):
        if not research_chat_workspace_enabled():
            response = JsonResponse({"error_code": "research_gated"}, status=403)
            response["Cache-Control"] = "private, no-store"
            response["Vary"] = "Cookie, Authorization"
            return response
        request._research_chat_bridge = True
        return view(request, *args, **kwargs)

    return guarded


urlpatterns = [
    path("research-capabilities", _bridge_guard(views.capabilities), name="research-chat-source-capabilities"),
    path("research-preparations", _bridge_guard(views.preparations), name="research-chat-source-preparations"),
    path(
        "research-preparations/<uuid:preparation_id>",
        _bridge_guard(views.get_preparation),
        name="research-chat-source-preparation-detail",
    ),
]
