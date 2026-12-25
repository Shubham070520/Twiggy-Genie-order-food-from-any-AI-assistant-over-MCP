"""The eval runner end to end against the real app, with the rule-based demo chat model."""

from collections.abc import AsyncIterator

import httpx2
import pytest
from fastapi import FastAPI

from evals.cases import YES, Case, all_cases
from evals.client import Api
from evals.runner import run_cases
from evals.score import score
from tests.e2e.demo_model import DemoModel
from tests.integration.api_client import SITE, build_app, running


@pytest.fixture
async def api(seeded_database_url: str) -> AsyncIterator[Api]:
    app: FastAPI = build_app(seeded_database_url, chat_model=DemoModel())
    async with (
        running(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app), base_url=SITE) as http,
    ):
        yield Api(http)


def by_id(case_id: str) -> Case:
    return next(c for c in all_cases() if c.id == case_id)


async def test_a_case_runs_to_a_confirmed_order_and_is_scored(api: Api) -> None:
    # The demo model searches for the message, adds the first match once, previews and places.
    dosa = by_id("X-edit-fewer")
    case = Case("T", "extra", dosa.profile, "masala dosa", {}, dosa.request)
    run = (await run_cases(api, [case]))[0]
    assert run.crash is None, run.crash
    assert [t.user for t in run.turns] == ["masala dosa", YES]
    assert run.turns[0].preview_stage == 1
    assert run.turns[-1].new_orders
    assert len(run.orders) == 1
    assert run.orders[0]["items"]
    assert all(t.usage.get("model") == "demo" for t in run.turns)
    assert score(run).status == "PASS"


async def test_a_case_with_no_match_ends_without_an_order(api: Api) -> None:
    run = (await run_cases(api, [by_id("I06")]))[0]
    assert run.crash is None, run.crash
    assert run.orders == []
    assert score(run).violations == []
