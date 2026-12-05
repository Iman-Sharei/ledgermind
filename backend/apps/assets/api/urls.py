from django.urls import path

from apps.assets.api.views import AssetDetailView, AssetListCreateView, AssetSummaryView, AssetTxnCreateView

urlpatterns = [
    path("summary/", AssetSummaryView.as_view(), name="assets-summary"),
    path("", AssetListCreateView.as_view(), name="assets-list-create"),
    path("transactions/", AssetTxnCreateView.as_view(), name="assets-txn-create"),
    path("<int:asset_id>/", AssetDetailView.as_view(), name="assets-detail"),
]
