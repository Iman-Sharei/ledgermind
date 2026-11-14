import os

env = os.getenv("DJANGO_ENV", "local")

if env == "prod":
    from .prod import *  # noqa: F403
elif env == "test":
    from .test import *  # noqa: F403
elif env == "stage":
    from .stage import *  # noqa: F403
else:
    from .local import *  # noqa: F403
