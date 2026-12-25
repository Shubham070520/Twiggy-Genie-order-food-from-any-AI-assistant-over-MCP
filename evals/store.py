"""Saved results, so an eval can be finished over several days on a free tier.

A results folder holds run-1.json, run-2.json and so on, plus summary.md. Resuming a folder runs
only the cases each run has not finished: those missing, and those that ended in an error. Each
case keeps the commit and time it ran at, so a mix of commits is visible in the report. Finished
cases are scored again with the current rules, so that one report never mixes two sets of rules.
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evals.cases import Case
from evals.client import ToolUse, Turn
from evals.report import case_record, markdown, summarize
from evals.runner import CaseRun
from evals.score import score

Record = dict[str, Any]


def load(folder: Path) -> tuple[dict[str, Any], list[list[Record]]]:
    files = sorted(folder.glob("run-*.json"), key=lambda f: int(f.stem.split("-")[1]))
    if not files:
        raise SystemExit(f"no saved runs in {folder}")
    bodies = [json.loads(f.read_text(encoding="utf-8")) for f in files]
    return dict(bodies[0]["meta"]), [list(body["cases"]) for body in bodies]


def rescore(cases: Sequence[Case], records: Sequence[Record]) -> list[Record]:
    """Finished records judged by the current rules, from the conversation they saved."""
    known = {c.id: c for c in cases}
    result: list[Record] = []
    for record in records:
        if record["status"] == "ERROR" or record["id"] not in known:
            result.append(record)
            continue
        run = CaseRun(
            known[record["id"]],
            cart=record["cart"],
            orders=record["orders"],
            attempts=record["attempts"],
            seconds=record["seconds"],
        )
        waiting = False
        for saved in record["turns"]:
            tools = [ToolUse(**tool) for tool in saved["tools"]]
            turn = Turn(**{**saved, "tools": tools})
            turn.after_preview = waiting and turn.user == run.case.yes
            waiting = turn.awaiting_confirmation
            run.turns.append(turn)
        result.append(record | case_record(run, score(run)))
    return result


def pending(cases: Sequence[Case], records: Sequence[Record]) -> list[Case]:
    """Cases this run still needs: never run, or ended in an error."""
    finished = {r["id"] for r in records if r["status"] != "ERROR"}
    return [c for c in cases if c.id not in finished]


def merge(order: Sequence[str], old: Sequence[Record], new: Sequence[Record]) -> list[Record]:
    """Old records with new ones in their place, in the cases' own order."""
    by_id = {r["id"]: r for r in old} | {r["id"]: r for r in new}
    rank = {case_id: index for index, case_id in enumerate(order)}
    return sorted(by_id.values(), key=lambda r: rank.get(r["id"], len(rank)))


def save(folder: Path, meta: dict[str, Any], runs: Sequence[Sequence[Record]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    commits = sorted({str(r.get("commit")) for records in runs for r in records if r.get("commit")})
    meta = {**meta, "commits": commits}
    for number, records in enumerate(runs, 1):
        body = {"meta": meta, "summary": summarize(records), "cases": list(records)}
        (folder / f"run-{number}.json").write_text(
            json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    (folder / "summary.md").write_text(markdown(meta, runs), encoding="utf-8", newline="\n")
