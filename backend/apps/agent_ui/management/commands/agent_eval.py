"""
`python manage.py agent_eval [--llm [--judge]] [--runs 3] [--min-score 0.95] [--report out.json] [--case ID ...]
                             [--baseline PATH | --no-baseline] [--update-baseline] [--min-recall 0.8]`
"""

import json
import logging

from django.core.management.base import BaseCommand, CommandError

from apps.agent_ui.services.evals import DEFAULT_BASELINE, DEFAULT_DATASET, compare_baseline, run_eval, run_memory_eval, write_baseline


class Command(BaseCommand):
    help = "Score the agent on the versioned eval dataset (offline rules path by default; --llm for the live model)."

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
        parser.add_argument("--llm", action="store_true", help="use the configured chat model (needs OPENAI_API_KEY)")
        parser.add_argument("--judge", action="store_true", help="with --llm: calibrate the LLM judge, then grade cases that ask for it")
        parser.add_argument("--min-judge-agreement", type=float, default=None, help="judge gates only at or above this agreement (0.85)")
        parser.add_argument("--runs", type=int, default=1, help="runs per case; the case score is its pass rate")
        parser.add_argument("--min-score", type=float, default=None, help="gate: exit 1 below this (default 1.0 offline, 0.9 --llm)")
        parser.add_argument("--report", default="", help="write the full JSON report here")
        parser.add_argument("--case", action="append", default=[], help="run only these case ids")
        parser.add_argument("--baseline", default=str(DEFAULT_BASELINE), help="compare pass rates with this baseline file")
        parser.add_argument("--no-baseline", action="store_true", help="skip the baseline comparison")
        parser.add_argument("--update-baseline", action="store_true", help="store this run's pass rates as the new baseline")
        parser.add_argument("--allow-regressions", action="store_true", help="report baseline regressions without failing")
        parser.add_argument("--min-recall", type=float, default=0.8, help="gate on memory recall@k (0 = report only)")

    def handle(self, *args, **opts):
        logging.getLogger("apps.agent_ui.runs").setLevel(logging.WARNING)  # one line per case is enough here
        try:
            report = run_eval(
                path=opts["dataset"],
                use_llm=opts["llm"],
                runs=opts["runs"],
                case_ids=opts["case"] or None,
                use_judge=opts["judge"],
                min_judge_agreement=opts["min_judge_agreement"],
            )
            memory = None if opts["case"] else run_memory_eval(use_llm=opts["llm"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        for r in report["results"]:
            mark = self.style.SUCCESS("✔") if r["pass_rate"] == 1 else self.style.ERROR("✘")
            line = f"{mark} {r['id']:<36} {r['pass_rate']:.0%}  {r['latency_ms']:>7.1f} ms"
            self.stdout.write(line + ("" if r["pass_rate"] == 1 else "  " + "; ".join(r["failures"])))
        self.stdout.write(
            f"\n{report['mode']}: {report['passed']}/{report['cases']} cases, score {report['score']:.2%}, "
            f"p50 {report['latency_ms_p50']} ms · by route {json.dumps({k: v['score'] for k, v in report['by_route'].items()})}"
            f" · by tag {json.dumps({k: v['score'] for k, v in report['by_tag'].items()})}"
        )
        if report["judge"]:
            j = report["judge"]
            state = "trusted" if j["trusted"] else "NOT trusted (reported only)"
            self.stdout.write(f"judge: agreement {j['agreement']:.0%}, kappa {j['kappa']} on {j['examples']} labelled answers → {state}")
        if memory:
            report["memory"] = memory
            self.stdout.write(f"memory ({memory['embedder']}): recall@{memory['k']} {memory['recall_at_k']:.2%}, hit@1 {memory['hit_at_1']:.2%}")
        if not opts["no_baseline"] and not opts["case"]:
            report["baseline"] = compare_baseline(report, path=opts["baseline"])
            for r in report["baseline"]["regressions"]:
                self.stdout.write(self.style.ERROR(f"regression: {r['id']} {r['baseline']:.0%} → {r['now']:.0%}"))
            if opts["update_baseline"]:
                write_baseline(report, path=opts["baseline"])
                self.stdout.write(f"baseline updated: {opts['baseline']}")
        if opts["report"]:
            with open(opts["report"], "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        gate = opts["min_score"] if opts["min_score"] is not None else (0.9 if opts["llm"] else 1.0)
        if report["score"] < gate:
            raise CommandError(f"Agent eval score {report['score']:.2%} is below the gate {gate:.0%}.")
        if memory and opts["min_recall"] and memory["recall_at_k"] < opts["min_recall"]:
            raise CommandError(f"Memory recall@{memory['k']} {memory['recall_at_k']:.2%} is below the gate {opts['min_recall']:.0%}.")
        regressions = (report.get("baseline") or {}).get("regressions") or []
        if regressions and not opts["allow_regressions"] and not opts["update_baseline"]:
            raise CommandError(f"{len(regressions)} case(s) regressed against the baseline.")
