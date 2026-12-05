from django.urls import path

from apps.budget.api.views import BudgetDetailView, BudgetMonthView

urlpatterns = [
    path("month/", BudgetMonthView.as_view(), name="budget-month"),
    path("<int:budget_id>/", BudgetDetailView.as_view(), name="budget-detail"),
]
