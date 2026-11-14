from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.dues.api.serializers import (
    ChequeSerializer,
    ChequeStatusSerializer,
    DebtSerializer,
    InstallmentSerializer,
    LinkCashSerializer,
    NoteSerializer,
    PartySerializer,
    PartySettleSerializer,
    PartyTransferSerializer,
    ReminderSerializer,
)
from apps.utils import error_codes
from apps.utils.exceptions import BusinessRuleViolationError
from apps.dues.models import Cheque, DebtParty, InstallmentPlan, Note, Party
from apps.dues.services import cash_link, cheques as cheque_services
from apps.dues.services import installments as installment_services
from apps.dues.services import notes as note_services
from apps.dues.services import parties as party_services
from apps.dues.services import party_ledger
from apps.dues.services import reminders as reminder_services
from apps.ledger.api.serializers import TransactionSerializer
from apps.ledger.models import AccountBook, Transaction


class DueHubView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request):
        u = request.user
        return Response(
            {
                "debts": DebtParty.objects.filter(user=u).count(),
                "notes": Note.objects.filter(user=u).count(),
                "transactions": Transaction.objects.filter(user=u).count(),
                "installments": InstallmentPlan.objects.filter(user=u).count(),
                "cheques": Cheque.objects.filter(user=u).count(),
                "accounts": AccountBook.objects.filter(user=u, is_archived=False).count(),
                "parties": Party.objects.filter(user=u).count(),
            }
        )


class PartyListCreateView(APIView):
    @extend_schema(responses=PartySerializer(many=True))
    def get(self, request):
        summary = party_ledger.party_list_summary(user=request.user)
        net = summary["net_balance"]
        return Response(
            {
                "net_balance": None if net is None else str(net),
                "net_by_currency": summary["net_by_currency"],
                "relation": summary["relation"],
                "count": summary["count"],
                "results": PartySerializer(summary["parties"], many=True).data,
            }
        )

    @extend_schema(request=PartySerializer, responses=PartySerializer)
    def post(self, request):
        ser = PartySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = {k: v for k, v in ser.validated_data.items() if k in ("name", "icon", "note", "currency")}
        obj = party_services.create_party(user=request.user, **data)
        return Response(PartySerializer(obj).data, status=201)


class PartyPayView(APIView):
    @extend_schema(request=PartyTransferSerializer, responses=TransactionSerializer)
    def post(self, request, party_id: int):
        ser = PartyTransferSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        txn = party_ledger.pay_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data, status=201)


class PartyReceiveView(APIView):
    @extend_schema(request=PartyTransferSerializer, responses=TransactionSerializer)
    def post(self, request, party_id: int):
        ser = PartyTransferSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        txn = party_ledger.receive_from_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data, status=201)


class PartySettleView(APIView):
    @extend_schema(request=PartySettleSerializer, responses=PartySerializer)
    def post(self, request, party_id: int):
        ser = PartySettleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        party = party_ledger.settle_party(user=request.user, party_id=party_id, **ser.validated_data)
        return Response(PartySerializer(party).data)


class ChequeListCreateView(APIView):
    @extend_schema(responses=ChequeSerializer(many=True))
    def get(self, request):
        return Response(ChequeSerializer(Cheque.objects.filter(user=request.user), many=True).data)

    @extend_schema(request=ChequeSerializer, responses=ChequeSerializer)
    def post(self, request):
        ser = ChequeSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = cheque_services.create_cheque(
            user=request.user,
            amount=data["amount"],
            currency=data.get("currency", "AMD"),
            due_date=data["due_date"],
            direction=data["direction"],
            party_id=data["counterparty"].id if data.get("counterparty") else None,
            party_name=data.get("party", ""),
            bank_label=data.get("bank_label", ""),
            cheque_number=data.get("cheque_number", ""),
            status=data.get("status", Cheque.Status.IN_PROGRESS),
            note=data.get("note", ""),
        )
        return Response(ChequeSerializer(obj).data, status=201)


class ChequeLinkCashView(APIView):
    """Poolaki dialog: ثبت تراکنش مرتبط با چک"""

    @extend_schema(request=LinkCashSerializer, responses=ChequeSerializer)
    def post(self, request, cheque_id: int):
        ser = LinkCashSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cheque = cash_link.link_cheque_to_cash(user=request.user, cheque_id=cheque_id, **ser.validated_data)
        return Response(ChequeSerializer(cheque).data)


