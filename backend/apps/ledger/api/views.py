from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ledger.api.serializers import (
    AccountCreateSerializer,
    AccountSerializer,
    AccountUpdateSerializer,
    CategoryCreateSerializer,
    CategorySerializer,
    ExpenseIncomeCreateSerializer,
    ExpenseIncomeUpdateSerializer,
    TransferCreateSerializer,
    TransactionSerializer,
)
from apps.ledger.models import AccountBook, Category, Transaction
from apps.ledger.services import accounts as account_services
from apps.ledger.services import categories as category_services
from apps.ledger.services import transactions as txn_services
from apps.utils.pagination import StandardPagination


class AccountListCreateView(APIView):
    @extend_schema(responses=AccountSerializer(many=True))
    def get(self, request):
        qs = AccountBook.objects.filter(user=request.user, is_archived=False)
        return Response(AccountSerializer(qs, many=True).data)

    @extend_schema(request=AccountCreateSerializer, responses=AccountSerializer)
    def post(self, request):
        ser = AccountCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        account = account_services.create_account(
            user=request.user,
            kind=data["kind"],
            name=data["name"],
            currency=data["currency"],
            initial_balance=data.get("initial_balance", 0),
            card_number_last4=data.get("card_number_last4", ""),
            bank_label=data.get("bank_label", ""),
            color=data.get("color", ""),
            icon=data.get("icon", ""),
            track_balance=data.get("track_balance", True),
        )
        return Response(AccountSerializer(account).data, status=201)


class AccountDetailView(APIView):
    @extend_schema(responses=AccountSerializer)
    def get(self, request, account_id: int):
        account = account_services.get_user_account(user=request.user, account_id=account_id)
        return Response(AccountSerializer(account).data)

    @extend_schema(request=AccountUpdateSerializer, responses=AccountSerializer)
    def patch(self, request, account_id: int):
        ser = AccountUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        account = account_services.update_account(
            user=request.user, account_id=account_id, **ser.validated_data
        )
        return Response(AccountSerializer(account).data)

    @extend_schema(responses=AccountSerializer)
    def delete(self, request, account_id: int):
        account = account_services.archive_account(user=request.user, account_id=account_id)
        return Response(AccountSerializer(account).data)


class HomeSummaryView(APIView):
    @extend_schema(responses={200: dict})
    def get(self, request):
        accounts = AccountBook.objects.filter(user=request.user, is_archived=False)
        totals = account_services.total_balance_by_currency(user=request.user)
        recent = Transaction.objects.filter(user=request.user)[:20]
        return Response(
            {
                "balances_by_currency": {k: str(v) for k, v in totals.items()},
                "accounts": AccountSerializer(accounts, many=True).data,
                "recent_transactions": TransactionSerializer(recent, many=True).data,
            }
        )


class CategoryListCreateView(APIView):
    @extend_schema(responses=CategorySerializer(many=True))
    def get(self, request):
        kind = request.query_params.get("kind")
        qs = Category.objects.filter(user=request.user, parent__isnull=True)
        if kind:
            qs = qs.filter(kind=kind)
        return Response(CategorySerializer(qs, many=True).data)

    @extend_schema(request=CategoryCreateSerializer, responses=CategorySerializer)
    def post(self, request):
        ser = CategoryCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        cat = category_services.create_category(
            user=request.user,
            kind=data["kind"],
            name=data["name"],
            parent_id=data.get("parent_id"),
            icon=data.get("icon", ""),
            color=data.get("color", ""),
        )
        return Response(CategorySerializer(cat).data, status=201)


class CategorySeedView(APIView):
    @extend_schema(responses={200: dict})
    def post(self, request):
        category_services.seed_default_categories(user=request.user)
        return Response({"status": "seeded"})


class CategoryDetailView(APIView):
    @extend_schema(responses={204: None})
    def delete(self, request, category_id: int):
        category_services.delete_category(user=request.user, category_id=category_id)
        return Response(status=204)


class TransactionListCreateView(APIView):
    @extend_schema(responses=TransactionSerializer(many=True))
    def get(self, request):
        qs = Transaction.objects.filter(user=request.user)
        occurred_on = request.query_params.get("occurred_on")
        if occurred_on:
            qs = qs.filter(occurred_on=occurred_on)
        month = request.query_params.get("month")  # YYYY-MM
        if month:
            year, mon = month.split("-")
            qs = qs.filter(occurred_on__year=int(year), occurred_on__month=int(mon))
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(TransactionSerializer(page, many=True).data)

    @extend_schema(request=ExpenseIncomeCreateSerializer, responses=TransactionSerializer)
    def post(self, request):
        ser = ExpenseIncomeCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        txn = txn_services.create_expense_income(
            user=request.user,
            txn_type=data["type"],
            amount=data["amount"],
            account_id=data["account_id"],
            category_id=data.get("category_id"),
            party_id=data.get("party_id"),
            title=data.get("title", ""),
            note=data.get("note", ""),
            occurred_on=data["occurred_on"],
        )
        return Response(TransactionSerializer(txn).data, status=201)


class TransferCreateView(APIView):
    @extend_schema(request=TransferCreateSerializer, responses=TransactionSerializer)
    def post(self, request):
        ser = TransferCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        txn = txn_services.create_transfer(
            user=request.user,
            amount=data["amount"],
            from_account_id=data["from_account_id"],
            to_account_id=data["to_account_id"],
            title=data.get("title", ""),
            note=data.get("note", ""),
            occurred_on=data["occurred_on"],
        )
        return Response(TransactionSerializer(txn).data, status=201)


class TransactionDetailView(APIView):
    @extend_schema(request=ExpenseIncomeUpdateSerializer, responses=TransactionSerializer)
    def patch(self, request, txn_id: int):
        ser = ExpenseIncomeUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        txn = txn_services.update_expense_income(user=request.user, txn_id=txn_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data)

    @extend_schema(responses={204: None})
    def delete(self, request, txn_id: int):
        txn_services.delete_transaction(user=request.user, txn_id=txn_id)
        return Response(status=204)
