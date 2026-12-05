from django.conf import settings
from django.db import models

from apps.utils.models import TimeStampedModel


class SpendProfile(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="spend_profile",
    )
    window_start = models.DateField(null=True, blank=True)
    window_end = models.DateField(null=True, blank=True)
    months_covered = models.PositiveSmallIntegerField(default=0)
    ready = models.BooleanField(default=False, db_index=True)
    profile_json = models.JSONField(default=dict, blank=True)
    computed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self) -> str:
        return f"SpendProfile(user={self.user_id}, ready={self.ready})"


class AgentSuggestion(TimeStampedModel):
    class Kind(models.TextChoices):
        ADVICE = "advice", "Advice"  # answer to a user question (advise graph)
        INSIGHT = "insight", "Insight"  # proactive detector (budget pace, cash shortfall, …)
        CAPTURE = "capture", "Capture"  # "record it for me": typed text → draft transaction
        BUDGET_PLAN = "budget_plan", "Budget plan"  # proposed monthly limits

    class Intent(models.TextChoices):
        LOAN = "loan", "Loan"
        INSTALLMENT = "installment", "Installment"
        PURCHASE = "purchase", "Purchase"
        SPEND = "spend", "Spend"
        GENERAL = "general", "General"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DISMISSED = "dismissed", "Dismissed"
        EXPIRED = "expired", "Expired"
        CONFIRMED = "confirmed", "Confirmed"
        UNDONE = "undone", "Undone"  # confirmed, then reversed by compensating actions

    class Affordability(models.TextChoices):
        YES = "yes", "Yes"
        STRETCH = "stretch", "Stretch"
        NO = "no", "No"
        UNKNOWN = "unknown", "Unknown"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agent_suggestions",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.ADVICE, db_index=True)
    intent = models.CharField(max_length=32, choices=Intent.choices, default=Intent.GENERAL)
    message = models.TextField(blank=True)
    response_json = models.JSONField(default=dict, blank=True)
    affordability = models.CharField(
        max_length=16,
        choices=Affordability.choices,
        default=Affordability.UNKNOWN,
    )
    risk_level = models.CharField(max_length=16, blank=True, default="medium")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    proposed_actions = models.JSONField(default=list, blank=True)
    thread_id = models.CharField(max_length=64, blank=True, db_index=True)
    profile_months_used = models.PositiveSmallIntegerField(default=0)
    # Proactive insights are deduplicated / snoozed by a stable key, e.g. "budget_pace:12:2026-11"
    insight_key = models.CharField(max_length=96, blank=True, db_index=True)
    locale = models.CharField(max_length=8, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    applied_results = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"]),
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["user", "kind", "status"]),
        ]

    def __str__(self) -> str:
        return f"AgentSuggestion({self.id}, {self.intent}, {self.status})"


class AgentEpisode(TimeStampedModel):
    class Feedback(models.TextChoices):
        ACCEPT = "accept", "Accept"
        DISMISS = "dismiss", "Dismiss"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agent_episodes",
    )
    suggestion = models.ForeignKey(
        AgentSuggestion,
        on_delete=models.CASCADE,
        related_name="episodes",
    )
    feedback = models.CharField(max_length=16, choices=Feedback.choices)
    user_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]


class AgentMemoryChunk(TimeStampedModel):
    class SourceType(models.TextChoices):
        TXN_NOTE = "txn_note", "Transaction note"
        TXN_TITLE = "txn_title", "Transaction title"
        DUE_NOTE = "due_note", "Due note"
        USER_NOTE = "user_note", "User note"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="agent_memory_chunks",
    )
    source_type = models.CharField(max_length=32, choices=SourceType.choices)
    source_id = models.PositiveBigIntegerField()
    text = models.TextField()
    embedding = models.JSONField(default=list, blank=True)
    # Which embedder produced `embedding`; vectors from different models are never compared.
    embedding_model = models.CharField(max_length=64, blank=True)
    occurred_on = models.DateField(null=True, blank=True, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "source_type", "source_id"]),
            models.Index(fields=["user", "-occurred_on"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "source_type", "source_id"],
                name="uniq_agent_memory_chunk_source",
            )
        ]


class AgentRun(TimeStampedModel):
    """One agent use case (ask / advise / capture / categorize): what it cost and how it answered (ADR 0005)."""

    class Fallback(models.TextChoices):
        NONE = "", "LLM answered"
        OFFLINE = "offline", "No LLM configured"
        BREAKER_OPEN = "breaker_open", "LLM circuit open"
        DAILY_CAP = "daily_cap", "User's daily LLM cap reached"
        GLOBAL_CAP = "global_cap", "Global daily LLM cap reached"
        LLM_ERROR = "llm_error", "LLM call failed"
        INVALID_OUTPUT = "invalid_output", "LLM output rejected"
        NOT_NEEDED = "not_needed", "Rules only by design"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="agent_runs")
    suggestion = models.ForeignKey(AgentSuggestion, on_delete=models.SET_NULL, null=True, blank=True, related_name="runs")
    entry = models.CharField(max_length=16)
    route = models.CharField(max_length=16, blank=True)
    engine = models.CharField(max_length=16, blank=True)
    fallback = models.CharField(max_length=16, choices=Fallback.choices, blank=True, default=Fallback.NONE)
    prompt_version = models.CharField(max_length=48, blank=True)
    model = models.CharField(max_length=64, blank=True)
    llm_calls = models.PositiveSmallIntegerField(default=0)
    llm_failures = models.PositiveSmallIntegerField(default=0)
    tools_called = models.JSONField(default=list, blank=True)  # tool names in call order (no arguments)
    input_tokens = models.PositiveIntegerField(default=0)
    cached_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    request_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self) -> str:
        return f"AgentRun({self.id}, {self.entry}, {self.engine})"


class CategoryCorrection(TimeStampedModel):
    """The user moved a transaction from one category to another: the categorizer weighs this above plain history."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="category_corrections")
    title_key = models.CharField(max_length=200)  # normalized title (memory.normalize_text)
    txn_type = models.CharField(max_length=16)
    from_category = models.ForeignKey("ledger.Category", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    to_category = models.ForeignKey("ledger.Category", on_delete=models.CASCADE, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "txn_type", "-created_at"])]
