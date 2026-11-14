from django.urls import path

from apps.dues.api.views import (
    ChequeLinkCashView,
    ChequeListCreateView,
    ChequeStatusView,
    DebtLinkCashView,
    DebtListCreateView,
    DueHubView,
    InstallmentListCreateView,
    InstallmentMarkPaidView,
    InstallmentPayCashView,
    NoteListCreateView,
    PartyListCreateView,
    PartyPayView,
    PartyReceiveView,
    PartySettleView,
    ReminderListCreateView,
)

urlpatterns = [
    path("hub/", DueHubView.as_view(), name="dues-hub"),
    path("parties/", PartyListCreateView.as_view(), name="dues-parties"),
    path("parties/<int:party_id>/pay/", PartyPayView.as_view(), name="dues-party-pay"),
    path("parties/<int:party_id>/receive/", PartyReceiveView.as_view(), name="dues-party-receive"),
    path("parties/<int:party_id>/settle/", PartySettleView.as_view(), name="dues-party-settle"),
    path("notes/", NoteListCreateView.as_view(), name="dues-notes"),
    path("cheques/", ChequeListCreateView.as_view(), name="dues-cheques"),
    path("cheques/<int:cheque_id>/status/", ChequeStatusView.as_view(), name="dues-cheque-status"),
    path("cheques/<int:cheque_id>/link-cash/", ChequeLinkCashView.as_view(), name="dues-cheque-link-cash"),
    path("installments/", InstallmentListCreateView.as_view(), name="dues-installments"),
    path(
        "installments/<int:plan_id>/mark-paid/",
        InstallmentMarkPaidView.as_view(),
        name="dues-installment-mark-paid",
    ),
    path(
        "installments/<int:plan_id>/pay-cash/",
        InstallmentPayCashView.as_view(),
        name="dues-installment-pay-cash",
    ),
    # Legacy debts: GET only useful; POST/link-cash rejected → Party ledger
    path("debts/", DebtListCreateView.as_view(), name="dues-debts"),
    path("debts/<int:debt_id>/link-cash/", DebtLinkCashView.as_view(), name="dues-debt-link-cash"),
    path("reminders/", ReminderListCreateView.as_view(), name="dues-reminders"),
]
