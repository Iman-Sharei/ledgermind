from django.urls import path

from apps.agent_ui.api import views as v

urlpatterns = [
    path("strip/", v.AgentStripView.as_view(), name="agent-strip"),
    path("ask/", v.AgentAskView.as_view(), name="agent-ask"),
    path("advise/", v.AgentAdviseView.as_view(), name="agent-advise"),
    path("capture/", v.AgentCaptureView.as_view(), name="agent-capture"),
    path("categorize/", v.AgentCategorizeView.as_view(), name="agent-categorize"),
    path("budget-plan/", v.AgentBudgetPlanView.as_view(), name="agent-budget-plan"),
    path("budget-rules/", v.AgentBudgetRulesView.as_view(), name="agent-budget-rules"),
    path("insights/", v.AgentInsightsView.as_view(), name="agent-insights"),
    path("profile/", v.AgentProfileView.as_view(), name="agent-profile"),
    path("profile/rebuild/", v.AgentProfileRebuildView.as_view(), name="agent-profile-rebuild"),
    path("memory/reindex/", v.AgentMemoryReindexView.as_view(), name="agent-memory-reindex"),
    path("suggestions/", v.AgentSuggestionListView.as_view(), name="agent-suggestions"),
    path("suggestions/<int:suggestion_id>/", v.AgentSuggestionDetailView.as_view(), name="agent-suggestion-detail"),
    path(
        "suggestions/<int:suggestion_id>/confirm/",
        v.AgentSuggestionConfirmView.as_view(),
        name="agent-suggestion-confirm",
    ),
    path("suggestions/<int:suggestion_id>/undo/", v.AgentSuggestionUndoView.as_view(), name="agent-suggestion-undo"),
    path(
        "suggestions/<int:suggestion_id>/feedback/",
        v.AgentSuggestionFeedbackView.as_view(),
        name="agent-suggestion-feedback",
    ),
]
