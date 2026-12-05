from django.urls import path

from apps.dues.api import views as v

urlpatterns = [
    path("hub/", v.DueHubView.as_view(), name="dues-hub"),
    path("day/", v.DayAgendaView.as_view(), name="dues-day"),
    path("calendar/", v.MonthCalendarView.as_view(), name="dues-calendar"),
    path("parties/", v.PartyListCreateView.as_view(), name="dues-parties"),
    path("parties/<int:party_id>/", v.PartyDetailView.as_view(), name="dues-party-detail"),
    path("parties/<int:party_id>/pay/", v.PartyPayView.as_view(), name="dues-party-pay"),
    path("parties/<int:party_id>/receive/", v.PartyReceiveView.as_view(), name="dues-party-receive"),
    path("parties/<int:party_id>/settle/", v.PartySettleView.as_view(), name="dues-party-settle"),
    path("notes/", v.NoteListCreateView.as_view(), name="dues-notes"),
    path("notes/<int:note_id>/", v.NoteDetailView.as_view(), name="dues-note-detail"),
    path("cheques/", v.ChequeListCreateView.as_view(), name="dues-cheques"),
    path("cheques/<int:cheque_id>/", v.ChequeDetailView.as_view(), name="dues-cheque-detail"),
    path("cheques/<int:cheque_id>/status/", v.ChequeStatusView.as_view(), name="dues-cheque-status"),
    path("cheques/<int:cheque_id>/link-cash/", v.ChequeLinkCashView.as_view(), name="dues-cheque-link-cash"),
    path("installments/", v.InstallmentListCreateView.as_view(), name="dues-installments"),
    path("installments/<int:plan_id>/", v.InstallmentDetailView.as_view(), name="dues-installment-detail"),
    path("installments/<int:plan_id>/mark-paid/", v.InstallmentMarkPaidView.as_view(), name="dues-installment-mark-paid"),
    path(
        "installments/<int:plan_id>/unmark-paid/",
        v.InstallmentUnmarkPaidView.as_view(),
        name="dues-installment-unmark-paid",
    ),
    path("installments/<int:plan_id>/pay-cash/", v.InstallmentPayCashView.as_view(), name="dues-installment-pay-cash"),
    # Legacy debts: GET only useful; POST/link-cash rejected → Party ledger
    path("debts/", v.DebtListCreateView.as_view(), name="dues-debts"),
    path("debts/<int:debt_id>/link-cash/", v.DebtLinkCashView.as_view(), name="dues-debt-link-cash"),
    path("reminders/", v.ReminderListCreateView.as_view(), name="dues-reminders"),
    path("reminders/generate/", v.ReminderGenerateView.as_view(), name="dues-reminders-generate"),
    path("reminders/<int:reminder_id>/", v.ReminderDetailView.as_view(), name="dues-reminder-detail"),
]
