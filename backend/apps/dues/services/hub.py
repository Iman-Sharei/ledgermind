"""سررسید hub: counts per tile + what is due soon (feeds the home strip and the agent)."""

from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from apps.dues.models import Cheque, DebtParty, InstallmentPlan, Note, Party, Reminder
from apps.dues.services.cheques import OPEN_STATUSES
from apps.dues.services.installments import next_due_date
from apps.ledger.models import AccountBook, Transaction


def hub_summary(*, user, horizon_days: int = 7) -> dict:
    today = timezone.localdate()
    horizon = today + timedelta(days=horizon_days)
    open_cheques = Cheque.objects.filter(user=user, status__in=OPEN_STATUSES)
    open_plans = InstallmentPlan.objects.filter(user=user, paid_count__lt=F("count"))
    installments_due = 0
    installments_overdue = 0
    for plan in open_plans:
        due = next_due_date(plan)
        if due is None:
            continue
        if due < today:
            installments_overdue += 1
        elif due <= horizon:
            installments_due += 1
    return {
        "debts": DebtParty.objects.filter(user=user).count(),
        "notes": Note.objects.filter(user=user).count(),
        "transactions": Transaction.objects.filter(user=user).count(),
        "installments": InstallmentPlan.objects.filter(user=user).count(),
        "cheques": Cheque.objects.filter(user=user).count(),
        "accounts": AccountBook.objects.filter(user=user, is_archived=False).count(),
        "parties": Party.objects.filter(user=user).count(),
        "upcoming": {
            "horizon_days": horizon_days,
            "cheques_overdue": open_cheques.filter(due_date__lt=today).count(),
            "cheques_due": open_cheques.filter(due_date__gte=today, due_date__lte=horizon).count(),
            "installments_overdue": installments_overdue,
            "installments_due": installments_due,
            "reminders_open": Reminder.objects.filter(user=user, is_done=False, due_at__date__lte=horizon).count(),
        },
    }
