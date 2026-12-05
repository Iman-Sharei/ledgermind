from apps.dues.api.views.cheques import (
    ChequeDetailView,
    ChequeLinkCashView,
    ChequeListCreateView,
    ChequeStatusView,
)
from apps.dues.api.views.hub import DayAgendaView, DebtLinkCashView, DebtListCreateView, DueHubView, MonthCalendarView
from apps.dues.api.views.installments import (
    InstallmentDetailView,
    InstallmentListCreateView,
    InstallmentMarkPaidView,
    InstallmentPayCashView,
    InstallmentUnmarkPaidView,
)
from apps.dues.api.views.notes import NoteDetailView, NoteListCreateView
from apps.dues.api.views.parties import (
    PartyDetailView,
    PartyListCreateView,
    PartyPayView,
    PartyReceiveView,
    PartySettleView,
)
from apps.dues.api.views.reminders import ReminderDetailView, ReminderGenerateView, ReminderListCreateView

__all__ = [
    "DayAgendaView",
    "MonthCalendarView",
    "ChequeDetailView",
    "ChequeLinkCashView",
    "ChequeListCreateView",
    "ChequeStatusView",
    "DebtLinkCashView",
    "DebtListCreateView",
    "DueHubView",
    "InstallmentDetailView",
    "InstallmentListCreateView",
    "InstallmentMarkPaidView",
    "InstallmentPayCashView",
    "InstallmentUnmarkPaidView",
    "NoteDetailView",
    "NoteListCreateView",
    "PartyDetailView",
    "PartyListCreateView",
    "PartyPayView",
    "PartyReceiveView",
    "PartySettleView",
    "ReminderDetailView",
    "ReminderGenerateView",
    "ReminderListCreateView",
]
