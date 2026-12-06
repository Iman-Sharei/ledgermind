from decimal import Decimal

from django.conf import settings
from rest_framework import serializers

from apps.budget.api.serializers import BudgetRowSerializer

from apps.agent_ui.models import AgentSuggestion
from apps.ledger.models import Currency, TransactionType

LOCALE_CHOICES = [(c, c) for c in settings.LEDGERMIND_LOCALES]


class AgentAdviseInputSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=4000)
    intent = serializers.ChoiceField(choices=AgentSuggestion.Intent.choices, required=False)
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, required=False, min_value=Decimal("0.01"))
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    term_months = serializers.IntegerField(required=False, min_value=1, max_value=600)
    thread_id = serializers.RegexField(r"^[a-f0-9]{8,64}$", required=False)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)


class AgentAskInputSerializer(serializers.Serializer):
    """'Ask LedgerMind': the router decides whether to record, advise, plan a budget or answer."""

    message = serializers.CharField(max_length=4000)
    thread_id = serializers.RegexField(r"^[a-f0-9]{8,64}$", required=False)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)
    account_id = serializers.IntegerField(required=False, min_value=1, help_text="Default account when recording")
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    year = serializers.IntegerField(required=False, min_value=2000, max_value=2100, help_text="Screen context (report month)")
    month = serializers.IntegerField(required=False, min_value=1, max_value=12)


class AgentCaptureInputSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=1000, help_text='What to record, e.g. "coffee 1500 AMD yesterday" (no SMS)')
    account_id = serializers.IntegerField(required=False, min_value=1)
    currency = serializers.ChoiceField(choices=Currency.choices, required=False)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)


class AgentCategorizeInputSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    type = serializers.ChoiceField(choices=[TransactionType.EXPENSE, TransactionType.INCOME], default=TransactionType.EXPENSE)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=10, default=3)
    use_llm = serializers.BooleanField(required=False, default=False)


class CategorySuggestionSerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    name = serializers.CharField()
    parent_id = serializers.IntegerField(allow_null=True)
    confidence = serializers.FloatField()
    source = serializers.ChoiceField(choices=["history", "keyword", "llm"])


class AgentBudgetPlanInputSerializer(serializers.Serializer):
    year = serializers.IntegerField(required=False, min_value=2000, max_value=2100)
    month = serializers.IntegerField(required=False, min_value=1, max_value=12)
    savings_pct = serializers.IntegerField(required=False, min_value=0, max_value=50, default=10)
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)


class AgentFeedbackInputSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["accept", "dismiss"])
    note = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class AgentConfirmInputSerializer(serializers.Serializer):
    action_types = serializers.ListField(child=serializers.CharField(max_length=64), required=False, max_length=10)
    action_indexes = serializers.ListField(child=serializers.IntegerField(min_value=0), required=False, max_length=10)
    overrides = serializers.DictField(
        child=serializers.DictField(),
        required=False,
        help_text='Per-action payload edits keyed by index, e.g. {"0": {"category_id": 7}}',
    )


class AgentSuggestionListQuerySerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AgentSuggestion.Status.choices, required=False)
    kind = serializers.ChoiceField(choices=AgentSuggestion.Kind.choices, required=False)


class AgentLocaleQuerySerializer(serializers.Serializer):
    locale = serializers.ChoiceField(choices=LOCALE_CHOICES, required=False)


class AgentBudgetRulesQuerySerializer(AgentLocaleQuerySerializer):
    year = serializers.IntegerField(min_value=2000, max_value=2100, required=False)
    month = serializers.IntegerField(min_value=1, max_value=12, required=False)


class AgentBudgetRulesOutputSerializer(serializers.Serializer):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    summary = serializers.CharField()
    rules = serializers.ListField(child=serializers.CharField(), help_text="How the user's budgets work, in their language")
    budgets = BudgetRowSerializer(many=True)


