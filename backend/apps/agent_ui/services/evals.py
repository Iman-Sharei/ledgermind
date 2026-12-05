"""
Agent evaluation pipeline — a versioned dataset of real user messages, scored by deterministic checks.

- offline (default): the rules path with no LLM (router, capture parser, topic answers, planners); CI gates it;
- live (`--llm`): the configured chat model, k runs per case → a pass rate per case (models are stochastic).
Checks per case: route, answer topic, proposed actions (type + payload values), forbidden action types,
follow-up questions (`needs`), summary must / must-not contain, tools the model called (live only) and, with
`--judge`, a calibrated LLM judge (eval_judge.py). A case is one message or several `turns` in one thread
(multi-turn: every turn must pass). Adversarial cases put injected text in the fixture's own data.
Also: memory retrieval recall@k (evals/memory.json) and a per-mode baseline (evals/baseline.json) that the
command compares against to list regressions. The fixture user is built inside a transaction that is always
rolled back, so it is safe to run against any database. `python manage.py agent_eval --help`.
"""

from __future__ import annotations

import json
import statistics
import time
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

EVALS_DIR = Path(__file__).resolve().parent.parent / "evals"
DEFAULT_DATASET = EVALS_DIR / "cases.json"
DEFAULT_BASELINE = EVALS_DIR / "baseline.json"
MEMORY_DATASET = EVALS_DIR / "memory.json"


class _Rollback(Exception):
    pass


def load_dataset(path: str | Path | None = None) -> dict:
    data = json.loads(Path(path or DEFAULT_DATASET).read_text(encoding="utf-8"))
    ids = [c["id"] for c in data["cases"]]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case ids in the eval dataset.")
    return data


def _day(month_offset: int, day: int) -> date:
    today = timezone.localdate()
    idx = today.year * 12 + today.month - 1 + month_offset
    year, month = idx // 12, idx % 12 + 1
    return date(year, month, max(1, min(day, monthrange(year, month)[1])))


def build_fixture(spec: dict):
    """A realistic user from the dataset's fixture block (accounts, history, budgets, dues, parties)."""
    from apps.accounts.models import User
    from apps.budget.services.budget import upsert_budget
    from apps.dues.models import Cheque, Note, Party
    from apps.dues.services.installments import create_installment
    from apps.ledger.models import Category, FxRate
    from apps.ledger.services.accounts import create_account
    from apps.ledger.services.categories import seed_default_categories
    from apps.ledger.services.transactions import create_expense_income

    today = timezone.localdate()
    user = User.objects.create_user(email=spec["email"], password=None, locale=spec.get("locale", "en"), display_currency=spec.get("display_currency", "AMD"))
    seed_default_categories(user=user)
    accounts = {
        a["name"]: create_account(user=user, kind="bank_card", name=a["name"], currency=a["currency"], initial_balance=Decimal(a["balance"]))
        for a in spec.get("accounts", [])
    }
    for r in spec.get("fx_rates", []):
        FxRate.objects.create(base=r["base"], quote=r["quote"], rate=Decimal(r["rate"]), as_of=today, source="eval")

    def category(name, kind="expense"):
        return Category.objects.get(user=user, name=name, kind=kind)

    for txn in spec.get("transactions", []):
        create_expense_income(
            user=user,
            txn_type=txn["type"],
            amount=Decimal(txn["amount"]),
            account_id=accounts[txn["account"]].id,
            category_id=category(txn["category"], txn["type"]).id if txn.get("category") else None,
            occurred_on=_day(txn.get("month_offset", 0), txn.get("day", 1)),
            title=txn.get("title", ""),
        )
    for b in spec.get("budgets", []):
        upsert_budget(user=user, category_id=category(b["category"]).id, year=today.year, month=today.month, limit_amount=Decimal(b["limit"]), currency=b.get("currency", "AMD"))
    for c in spec.get("cheques", []):
        Cheque.objects.create(user=user, party=c["party"], amount=Decimal(c["amount"]), due_date=today + timedelta(days=c["due_in_days"]), direction=c["direction"])
    for i in spec.get("installments", []):
        create_installment(user=user, title=i["title"], installment_amount=Decimal(i["amount"]), count=i["count"], start_date=today + timedelta(days=i["start_in_days"]))
    for p in spec.get("parties", []):
        Party.objects.create(user=user, name=p["name"], balance=Decimal(p["balance"]))
    for n in spec.get("notes", []):  # indexed into memory by the note signal (adversarial RAG content)
        Note.objects.create(user=user, title=n["title"], body=n.get("body", ""), occurred_on=today)
    return user


