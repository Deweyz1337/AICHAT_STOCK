from django.urls import path

from ai_chat.views import cancel_turn_view, capabilities_view, conversation_turns_view, conversations_view, create_turn_view, events_view, get_turn_view, skills_view
from ai_chat.research_chat_integration import workspace_context


urlpatterns = [
    path("research-workspace", workspace_context, name="ai-chat-research-workspace"),
    path("capabilities", capabilities_view, name="ai-chat-v2-capabilities"),
    path("skills", skills_view, name="ai-chat-v2-skills"),
    path("conversations", conversations_view, name="ai-chat-v2-conversations"),
    path("conversations/<uuid:conversation_id>/turns", conversation_turns_view, name="ai-chat-v2-conversation-turns"),
    path("turns", create_turn_view, name="ai-chat-v2-turn-create"),
    path("turns/<uuid:turn_id>", get_turn_view, name="ai-chat-v2-turn-detail"),
    path("turns/<uuid:turn_id>/cancel", cancel_turn_view, name="ai-chat-v2-turn-cancel"),
    path("turns/<uuid:turn_id>/events", events_view, name="ai-chat-v2-turn-events"),
]
