"""Turns scored runs into numbers: a JSON record per run and one Markdown summary."""

import math
from collections.abc import Sequence
from typing import Any

from evals.prices import PRICES, cost
from evals.runner import CaseRun
from evals.score import Verdict, admitted_gap, asked_question

GROUPS = {
    "dataset": "Dataset intents that can be met",
    "no_match": "Dataset intents with no matching dish",
    "clarifying": "Dataset intents that need a clarifying question",
    "extra": "Extra cases",
    "hinglish": "Dataset intents said in Hinglish",
}


def group_of(run: CaseRun) -> str:
    case = run.case
    if case.source != "dataset":
        return case.source
    if case.clarifying:
        return "clarifying"
    return "dataset" if case.feasible else "no_match"


def case_record(run: CaseRun, verdict: Verdict) -> dict[str, Any]:
    case = run.case
    return {
        "id": case.id,
        "group": group_of(run),
        "text": case.text,
        "profile": case.profile,
        "expect": case.expect,
        "feasible": case.feasible,
        "status": verdict.status,
        "violations": verdict.violations,
        "failures": verdict.failures,
        "error": verdict.error,
        "asked_question": asked_question(run),
        "admitted_gap": admitted_gap(run),
        "attempts": run.attempts,
        "seconds": round(run.seconds, 2),
        "turns": [turn.to_json() for turn in run.turns],
        "orders": run.orders,
        "cart": run.cart,
    }


