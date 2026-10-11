"""Independent research URL configuration; no changes to R3/chat routes."""
from django.urls import path
from django.contrib import admin
from ai_chat.research_store import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("research", views.research_page),
    path("api/v2/ai/research-capabilities", views.capabilities),
    path("api/v2/ai/research-jobs", views.jobs),
    path("api/v2/ai/research-preparations", views.preparations),
    path("api/v2/ai/research-preparations/<uuid:preparation_id>", views.get_preparation),
    path("api/v2/ai/research-jobs/<uuid:job_id>", views.get_job),
    path("api/v2/ai/research-jobs/<uuid:job_id>/cancel", views.cancel_job),
    path("api/v2/ai/research-jobs/<uuid:job_id>/artifact", views.get_artifact),
]