class ChequeStatusView(APIView):
    @extend_schema(request=ChequeStatusSerializer, responses=ChequeSerializer)
    def post(self, request, cheque_id: int):
        ser = ChequeStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cheque = cheque_services.update_cheque_status(
            user=request.user, cheque_id=cheque_id, status=ser.validated_data["status"]
        )
        return Response(ChequeSerializer(cheque).data)


class DebtListCreateView(APIView):
    """Legacy read-only list. Create is deprecated — use Party ledger."""

    @extend_schema(responses=DebtSerializer(many=True))
    def get(self, request):
        return Response(DebtSerializer(DebtParty.objects.filter(user=request.user), many=True).data)

    @extend_schema(request=DebtSerializer, responses={400: dict})
    def post(self, request):
        raise BusinessRuleViolationError(
            detail="Use /api/dues/parties/ pay/receive instead of legacy debts.",
            code=error_codes.USE_PARTY_LEDGER,
        )


class DebtLinkCashView(APIView):
    """Legacy — prefer Party pay/receive."""

    @extend_schema(request=LinkCashSerializer, responses={400: dict})
    def post(self, request, debt_id: int):
        raise BusinessRuleViolationError(
            detail="Use /api/dues/parties/{id}/pay|receive/ instead.",
            code=error_codes.USE_PARTY_LEDGER,
        )


class InstallmentListCreateView(APIView):
    @extend_schema(responses=InstallmentSerializer(many=True))
    def get(self, request):
        return Response(InstallmentSerializer(InstallmentPlan.objects.filter(user=request.user), many=True).data)

    @extend_schema(request=InstallmentSerializer, responses=InstallmentSerializer)
    def post(self, request):
        ser = InstallmentSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = installment_services.create_installment(
            user=request.user,
            title=data["title"],
            installment_amount=data["installment_amount"],
            count=data["count"],
            start_date=data["start_date"],
            currency=data.get("currency", "AMD"),
            direction=data.get("direction", InstallmentPlan.Direction.PAYABLE),
            interval=data.get("interval", InstallmentPlan.Interval.MONTHLY),
            party_id=data["party"].id if data.get("party") else None,
            bank_label=data.get("bank_label", ""),
            note=data.get("note", ""),
            reminder_enabled=data.get("reminder_enabled", False),
        )
        return Response(InstallmentSerializer(obj).data, status=201)


class InstallmentMarkPaidView(APIView):
    """Poolaki «پرداخت کردم» — mark step paid without cash/P&L."""

    @extend_schema(request=None, responses=InstallmentSerializer)
    def post(self, request, plan_id: int):
        plan = cash_link.mark_installment_paid(user=request.user, plan_id=plan_id)
        return Response(InstallmentSerializer(plan).data)


class InstallmentPayCashView(APIView):
    """Poolaki «افزودن تراکنش مرتبط» — mark paid + post expense/income."""

    @extend_schema(request=LinkCashSerializer, responses=InstallmentSerializer)
    def post(self, request, plan_id: int):
        ser = LinkCashSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        plan, _txn = cash_link.pay_installment_with_cash(
            user=request.user, plan_id=plan_id, **ser.validated_data
        )
        return Response(InstallmentSerializer(plan).data)


class NoteListCreateView(APIView):
    @extend_schema(responses=NoteSerializer(many=True))
    def get(self, request):
        return Response(NoteSerializer(note_services.list_notes(user=request.user), many=True).data)

    @extend_schema(request=NoteSerializer, responses=NoteSerializer)
    def post(self, request):
        ser = NoteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = note_services.create_note(
            user=request.user,
            title=data["title"],
            occurred_on=data["occurred_on"],
            body=data.get("body", ""),
            reminder_on=data.get("reminder_on"),
        )
        return Response(NoteSerializer(obj).data, status=201)


class ReminderListCreateView(APIView):
    @extend_schema(responses=ReminderSerializer(many=True))
    def get(self, request):
        return Response(
            ReminderSerializer(reminder_services.list_reminders(user=request.user), many=True).data
        )

    @extend_schema(request=ReminderSerializer, responses=ReminderSerializer)
    def post(self, request):
        ser = ReminderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        obj = reminder_services.create_reminder(
            user=request.user,
            title=data["title"],
            due_at=data["due_at"],
            note=data.get("note", ""),
            is_done=data.get("is_done", False),
        )
        return Response(ReminderSerializer(obj).data, status=201)
