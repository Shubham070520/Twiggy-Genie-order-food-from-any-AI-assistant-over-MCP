"""Runs the evals end to end against a running server.

    uv run python -m evals --base-url http://localhost:3000 --repeat 3

The server needs GROQ_API_KEY and LLM_MODEL, since every case talks to Genie. Results go to
evals/results/<date>-<commit>/: one JSON file per run and summary.md. The exit status is 1 if
any run has a constraint violation.
"""

import argparse
import asyncio
import io
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2

from evals.cases import Case, all_cases
from evals.client import Api
from evals.report import case_record, summarize
from evals.runner import CaseRun, run_cases
from evals.score import score
from evals.store import Record, load, merge, pending, rescore, save

RESULTS = Path(__file__).resolve().parent / "results"


def _git(*args: str) -> str:
    try:
        done = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parents[1],
        )
    except (OSError, subprocess.CalledProcessError):
        return ""
    return done.stdout.strip()


def select(cases: list[Case], wanted: str) -> list[Case]:
    if wanted == "all":
        return cases
    if wanted in {"dataset", "extra", "hinglish"}:
        return [c for c in cases if c.source == wanted]
    ids = {part.strip() for part in wanted.split(",") if part.strip()}
    unknown = ids - {c.id for c in cases}
    if unknown:
        raise SystemExit(f"unknown cases: {', '.join(sorted(unknown))}")
    return [c for c in cases if c.id in ids]


def _progress(run: CaseRun) -> None:
    verdict = score(run)
    detail = "; ".join(
        verdict.violations + verdict.failures + ([verdict.error] if verdict.error else [])
    )
    print(f"{verdict.status:<9} {run.case.id:<22} {run.seconds:6.1f}s  {detail}", flush=True)


async def _run(
    args: argparse.Namespace,
    cases: list[Case],
    folder: Path,
    meta: dict[str, Any],
    old_runs: list[list[Record]],
    commit: str,
) -> list[list[Record]]:
    order = [c.id for c in all_cases()]
    runs: list[list[Record]] = []
    repeat = max(args.repeat, len(old_runs))
    async with httpx2.AsyncClient(base_url=args.base_url, timeout=300) as http:
        api = Api(http)
        for number in range(1, repeat + 1):
            old = old_runs[number - 1] if number <= len(old_runs) else []
            todo = pending(cases, old)
            print(f"\nRun {number} of {repeat}: {len(todo)} cases to run", flush=True)
            done = await run_cases(
                api,
                todo,
                args.pause,
                args.retries,
                args.retry_wait,
                progress=_progress,
                stop_after=args.stop_after,
            )
            ran_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
            new = [
                case_record(run, score(run)) | {"commit": commit, "ran_at": ran_at} for run in done
            ]
            runs.append(merge(order, old, new))
            save(folder, meta, runs + old_runs[number:])  # Progress survives an interruption.
            if len(done) < len(todo):
                print("Stopped: the model provider kept refusing. Resume later.", flush=True)
                runs += old_runs[number:]
                break
    return runs


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m evals")
    parser.add_argument(
        "--base-url", default=os.environ.get("TWIGGY_BASE_URL", "http://localhost:3000")
    )
    parser.add_argument(
        "--cases",
        default="all",
        help="all, dataset, extra, hinglish, or ids like I01,H08",
    )
    parser.add_argument("--repeat", type=int, default=1, help="how many times to run each case")
    parser.add_argument(
        "--pause", type=float, default=0, help="seconds between cases, to stay under rate limits"
    )
    parser.add_argument("--retries", type=int, default=2, help="reruns after a provider error")
    parser.add_argument("--retry-wait", type=float, default=60)
    parser.add_argument(
        "--stop-after",
        type=int,
        default=3,
        help="stop after this many cases in a row end in a provider error (0 never stops)",
    )
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument(
        "--resume", type=Path, help="a results folder: run only its missing and errored cases"
    )
    args = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # ₹ on a Windows console
    args.base_url = args.base_url.rstrip("/")
    cases = select(all_cases(), args.cases)

    commit = _git("rev-parse", "--short", "HEAD") or os.environ.get("GIT_COMMIT", "unknown")
    started = datetime.now(UTC)
    now = started.strftime("%Y-%m-%d %H:%M UTC")
    dirty = bool(_git("status", "--porcelain"))
    if args.resume:
        folder = args.resume
        meta, old_runs = load(folder)
        old_runs = [rescore(all_cases(), records) for records in old_runs]
        meta |= {"updated": now, "dirty": meta.get("dirty", False) or dirty}
    else:
        folder = args.out / f"{started.strftime('%Y-%m-%d-%H%M')}-{commit}"
        meta = {"date": now, "commit": commit, "dirty": dirty, "base_url": args.base_url}
        old_runs = []
    meta["cases"] = args.cases
    runs = asyncio.run(_run(args, cases, folder, meta, old_runs, commit))

    summaries = [summarize(records) for records in runs]
    for number, s in enumerate(summaries, 1):
        print(
            f"\nRun {number}: {s['passed']}/{s['cases']} passed, {len(s['violations'])} "
            f"violations, {s['errors']} errors"
        )
    print(f"Results: {folder}")
    sys.exit(1 if any(s["violations"] for s in summaries) else 0)


if __name__ == "__main__":
    main()
