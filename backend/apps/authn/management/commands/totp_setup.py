"""`manage.py totp_setup <email>` — enrol a staff account's authenticator (needed for the admin site)."""

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.authn.services import mfa


class Command(BaseCommand):
    help = "Create an authenticator secret for a user (prints the otpauth URI) and, with --code, confirm it."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--code", help="A current code from the app, to confirm the setup and print recovery codes.")

    def handle(self, *args, email: str, code: str | None = None, **options):
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            raise CommandError(f"No user {email}")
        if code:
            for recovery in mfa.confirm_setup(user=user, code=code):
                self.stdout.write(recovery)
            self.stdout.write(self.style.SUCCESS("Confirmed. Keep the recovery codes above somewhere safe."))
            return
        data = mfa.begin_setup(user=user)
        self.stdout.write(data["otpauth_uri"])
        self.stdout.write(f"Secret: {data['secret']}\nAdd it to an authenticator app, then run again with --code <6 digits>.")
