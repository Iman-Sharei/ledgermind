from django.urls import path

from apps.ledger.api.views import (
    AccountDetailView,
    AccountListCreateView,
    CategoryDetailView,
    CategoryListCreateView,
    CategorySeedView,
    FxRateView,
    HomeSummaryView,
    TransactionDetailView,
    TransactionListCreateView,
    TransferCreateView,
)

urlpatterns = [
    path("home/", HomeSummaryView.as_view(), name="ledger-home"),
    path("accounts/", AccountListCreateView.as_view(), name="ledger-accounts"),
    path("accounts/<int:account_id>/", AccountDetailView.as_view(), name="ledger-account-detail"),
    path("categories/", CategoryListCreateView.as_view(), name="ledger-categories"),
    path("categories/seed/", CategorySeedView.as_view(), name="ledger-categories-seed"),
    path("categories/<int:category_id>/", CategoryDetailView.as_view(), name="ledger-category-detail"),
    path("transactions/", TransactionListCreateView.as_view(), name="ledger-transactions"),
    path("transactions/<int:txn_id>/", TransactionDetailView.as_view(), name="ledger-transaction-detail"),
    path("transfers/", TransferCreateView.as_view(), name="ledger-transfers"),
    path("fx-rate/", FxRateView.as_view(), name="ledger-fx-rate"),
]
