from django.contrib import admin

from apps.ledger.models import FxRate


@admin.register(FxRate)
class FxRateAdmin(admin.ModelAdmin):
    """Manual rates for when no FX feed is configured (FX_RATES_URL)."""

    list_display = ("as_of", "base", "quote", "rate", "source")
    list_filter = ("base", "quote", "source")
    date_hierarchy = "as_of"
