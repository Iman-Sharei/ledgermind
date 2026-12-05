"""
What the agent learns from the user's own feedback (ADR 0005). Deterministic, per user, explainable.

Insights (from AgentEpisode accept / dismiss, last LEARN_WINDOW_DAYS only, so a mute wears off):
- per insight kind a smoothed dismiss rate (dismisses + 1) / (feedback + 2);
- `boosted`  — accepted at least twice and rarely dismissed: listed first within its severity and alerted one
  severity level earlier (a "medium" alert for a user whose threshold is "high");
- `demoted`  — dismissed at least LEARN_MUTE_AFTER times and never accepted: listed last within its severity
  and no proactive alert; HIGH-severity kinds (cash shortfall, overdue cheque…) are never silenced, only demoted;
- the snooze after a dismiss grows with the dismiss count of that kind (×1…×4 of AGENT_DISMISS_SNOOZE_DAYS).

Categories (from CategoryCorrection rows, written when the user changes a transaction's category): the
categorizer adds a heavier vote for the category the user chose and a penalty for the one they replaced.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

LEARN_WINDOW_DAYS = 90
LEARN_MUTE_AFTER = 3
LEARN_BOOST_AFTER = 2
SNOOZE_MAX_FACTOR = 4


@dataclass(frozen=True)
class KindStats:
    accepts: int = 0
    dismisses: int = 0

    @property
    def dismiss_rate(self) -> float:
        return (self.dismisses + 1) / (self.accepts + self.dismisses + 2)

    @property
    def standing(self) -> str:
        if self.accepts == 0 and self.dismisses >= LEARN_MUTE_AFTER:
            return "demoted"
        if self.accepts >= LEARN_BOOST_AFTER and self.dismiss_rate <= 0.34:
            return "boosted"
        return "normal"

    def as_dict(self) -> dict:
        return {"accepts": self.accepts, "dismisses": self.dismisses, "standing": self.standing}


RANK = {"boosted": 0, "normal": 1, "demoted": 2}


def insight_kind(insight_key: str) -> str:
    return (insight_key or "").split(":", 1)[0]


def insight_feedback(*, user) -> dict[str, KindStats]:
    from apps.agent_ui.models import AgentEpisode, AgentSuggestion

    since = timezone.now() - timedelta(days=LEARN_WINDOW_DAYS)
    rows = AgentEpisode.objects.filter(user=user, suggestion__kind=AgentSuggestion.Kind.INSIGHT, created_at__gte=since).values_list(
        "suggestion__insight_key", "feedback"
    )
    counts: dict[str, list[int]] = {}
    for key, feedback in rows:
        slot = counts.setdefault(insight_kind(key), [0, 0])
        slot[0 if feedback == AgentEpisode.Feedback.ACCEPT else 1] += 1
    return {kind: KindStats(accepts=a, dismisses=d) for kind, (a, d) in counts.items()}


def snooze_days(stats: KindStats | None) -> int:
    """1st dismiss → the base snooze; each further dismiss of the same kind adds one more, up to ×4."""
    factor = min(max(stats.dismisses if stats else 1, 1), SNOOZE_MAX_FACTOR)
    return settings.AGENT_DISMISS_SNOOZE_DAYS * factor


def alert_allowed(*, stats: KindStats | None, severity_rank: int, threshold_rank: int) -> bool:
    """Severity ranks: high=0, medium=1, low=2 (lower is more severe)."""
    standing = stats.standing if stats else "normal"
    if standing == "demoted" and severity_rank > 0:
        return False
    if standing == "boosted":
        severity_rank = max(severity_rank - 1, 0)
    return severity_rank <= threshold_rank


# ---------------------------------------------------------------- category corrections


def record_category_correction(*, user, title: str, txn_type: str, from_category_id: int | None, to_category_id: int | None) -> None:
    """Called when the user changes a transaction's category (ledger signal); ignored without a title or target."""
    from apps.agent_ui.models import CategoryCorrection
    from apps.agent_ui.services.memory import normalize_text

    key = normalize_text(title or "").strip()[:200]
    if not key or not to_category_id or from_category_id == to_category_id:
        return
    CategoryCorrection.objects.create(user=user, title_key=key, txn_type=txn_type, from_category_id=from_category_id, to_category_id=to_category_id)
