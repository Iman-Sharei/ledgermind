"""`python manage.py db_backup [--list] [--prune N]` — encrypted pg_dump to the backups storage (ADR 0006)."""

from django.core.management.base import BaseCommand, CommandError

from apps.utils.exceptions import AppError
from apps.utils.services import db_backup


class Command(BaseCommand):
    help = "Back up the whole database (pg_dump → Fernet → backups storage) and apply DB_BACKUP_KEEP."

    def add_arguments(self, parser):
        parser.add_argument("--list", action="store_true", help="list stored database backups")
        parser.add_argument("--prune", type=int, default=None, help="keep only the newest N backups and exit")

    def handle(self, *args, **opts):
        if opts["list"]:
            for name in db_backup.list_db_backups():
                self.stdout.write(name)
            return
        if opts["prune"] is not None:
            self.stdout.write(f"pruned {db_backup.prune_db_backups(opts['prune'])}")
            return
        try:
            result = db_backup.create_db_backup()
        except AppError as exc:
            raise CommandError(str(exc)) from exc
        except Exception as exc:
            raise CommandError(f"backup failed: {type(exc).__name__}") from exc
        self.stdout.write(self.style.SUCCESS(f"{result['name']} ({result['size']} bytes, encrypted={result['encrypted']}, pruned {result['pruned']})"))