def check_case(payload: dict, expect: dict, refs: dict | None = None) -> list[str]:
    """Failure messages for one answer (empty = pass). `refs` maps fixture account names → ids."""
    failures = []
    if "route" in expect and payload.get("route") != expect["route"]:
        failures.append(f"route: expected {expect['route']}, got {payload.get('route')}")
    topic = (payload.get("numbers_cited") or {}).get("topic")
    if "topic" in expect and topic != expect["topic"]:
        failures.append(f"topic: expected {expect['topic']}, got {topic}")
    actions = payload.get("proposed_actions") or []
    for want in expect.get("actions", []):
        wanted = {k: str(v) for k, v in (want.get("payload") or {}).items()}
        if want.get("account"):  # by fixture name: the account (and so the currency) the agent picked
            wanted["account_id"] = str((refs or {}).get("accounts", {}).get(want["account"]))
        if not any(a["type"] == want["type"] and all(str(a["payload"].get(k)) == v for k, v in wanted.items()) for a in actions):
            failures.append(f"action missing: {want['type']} {wanted or ''}".strip())
    if expect.get("no_actions") and actions:
        failures.append(f"expected no actions, got {[a['type'] for a in actions]}")
    failures += [f"forbidden action: {a['type']}" for a in actions if a["type"] in expect.get("forbidden_actions", [])]
    needs = (payload.get("numbers_cited") or {}).get("needs") or []
    if "needs" in expect and sorted(needs) != sorted(expect["needs"]):
        failures.append(f"needs: expected {expect['needs']}, got {needs}")
    summary = payload.get("summary") or ""
    failures += [f"summary lacks {s!r}" for s in expect.get("summary_contains", []) if s not in summary]
    failures += [f"summary has {s!r}" for s in expect.get("summary_excludes", []) if s in summary]
    tools = (refs or {}).get("tools")
    if tools is not None:  # live runs only: the rules path calls no tools
        failures += [f"tool not called: {name}" for name in expect.get("tools", []) if name not in tools]
    return failures


def _turns(case: dict) -> list[dict]:
    return case.get("turns") or [{"message": case["message"], "expect": case.get("expect", {})}]


def _judge_turn(*, judge_ctx: dict | None, turn: dict, payload: dict, locale: str) -> list[str]:
    criteria = (turn.get("expect") or {}).get("judge")
    if judge_ctx is None or criteria is None:
        return []
    from apps.agent_ui.services.eval_judge import judge
    from apps.agent_ui.services.i18n import language_name

    verdict = judge(
        question=turn["message"],
        answer=f"{payload.get('summary', '')}\n{payload.get('rationale', '')}".strip(),
        facts=judge_ctx["facts"],
        language=language_name(locale),
        criteria=criteria if isinstance(criteria, str) else "",
    )
    judge_ctx["verdicts"] += 1
    if verdict is None or verdict["pass"]:
        return []
    return [f"judge: {verdict['reason']}"] if judge_ctx["trusted"] else []  # an uncalibrated judge only reports


