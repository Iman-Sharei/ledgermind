from apps.agent_ui.api.views.advice import (
    AgentAdviseView,
    AgentAskView,
    AgentBudgetPlanView,
    AgentBudgetRulesView,
    AgentCaptureView,
    AgentCategorizeView,
    AgentInsightsView,
    AgentStripView,
)
from apps.agent_ui.api.views.profile import AgentMemoryReindexView, AgentProfileRebuildView, AgentProfileView
from apps.agent_ui.api.views.suggestions import (
    AgentSuggestionConfirmView,
    AgentSuggestionDetailView,
    AgentSuggestionFeedbackView,
    AgentSuggestionListView,
    AgentSuggestionUndoView,
)

__all__ = [
    "AgentAdviseView",
    "AgentAskView",
    "AgentBudgetPlanView",
    "AgentBudgetRulesView",
    "AgentCaptureView",
    "AgentCategorizeView",
    "AgentInsightsView",
    "AgentMemoryReindexView",
    "AgentProfileRebuildView",
    "AgentProfileView",
    "AgentStripView",
    "AgentSuggestionConfirmView",
    "AgentSuggestionDetailView",
    "AgentSuggestionFeedbackView",
    "AgentSuggestionListView",
    "AgentSuggestionUndoView",
]