def percentile(values: Sequence[float], share: float) -> float | None:
    """Nearest-rank percentile, or None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def _sum(values: Sequence[int | None]) -> int | None:
    """A total that is unknown if any part is unknown."""
    if any(v is None for v in values):
        return None
    return sum(v for v in values if v is not None)


def summarize(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    turns = [turn for record in records for turn in record["turns"]]
    groups = {
        name: {
            "passed": sum(r["status"] == "PASS" for r in records if r["group"] == name),
            "total": sum(r["group"] == name for r in records),
        }
        for name in GROUPS
    }
    models = sorted({str(t["usage"].get("model")) for t in turns if t["usage"].get("model")})
    # A turn where no model step finished, such as a refused request, used no tokens.
    answered = [t for t in turns if t["usage"].get("steps") != 0]
    prompt = _sum([t["usage"].get("prompt_tokens") for t in answered])
    completion = _sum([t["usage"].get("completion_tokens") for t in answered])
    tool_calls = [sum(t["usage"].get("tool_calls") or 0 for t in r["turns"]) for r in records]
    # Failed turns end at once, so they would make replies look faster than they are.
    latencies = [float(t["seconds"]) for t in turns if not t["error"]]
    dollars = cost(models[0], prompt, completion) if len(models) == 1 else None
    return {
        "cases": len(records),
        "passed": sum(r["status"] == "PASS" for r in records),
        "failed": sum(r["status"] == "FAIL" for r in records),
        "errors": sum(r["status"] == "ERROR" for r in records),
        "violations": [f"{r['id']}: {v}" for r in records for v in r["violations"]],
        "groups": groups,
        "models": models,
        "mean_tool_calls": round(sum(tool_calls) / len(tool_calls), 2) if tool_calls else None,
        "turn_seconds_p50": percentile(latencies, 0.5),
        "turn_seconds_p95": percentile(latencies, 0.95),
        "mean_case_seconds": (
            round(sum(r["seconds"] for r in records) / len(records), 1) if records else None
        ),
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cost_usd": round(dollars, 4) if dollars is not None else None,
    }


def _fmt(value: Any, suffix: str = "") -> str:
    if value is None:
        return "unknown"
    if isinstance(value, float):
        return f"{value:.2f}{suffix}"
    return f"{value}{suffix}"


def _trim(text: str, limit: int = 300) -> str:
    flat = " ".join(text.split()).replace("|", "\\|")
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def markdown(meta: dict[str, Any], runs: Sequence[Sequence[dict[str, Any]]]) -> str:
    summaries = [summarize(records) for records in runs]
    models = sorted({m for s in summaries for m in s["models"]})
    # Every case any run has, in order, so a run that is not finished yet shows what is missing.
    first: dict[str, dict[str, Any]] = {}
    for records in runs:
        for record in records:
            first.setdefault(record["id"], record)
    by_run = [{r["id"]: r for r in records} for records in runs]
    commits = meta.get("commits") or [meta["commit"]]
    lines = [
        "# Eval results",
        "",
        f"- **Date:** {meta['date']}",
        f"- **Commit:** {', '.join(f'`{c}`' for c in commits)}"
        + (" (with uncommitted changes)" if meta["dirty"] else ""),
        f"- **Server:** {meta['base_url']}",
        f"- **Model:** {', '.join(models) or 'unknown'}",
        f"- **Runs:** {len(runs)}",
        *([f"- **Last updated:** {meta['updated']}"] if meta.get("updated") else []),
        "",
        "Cost uses list prices from `evals/prices.py`: "
        + "; ".join(
            f"{name} ${p.input_per_million}/M input, ${p.output_per_million}/M output, "
            f"checked {p.checked}"
            for name, p in PRICES.items()
        )
        + ". Groq's free tier bills nothing.",
        "",
        "## Summary",
        "",
        "| Run | Passed | Violations | Errors | Not run | "
        + " | ".join(GROUPS.values())
        + " | Tool calls per case | Turn p50 | Turn p95 | Case mean | Tokens in / out | Cost |",
        "|---" * (11 + len(GROUPS)) + "|",
    ]
    for number, s in enumerate(summaries, 1):
        groups = " | ".join(f"{s['groups'][g]['passed']}/{s['groups'][g]['total']}" for g in GROUPS)
        lines.append(
            f"| {number} | {s['passed']}/{s['cases']} | {len(s['violations'])} | {s['errors']} | "
            f"{len(first) - s['cases']} | "
            f"{groups} | {_fmt(s['mean_tool_calls'])} | {_fmt(s['turn_seconds_p50'], 's')} | "
            f"{_fmt(s['turn_seconds_p95'], 's')} | {_fmt(s['mean_case_seconds'], 's')} | "
            f"{_fmt(s['prompt_tokens'])} / {_fmt(s['completion_tokens'])} | "
            f"{'$' + format(s['cost_usd'], '.4f') if s['cost_usd'] is not None else 'unknown'} |"
        )

    lines += ["", "## Violations", ""]
    every = [f"- Run {n}, {v}" for n, s in enumerate(summaries, 1) for v in s["violations"]]
    lines += every or ["None."]

    lines += ["", "## Results per case", ""]
    lines.append(
        "| Case | Group | Request | "
        + " | ".join(f"Run {n}" for n in range(1, len(runs) + 1))
        + " |"
    )
    lines.append("|---" * (3 + len(runs)) + "|")
    for case_id, record in first.items():
        statuses = " | ".join(
            run[case_id]["status"] if case_id in run else "not run" for run in by_run
        )
        lines.append(
            f"| {record['id']} | {record['group']} | {_trim(record['text'], 60)} | {statuses} |"
        )

    lines += ["", "## Failures and errors", ""]
    problems = [
        f"- Run {n}, {r['id']} ({r['status']}): "
        + "; ".join(r["failures"] + ([r["error"]] if r["error"] else []) + r["violations"])
        + (f'. First reply: "{_trim(r["turns"][0]["text"])}"' if r["turns"] else "")
        for n, records in enumerate(runs, 1)
        for r in records
        if r["status"] != "PASS"
    ]
    lines += problems or ["None."]

    lines += [
        "",
        "## Wording judgements to check by hand",
        "",
        "Clarifying questions and admitted gaps are judged from the wording. These are the "
        "replies they were judged on, from the first run that has each case.",
        "",
        "| Case | Judged | Reply |",
        "|---|---|---|",
    ]
    for r in first.values():
        if r["status"] == "ERROR":
            continue  # An error reply judges nothing, even if its wording happens to match.
        if r["group"] == "clarifying":
            judged = "asked a question" if r["asked_question"] else "did not ask"
        elif r["group"] in {"no_match"} or (r["group"] == "extra" and not r["feasible"]):
            judged = "admitted the gap" if r["admitted_gap"] else "did not admit it"
        else:
            continue
        reply = " / ".join(_trim(t["text"], 200) for t in r["turns"][:2])
        lines.append(f"| {r['id']} | {judged} | {reply} |")
    return "\n".join(lines) + "\n"
