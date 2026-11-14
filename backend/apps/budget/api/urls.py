from django.urls import path

from apps.budget.api.views import BudgetMonthView

urlpatterns = [
    path("month/", BudgetMonthView.as_view(), name="budget-month"),
]
