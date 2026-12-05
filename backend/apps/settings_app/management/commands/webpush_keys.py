"""`python manage.py webpush_keys` — a new VAPID key pair for Web Push (ADR 0007).

Put the private key in envs/backend.env as WEBPUSH_VAPID_PRIVATE_KEY (a secret: never commit it) and set
WEBPUSH_VAPID_SUBJECT. Changing the key later makes every browser subscribe again.
"""

from django.core.management.base import BaseCommand

from apps.settings_app.services.webpush import generate_vapid_keys


class Command(BaseCommand):
    help = "Generate a VAPID key pair for Web Push."

    def handle(self, *args, **opts):
        private, public = generate_vapid_keys()
        self.stdout.write(f"WEBPUSH_VAPID_PRIVATE_KEY={private}")
        self.stdout.write(f"# public key (served by GET /api/settings/push/, shown for reference): {public}")
