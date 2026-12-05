from django.apps import AppConfig


class UtilsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.utils"
    label = "utils"

    def ready(self):
        from apps.utils import tasks_runtime

        tasks_runtime.connect()  # request id into tasks, task metrics / failure alerts (web and worker)