class AgentActionSerializer(serializers.Serializer):
    type = serializers.CharField()
    label = serializers.CharField()
    payload = serializers.DictField()
    side_effect = serializers.BooleanField(required=False)
    hint = serializers.CharField(required=False, help_text="The model's own wording for an action it proposed (the label is built from the payload).")


class AgentSuggestionOutputSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kind = serializers.CharField()
    intent = serializers.CharField()
    summary = serializers.CharField(allow_blank=True)
    rationale = serializers.CharField(allow_blank=True)
    affordability = serializers.CharField()
    risk_level = serializers.CharField()
    status = serializers.CharField()
    proposed_actions = AgentActionSerializer(many=True)
    applied_results = serializers.ListField(child=serializers.DictField())
    thread_id = serializers.CharField(allow_blank=True)
    profile_months_used = serializers.IntegerField()
    numbers_cited = serializers.DictField(required=False)
    insight_key = serializers.CharField(allow_blank=True)
    locale = serializers.CharField(allow_blank=True)
    engine = serializers.CharField(required=False)
    route = serializers.ChoiceField(choices=["record", "advise", "ask", "budget"], required=False)
    prompt_version = serializers.CharField(required=False, help_text="Prompt set that produced this answer")
    fallback = serializers.CharField(
        required=False,
        allow_blank=True,
        help_text="Why the rules answered instead of the LLM: '' (LLM answered), offline, breaker_open, daily_cap, "
        "global_cap, llm_error, invalid_output, not_needed",
    )
    severity = serializers.CharField(required=False)
    insight_kind = serializers.CharField(required=False)
    exclusive = serializers.BooleanField(required=False, help_text="Write actions are alternatives: confirm one")
    why = serializers.DictField(
        required=False,
        help_text="Insights only: {rule: the check that fired, facts: its numbers, learned: {accepts, dismisses, standing}, note}",
    )
    expires_at = serializers.CharField(allow_null=True)
    created_at = serializers.CharField(allow_null=True)


class AgentConfirmOutputSerializer(serializers.Serializer):
    suggestion_id = serializers.IntegerField()
    status = serializers.CharField()
    results = serializers.ListField(child=serializers.DictField())


class AgentFeedbackOutputSerializer(serializers.Serializer):
    suggestion_id = serializers.IntegerField()
    status = serializers.CharField()
    feedback = serializers.CharField()


class AgentStripOutputSerializer(serializers.Serializer):
    enabled = serializers.BooleanField()
    provider = serializers.CharField(allow_null=True, required=False)
    suggestion = serializers.CharField(allow_null=True, required=False)
    popup_available = serializers.BooleanField()
    profile_ready = serializers.BooleanField(required=False)
    months_covered = serializers.IntegerField(required=False)
    suggestion_id = serializers.IntegerField(allow_null=True, required=False)
    kind = serializers.CharField(allow_null=True, required=False)
    affordability = serializers.CharField(required=False)
    risk_level = serializers.CharField(required=False)
    severity = serializers.CharField(allow_null=True, required=False)
    actions_count = serializers.IntegerField(required=False)
    insights_count = serializers.IntegerField(required=False)


class AgentProfileOutputSerializer(serializers.Serializer):
    ready = serializers.BooleanField()
    months_covered = serializers.IntegerField()
    window_start = serializers.CharField(allow_null=True)
    window_end = serializers.CharField(allow_null=True)
    computed_at = serializers.CharField(allow_null=True)
    profile = serializers.DictField()


class AgentQueuedSerializer(serializers.Serializer):
    queued = serializers.BooleanField()


class AgentReindexOutputSerializer(serializers.Serializer):
    indexed = serializers.IntegerField()


# `?async=1` — `async` is a Python keyword, so the field is declared through type().
AsyncQuerySerializer = type(
    "AsyncQuerySerializer",
    (serializers.Serializer,),
    {"async": serializers.BooleanField(required=False, default=False)},
)
