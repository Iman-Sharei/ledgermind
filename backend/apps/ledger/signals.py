"""Domain signals other apps may listen to (the ledger never imports them)."""

from django.dispatch import Signal

# The user changed an expense/income's category. kwargs: user, transaction, from_category_id, to_category_id
category_changed = Signal()