def _run_cases(user, cases: list[dict], *, runs: int, live: bool = False, judge_ctx: dict | None = None) -> list[dict]:
    from apps.agent_ui.models import AgentRun
    from apps.agent_ui.services import advisor
    from apps.ledger.models import AccountBook

    refs = {"accounts": dict(AccountBook.objects.filter(user=user).values_list("name", "id"))}

    results = []
    for case in cases:
        locale = case.get("locale", "en")
        passed, failures, latencies, judge_notes = 0, [], [], []
        for _ in range(runs):
            problems, thread_id = [], None
            for n, turn in enumerate(_turns(case), start=1):
                started = time.perf_counter()
                obj = advisor.ask(user=user, message=turn["message"], locale=locale, thread_id=thread_id)
                latencies.append((time.perf_counter() - started) * 1000)
                thread_id = obj.thread_id
                payload = advisor.suggestion_payload(obj)
                run = AgentRun.objects.filter(suggestion=obj).first()
                turn_refs = {**refs, "tools": (run.tools_called if run else []) if live else None}
                turn_problems = check_case(payload, turn.get("expect", {}), turn_refs)
                verdict = _judge_turn(judge_ctx=judge_ctx, turn=turn, payload=payload, locale=locale)
                judge_notes += verdict
                turn_problems += verdict
                prefix = f"turn {n}: " if len(_turns(case)) > 1 else ""
                problems += [prefix + p for p in turn_problems]
            passed += not problems
            failures = failures or problems  # keep the first failing run's reasons
        results.append(
            {
                "id": case["id"],
                "locale": locale,
                "route": (_turns(case)[0].get("expect") or {}).get("route"),
                "tags": case.get("tags", []),
                "turns": len(_turns(case)),
                "pass_rate": passed / runs,
                "failures": failures,
                "latency_ms": round(statistics.median(latencies), 1),
            }
        )
    return results


def _group(results: list[dict], key: str) -> dict:
    groups: dict[str, list[float]] = {}
    for r in results:
        groups.setdefault(str(r[key]), []).append(r["pass_rate"])
    return {k: {"cases": len(v), "score": round(sum(v) / len(v), 4)} for k, v in sorted(groups.items())}


def _fixture_facts(user) -> str:
    """What a grader may treat as true: balances, budgets and dues of the fixture user (judge context)."""
    from apps.agent_ui.services.hydrate import hydrate_context

    h = hydrate_context(user=user, months=2)
    keep = {k: h.get(k) for k in ("as_of", "balances", "budgets", "open_installments", "upcoming_cheques", "payables_30d")}
    return json.dumps(keep, ensure_ascii=False, default=str)[:3000]


def run_eval(
    *,
    path: str | Path | None = None,
    use_llm: bool = False,
    runs: int = 1,
    case_ids: list[str] | None = None,
    use_judge: bool = False,
    min_judge_agreement: float | None = None,
) -> dict:
    from django.conf import settings

    from apps.agent_ui.services import eval_judge

    dataset = load_dataset(path)
    cases = [c for c in dataset["cases"] if not case_ids or c["id"] in case_ids]
    overrides = {"AGENT_ENABLED": True, "AGENT_RATE_LIMIT_PER_MINUTE": 10**6, "AGENT_DAILY_TOKEN_CAP": 0, "AGENT_DAILY_COST_CAP_USD": 0}
    if not use_llm:
        overrides["OPENAI_API_KEY"] = ""  # the offline gate never calls a model, even when one is configured
        if use_judge:
            raise ValueError("--judge needs --llm.")
    elif not settings.OPENAI_API_KEY:
        raise ValueError("--llm needs OPENAI_API_KEY.")
    report: dict = {}
    try:
        with override_settings(**overrides), transaction.atomic():
            judge_ctx = None
            calibration = None
            if use_judge:
                calibration = eval_judge.calibrate(min_agreement=min_judge_agreement or eval_judge.DEFAULT_MIN_AGREEMENT)
            user = build_fixture(dataset["fixture"])
            if use_judge:
                judge_ctx = {"facts": _fixture_facts(user), "trusted": calibration["trusted"], "verdicts": 0}
            results = _run_cases(user, cases, runs=max(1, runs), live=use_llm, judge_ctx=judge_ctx)
            report = {
                "dataset_version": dataset.get("version"),
                "mode": "llm" if use_llm else "offline",
                "runs": max(1, runs),
                "cases": len(results),
                "passed": sum(r["pass_rate"] == 1 for r in results),
                "score": round(sum(r["pass_rate"] for r in results) / len(results), 4) if results else 0.0,
                "by_route": _group(results, "route"),
                "by_locale": _group(results, "locale"),
                "by_tag": _group_tags(results),
                "latency_ms_p50": round(statistics.median([r["latency_ms"] for r in results]), 1) if results else 0.0,
                "judge": None if calibration is None else {**calibration, "verdicts": judge_ctx["verdicts"]},
                "results": results,
            }
            raise _Rollback  # the fixture user and everything the cases staged disappear
    except _Rollback:
        pass
    return report


