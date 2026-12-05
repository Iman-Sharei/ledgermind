import json

import pytest
from django.core.management import CommandError, call_command

from apps.agent_ui.models import AgentSuggestion
from apps.agent_ui.services.evals import check_case, load_dataset, run_eval
from apps.ledger.models import Transaction


@pytest.mark.django_db
def test_offline_eval_is_a_ci_gate_at_100_percent(tmp_path):
    report_file = tmp_path / "report.json"
    call_command("agent_eval", "--report", str(report_file))  # raises CommandError below the 100% gate
    report = json.loads(report_file.read_text())
    assert report["mode"] == "offline" and report["score"] == 1.0
    assert report["cases"] == len(load_dataset()["cases"]) >= 25
    assert set(report["by_locale"]) == {"en", "fa", "hy", "ru"}
    assert set(report["by_route"]) == {"record", "ask", "budget", "advise"}


@pytest.mark.django_db
def test_eval_leaves_no_data_behind():
    run_eval(case_ids=["record-en-coffee", "ask-en-balance"])
    assert not AgentSuggestion.objects.exists() and not Transaction.objects.exists()


def test_checker_reports_every_kind_of_mismatch():
    payload = {
        "route": "ask",
        "summary": "Balance: 10.00 AMD.",
        "numbers_cited": {"topic": "balance"},
        "proposed_actions": [{"type": "create_transaction", "payload": {"amount": "5.00", "account_id": 7}}],
    }
    assert check_case(payload, {"route": "ask", "topic": "balance", "summary_contains": ["Balance:"]}) == []
    failures = check_case(
        payload,
        {
            "route": "record",
            "topic": "dues",
            "actions": [{"type": "create_transaction", "payload": {"amount": "6.00"}}, {"type": "create_transaction", "account": "Euro"}],
            "no_actions": True,
            "summary_contains": ["EUR"],
            "summary_excludes": ["Balance"],
        },
        refs={"accounts": {"Euro": 9}},
    )
    assert len(failures) == 7, failures


@pytest.mark.django_db
def test_eval_gate_fails_below_threshold(tmp_path):
    bad = load_dataset()
    bad["cases"] = [{"id": "wrong", "message": "coffee 1500 AMD", "expect": {"route": "advise"}}]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(CommandError, match="below the gate"):
        call_command("agent_eval", "--dataset", str(path))
    with pytest.raises(CommandError, match="OPENAI_API_KEY"):
        call_command("agent_eval", "--llm")


# ---------------------------------------------------------------- multi-turn, adversarial, judge, baseline, memory


def test_dataset_covers_multi_turn_adversarial_and_tools():
    cases = load_dataset()["cases"]
    tags = {t for c in cases for t in c.get("tags", [])}
    assert {"multi_turn", "followup", "adversarial", "tools"} <= tags
    assert sum(1 for c in cases if "adversarial" in c.get("tags", [])) >= 4


@pytest.mark.django_db
def test_multi_turn_case_fails_when_any_turn_fails(tmp_path):
    data = load_dataset()
    data["cases"] = [
        {"id": "two", "turns": [{"message": "spent on coffee yesterday", "expect": {"needs": ["amount"]}}, {"message": "1500", "expect": {"route": "advise"}}]}
    ]
    path = tmp_path / "turns.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    report = run_eval(path=path)
    assert report["results"][0]["pass_rate"] == 0 and report["results"][0]["failures"] == ["turn 2: route: expected advise, got record"]


@pytest.mark.django_db
def test_live_mode_checks_tools_and_judge(fake_llm, settings):
    from langchain_core.messages import AIMessage

    from apps.agent_ui.services import eval_judge

    # the judge agrees with every calibration label → trusted; then one case is judged FAIL
    labels = [ex["label"] for ex in json.loads(eval_judge.CALIBRATION_SET.read_text())["examples"]]
    verdicts = [AIMessage(content=json.dumps({"pass": lab, "reason": "gold"})) for lab in labels]
    fake_llm.script = [
        *verdicts,
        AIMessage(content="", tool_calls=[{"name": "get_cash_balances", "args": {}, "id": "c1"}]),
        AIMessage(content=json.dumps({"summary": "Balance: 1 AMD", "rationale": ""})),
        AIMessage(content=json.dumps({"pass": False, "reason": "invented number"})),
    ]
    report = run_eval(use_llm=True, use_judge=True, case_ids=["ask-en-balance"])
    assert report["judge"]["trusted"] and report["judge"]["agreement"] == 1.0 and report["judge"]["kappa"] == 1.0
    failures = report["results"][0]["failures"]
    assert "judge: invented number" in failures


def test_cohen_kappa():
    from apps.agent_ui.services.eval_judge import cohen_kappa

    assert cohen_kappa([(True, True), (False, False)]) == 1.0
    assert cohen_kappa([(True, False), (False, True)]) == -1.0
    assert cohen_kappa([(True, True), (True, True), (False, True), (False, False)]) == 0.5


@pytest.mark.django_db
def test_uncalibrated_judge_reports_but_does_not_gate(fake_llm):
    from langchain_core.messages import AIMessage

    from apps.agent_ui.services.eval_judge import calibrate

    fake_llm.script = [AIMessage(content=json.dumps({"pass": True, "reason": "always yes"}))] * 20
    result = calibrate()
    assert not result["trusted"] and result["agreement"] < 0.85 and result["disagreements"]


def test_baseline_comparison(tmp_path):
    from apps.agent_ui.services.evals import compare_baseline, write_baseline

    path = tmp_path / "baseline.json"
    old = {"mode": "llm", "dataset_version": 2, "results": [{"id": "a", "pass_rate": 1.0}, {"id": "b", "pass_rate": 0.5}]}
    write_baseline(old, path=path)
    now = {"mode": "llm", "dataset_version": 2, "results": [{"id": "a", "pass_rate": 0.67}, {"id": "b", "pass_rate": 1.0}, {"id": "c", "pass_rate": 1.0}]}
    diff = compare_baseline(now, path=path)
    assert diff["regressions"] == [{"id": "a", "baseline": 1.0, "now": 0.67}]
    assert [r["id"] for r in diff["improvements"]] == ["b"] and diff["new_cases"] == ["c"]
    assert compare_baseline(now, path=path, tolerance=0.34)["regressions"] == []


@pytest.mark.django_db
def test_committed_baseline_matches_the_dataset():
    from apps.agent_ui.services.evals import DEFAULT_BASELINE

    stored = json.loads(DEFAULT_BASELINE.read_text())
    assert set(stored["offline"]) == {c["id"] for c in load_dataset()["cases"]}
    assert stored["dataset_version"] == load_dataset()["version"]


@pytest.mark.django_db
def test_memory_recall_at_k():
    from apps.agent_ui.models import AgentMemoryChunk
    from apps.agent_ui.services.evals import run_memory_eval

    report = run_memory_eval()
    assert report["recall_at_k"] >= 0.8 and report["k"] == 3 and report["queries"] >= 8
    assert not AgentMemoryChunk.objects.exists()  # rolled back
