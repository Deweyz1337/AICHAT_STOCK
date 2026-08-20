from django.urls import path

from aiagents.views import (
    AiCapabilitiesView,
    AnalysisCompareView,
    AnalysisDetailView,
    AnalysisEventsView,
    AnalysisListCreateView,
    AnalysisResultView,
    DisclaimerAcceptView,
    DisclaimerView,
)


urlpatterns = [
    path("capabilities/", AiCapabilitiesView.as_view(), name="ai-capabilities"),
    path("analyses/", AnalysisListCreateView.as_view(), name="ai-analysis-list-create"),
    path("analyses/compare/", AnalysisCompareView.as_view(), name="ai-analysis-compare"),
    path("analyses/<uuid:run_id>/", AnalysisDetailView.as_view(), name="ai-analysis-detail"),
    path("analyses/<uuid:run_id>/events/", AnalysisEventsView.as_view(), name="ai-analysis-events"),
    path("analyses/<uuid:run_id>/result/", AnalysisResultView.as_view(), name="ai-analysis-result"),
    path("disclaimer/", DisclaimerView.as_view(), name="ai-disclaimer"),
    path("disclaimer/accept/", DisclaimerAcceptView.as_view(), name="ai-disclaimer-accept"),
]
