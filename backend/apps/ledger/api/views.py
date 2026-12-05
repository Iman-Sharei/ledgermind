from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ledger.api.serializers import (
    FxRateQuerySerializer,
    FxRateSerializer,
    AccountCreateSerializer,
    AccountListQuerySerializer,
    AccountSerializer,
    AccountUpdateSerializer,
    CategoryCreateSerializer,
    CategoryListQuerySerializer,
    CategorySerializer,
    CategoryUpdateSerializer,
    ExpenseIncomeCreateSerializer,
    ExpenseIncomeUpdateSerializer,
    HomeQuerySerializer,
    HomeSummarySerializer,
    SeedResultSerializer,
    TransactionListQuerySerializer,
    TransactionSerializer,
    TransferCreateSerializer,
)
from apps.ledger.services import accounts as account_services
from apps.ledger.services import fx as fx_services
from apps.ledger.services import categories as category_services
from apps.ledger.services import queries as ledger_queries
from apps.ledger.services import transactions as txn_services
from apps.utils import error_codes
from apps.utils.exceptions import ResourceNotFoundError
from apps.utils.api.params import validate_query
from apps.utils.api.schema import errors
from apps.utils.pagination import StandardPagination


class AccountListCreateView(APIView):
    @extend_schema(
        summary="List accounts",
        parameters=[AccountListQuerySerializer],
        responses={200: AccountSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(AccountListQuerySerializer, request)
        qs = account_services.list_accounts(user=request.user, include_archived=params["include_archived"])
        return Response(AccountSerializer(qs, many=True).data)

    @extend_schema(
        summary="Create an account (optional opening balance)",
        request=AccountCreateSerializer,
        responses={201: AccountSerializer, **errors(400, 401, s400=error_codes.INITIAL_BALANCE_REQUIRES_TRACKING)},
    )
    def post(self, request):
        ser = AccountCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        account = account_services.create_account(
            user=request.user,
            kind=data.pop("kind"),
            name=data.pop("name"),
            currency=data.pop("currency"),
            initial_balance=data.pop("initial_balance", 0),
            track_balance=data.pop("track_balance", True),
            **data,
        )
        return Response(AccountSerializer(account).data, status=201)


class AccountDetailView(APIView):
    @extend_schema(
        summary="Get an account",
        responses={200: AccountSerializer, **errors(401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def get(self, request, account_id: int):
        account = account_services.get_user_account(user=request.user, account_id=account_id, include_archived=True)
        return Response(AccountSerializer(account).data)

    @extend_schema(
        summary="Update account metadata, balance tracking, or restore from archive",
        request=AccountUpdateSerializer,
        responses={200: AccountSerializer, **errors(400, 401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def patch(self, request, account_id: int):
        ser = AccountUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        account = account_services.update_account(user=request.user, account_id=account_id, **ser.validated_data)
        return Response(AccountSerializer(account).data)

    @extend_schema(
        summary="Archive an account (soft delete; history is kept)",
        request=None,
        responses={200: AccountSerializer, **errors(401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def delete(self, request, account_id: int):
        account = account_services.archive_account(user=request.user, account_id=account_id)
        return Response(AccountSerializer(account).data)


class HomeSummaryView(APIView):
    @extend_schema(
        summary="Home: balances per currency, accounts, recent transactions (optionally one account's)",
        parameters=[HomeQuerySerializer],
        responses={200: HomeSummarySerializer, **errors(400, 401, 404, s404=error_codes.ACCOUNT_NOT_FOUND)},
    )
    def get(self, request):
        params = validate_query(HomeQuerySerializer, request)
        accounts = account_services.list_accounts(user=request.user)
        totals = account_services.total_balance_by_currency(user=request.user)
        recent = ledger_queries.recent_transactions(user=request.user, account_id=params.get("account_id"))
        primary = account_services.home_currency(user=request.user, totals=totals)
        return Response(
            {
                "balances_by_currency": {k: str(v) for k, v in totals.items()},
                "primary_currency": primary,
                "net_worth": fx_services.net_worth(totals=totals, currency=primary),
                "accounts": AccountSerializer(accounts, many=True).data,
                "recent_transactions": TransactionSerializer(recent, many=True).data,
            }
        )


class CategoryListCreateView(APIView):
    @extend_schema(
        summary="List top-level categories with children",
        parameters=[CategoryListQuerySerializer],
        responses={200: CategorySerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        params = validate_query(CategoryListQuerySerializer, request)
        qs = category_services.list_categories(user=request.user, kind=params.get("kind"))
        return Response(CategorySerializer(qs, many=True).data)

    @extend_schema(
        summary="Create a category or subcategory",
        request=CategoryCreateSerializer,
        responses={
            201: CategorySerializer,
            **errors(400, 401, 404, 409, s404=error_codes.CATEGORY_NOT_FOUND, s409=error_codes.CATEGORY_EXISTS),
        },
    )
    def post(self, request):
        ser = CategoryCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        cat = category_services.create_category(
            user=request.user,
            kind=data.pop("kind"),
            name=data.pop("name"),
            parent_id=data.pop("parent_id", None),
            **data,
        )
        return Response(CategorySerializer(cat).data, status=201)


class CategorySeedView(APIView):
    @extend_schema(summary="Seed default categories (no-op if any exist)", request=None, responses={200: SeedResultSerializer, **errors(401)})
    def post(self, request):
        created = category_services.seed_default_categories(user=request.user)
        return Response({"status": "seeded" if created else "exists", "created": created})


class CategoryDetailView(APIView):
    @extend_schema(
        summary="Rename or restyle a category",
        request=CategoryUpdateSerializer,
        responses={
            200: CategorySerializer,
            **errors(400, 401, 404, 409, s404=error_codes.CATEGORY_NOT_FOUND, s409=error_codes.CATEGORY_EXISTS),
        },
    )
    def patch(self, request, category_id: int):
        ser = CategoryUpdateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        cat = category_services.update_category(user=request.user, category_id=category_id, **ser.validated_data)
        return Response(CategorySerializer(cat).data)

    @extend_schema(
        summary="Delete a category (transactions become uncategorized)",
        request=None,
        responses={204: None, **errors(401, 404, s404=error_codes.CATEGORY_NOT_FOUND)},
    )
    def delete(self, request, category_id: int):
        category_services.delete_category(user=request.user, category_id=category_id)
        return Response(status=204)


class TransactionListCreateView(APIView):
    @extend_schema(
        summary="List transactions with filters",
        parameters=[
            TransactionListQuerySerializer,
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
        ],
        responses={200: TransactionSerializer(many=True), **errors(400, 401)},
    )
    def get(self, request):
        filters = validate_query(TransactionListQuerySerializer, request)
        qs = ledger_queries.filter_transactions(user=request.user, filters=filters)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response(TransactionSerializer(page, many=True).data)

    @extend_schema(
        summary="Create an expense or income",
        request=ExpenseIncomeCreateSerializer,
        responses={
            201: TransactionSerializer,
            **errors(400, 401, 404, s400=error_codes.INSUFFICIENT_BALANCE, s404=error_codes.ACCOUNT_NOT_FOUND),
        },
    )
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
    @extend_schema(
        summary="Transfer between two own accounts (cross-currency: received amount, rate or stored rate; optional fee)",
        request=TransferCreateSerializer,
        responses={
            201: TransactionSerializer,
            **errors(400, 401, 404, s400=error_codes.FX_RATE_REQUIRED, s404=error_codes.ACCOUNT_NOT_FOUND),
        },
    )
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
            to_amount=data.get("to_amount"),
            fx_rate=data.get("fx_rate"),
            fee=data.get("fee"),
        )
        return Response(TransactionSerializer(txn).data, status=201)


class FxRateView(APIView):
    @extend_schema(
        summary="Latest stored exchange rate (1 base = rate quote)",
        parameters=[FxRateQuerySerializer],
        responses={200: FxRateSerializer, **errors(400, 401, 404, s404=error_codes.FX_RATE_UNAVAILABLE)},
    )
    def get(self, request):
        params = validate_query(FxRateQuerySerializer, request)
        rate = fx_services.get_rate(params["base"], params["quote"])
        if rate is None:
            raise ResourceNotFoundError(detail="No recent rate for this pair.", code=error_codes.FX_RATE_UNAVAILABLE)
        return Response(FxRateSerializer(rate).data)


class TransactionDetailView(APIView):
    @extend_schema(
        summary="Get a transaction",
        responses={200: TransactionSerializer, **errors(401, 404, s404=error_codes.TRANSACTION_NOT_FOUND)},
    )
    def get(self, request, txn_id: int):
        return Response(TransactionSerializer(txn_services.get_transaction(user=request.user, txn_id=txn_id)).data)

    @extend_schema(
        summary="Edit an expense/income in place",
        request=ExpenseIncomeUpdateSerializer,
        responses={
            200: TransactionSerializer,
            **errors(400, 401, 404, s400=error_codes.TRANSACTION_NOT_EDITABLE, s404=error_codes.TRANSACTION_NOT_FOUND),
        },
    )
    def patch(self, request, txn_id: int):
        ser = ExpenseIncomeUpdateSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        txn = txn_services.update_expense_income(user=request.user, txn_id=txn_id, **ser.validated_data)
        return Response(TransactionSerializer(txn).data)

    @extend_schema(
        summary="Delete a transaction and reverse its balance effect",
        request=None,
        responses={204: None, **errors(401, 404, s404=error_codes.TRANSACTION_NOT_FOUND)},
    )
    def delete(self, request, txn_id: int):
        txn_services.delete_transaction(user=request.user, txn_id=txn_id)
        return Response(status=204)
