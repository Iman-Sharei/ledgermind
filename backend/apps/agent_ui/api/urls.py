from django.urls import path

from apps.agent_ui.api.views import AgentStripView

urlpatterns = [
    path("strip/", AgentStripView.as_view(), name="agent-strip"),
]