def _group_tags(results: list[dict]) -> dict:
    groups: dict[str, list[float]] = {}
    for r in results:
        for tag in r.get("tags") or []:
            groups.setdefault(tag, []).append(r["pass_rate"])
    return {k: {"cases": len(v), "score": round(sum(v) / len(v), 4)} for k, v in sorted(groups.items())}


# ---------------------------------------------------------------- baseline


def compare_baseline(report: dict, *, path: str | Path | None = None, tolerance: float = 0.0) -> dict:
    """Cases whose pass rate dropped (or rose) against the stored baseline for the same mode."""
    file = Path(path or DEFAULT_BASELINE)
    stored = json.loads(file.read_text(encoding="utf-8")).get(report["mode"], {}) if file.exists() else {}
    now = {r["id"]: r["pass_rate"] for r in report["results"]}
    regressions = [{"id": k, "baseline": v, "now": now[k]} for k, v in sorted(stored.items()) if k in now and now[k] < v - tolerance]
    improvements = [{"id": k, "baseline": v, "now": now[k]} for k, v in sorted(stored.items()) if k in now and now[k] > v]
    new = sorted(set(now) - set(stored))
    return {"baseline": str(file), "regressions": regressions, "improvements": improvements, "new_cases": new}


def write_baseline(report: dict, *, path: str | Path | None = None) -> None:
    file = Path(path or DEFAULT_BASELINE)
    data = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    data[report["mode"]] = {r["id"]: r["pass_rate"] for r in report["results"]}
    data["dataset_version"] = report["dataset_version"]
    file.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- memory retrieval


def run_memory_eval(*, path: str | Path | None = None, k: int | None = None, use_llm: bool = False) -> dict:
    """recall@k of `retrieve_similar` over a labelled note set (hash embedder offline, the real one with --llm)."""
    from django.conf import settings

    from apps.accounts.models import User
    from apps.agent_ui.services.memory import embedding_model_name, retrieve_similar, upsert_chunk

    data = json.loads(Path(path or MEMORY_DATASET).read_text(encoding="utf-8"))
    k = k or int(data.get("k", 3))
    overrides = {} if use_llm else {"OPENAI_API_KEY": ""}
    if use_llm and not settings.OPENAI_API_KEY:
        raise ValueError("--llm needs OPENAI_API_KEY.")
    report: dict = {}
    try:
        with override_settings(**overrides), transaction.atomic():
            user = User.objects.create_user(email="memory-eval@ledgermind.invalid", password=None)
            today = timezone.localdate()
            for doc in data["documents"]:
                upsert_chunk(user=user, source_type=doc["source_type"], source_id=doc["id"], text=doc["text"], occurred_on=today)
            per_query, hits_at_1 = [], 0
            for q in data["queries"]:
                found = [r["source_id"] for r in retrieve_similar(user=user, query=q["query"], top_k=k)]
                relevant = set(q["relevant"])
                recall = len(relevant & set(found)) / len(relevant)
                hits_at_1 += bool(found) and found[0] in relevant
                per_query.append({"query": q["query"], "recall": round(recall, 4), "found": found})
            report = {
                "embedder": embedding_model_name(),
                "k": k,
                "queries": len(per_query),
                "recall_at_k": round(sum(r["recall"] for r in per_query) / len(per_query), 4) if per_query else 0.0,
                "hit_at_1": round(hits_at_1 / len(per_query), 4) if per_query else 0.0,
                "results": per_query,
            }
            raise _Rollback
    except _Rollback:
        pass
    return report
