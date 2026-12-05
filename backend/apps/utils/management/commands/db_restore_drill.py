"""
`python manage.py db_restore_drill [--name FILE] [--scratch-db NAME] [--keep]`

Proves a backup restores: decrypt + checksum, pg_restore into a scratch database, compare row counts with the
backup's manifest, drop the scratch database. Exit 1 when the drill fails. Run it on a schedule (monthly) and
after changing BACKUP_ENCRYPTION_KEY or the storage. It never touches the live database.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.utils.exceptions import AppError
from apps.utils.services import db_backup


class Command(BaseCommand):
    help = "Restore the newest (or a named) database backup into a scratch database and verify it."

    def add_arguments(self, parser):
        parser.add_argument("--name", default=None)
        parser.add_argument("--scratch-db", default="ledgermind_restore_drill")
        parser.add_argument("--keep", action="store_true", help="keep the scratch database for inspection")

    def handle(self, *args, **opts):
        try:
            result = db_backup.restore_drill(name=opts["name"], scratch_db=opts["scratch_db"], keep=opts["keep"])
        except AppError as exc:
            raise CommandError(str(exc)) from exc
        for table, count in result["row_counts"].items():
            self.stdout.write(f"  {table:<24} {count}")
        if not result["ok"]:
            raise CommandError(f"restore drill FAILED for {result['name']}: {result['mismatches']}")
        self.stdout.write(self.style.SUCCESS(f"restore drill passed: {result['name']}"))
