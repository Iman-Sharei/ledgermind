from django.apps import AppConfig


class AgentUiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.agent_ui"
    label = "agent_ui"

    def ready(self):
        from apps.agent_ui import signals  # noqa: F401
