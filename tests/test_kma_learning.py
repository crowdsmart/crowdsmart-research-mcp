"""Tests for the cohort, needs and lessons tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import FakeApi, call_tool, error_text, ok, sent
from tests.kma_fixtures import DOMAINS, KMA

pytestmark = pytest.mark.anyio


async def test_list_kma_needs_passes_on_the_refusal_of_an_archived_kma(
    api: FakeApi,
):
    routes, _ = api
    detail = "This KMA is archived: restore this KMA first"
    routes["GET", f"{KMA}/v2/needs"] = httpx2.Response(409, json={"detail": detail})
    # The questions route still answers for an archived KMA.
    routes["GET", f"{KMA}/v2/questions"] = ok({"questions": [{"id": "q1"}]})

    result = await call_tool("list_kma_needs", agent_id="a1")

    # Not the questions alone: they would read as the whole list.
    assert error_text(result).endswith(f"409: {detail}")


async def test_list_kma_needs_adds_the_questions(api: FakeApi):
    routes, _ = api
    routes["GET", f"{KMA}/v2/needs"] = ok(
        {
            "needs": [{"id": "need_1", "status": "open"}],
            "wordings_waiting": 0,
            "policy": "manual",
        }
    )
    routes["GET", f"{KMA}/v2/questions"] = ok({"questions": [{"id": "q1"}]})

    result = await call_tool("list_kma_needs", agent_id="a1")

    assert result.structured_content == {
        "needs": [{"id": "need_1", "status": "open"}],
        "wordings_waiting": 0,
        "policy": "manual",
        "questions": [{"id": "q1"}],
    }


async def test_ask_kma_need_defaults_the_answer_by_date_upstream(api: FakeApi):
    routes, requests = api
    path = f"{KMA}/v2/needs/need_1/ask"
    routes["POST", path] = ok({"input": 3, "questions": [], "notified": 0})

    _ = await call_tool(
        "ask_kma_need", agent_id="a1", need_id="need_1", addressed_to=["u2"]
    )

    assert sent(requests, "POST", path) == {"addressed_to": ["u2"], "context": "none"}


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "body"),
    [
        (
            "get_kma_cohort",
            {"domain_id": "rates"},
            "GET",
            f"{DOMAINS}/rates/cohort",
            None,
        ),
        (
            "invite_to_kma_cohort",
            {"domain_id": "rates", "email": "grace@example.com", "why": "an expert"},
            "POST",
            f"{DOMAINS}/rates/cohort/invite",
            {"email": "grace@example.com", "why": "an expert"},
        ),
        (
            "remove_from_kma_cohort",
            {"domain_id": "rates", "email": "grace@example.com"},
            "POST",
            f"{DOMAINS}/rates/cohort/remove",
            {"email": "grace@example.com"},
        ),
    ],
)
async def test_kma_tools_call_their_route(
    api: FakeApi,
    tool: str,
    arguments: dict[str, object],
    method: str,
    path: str,
    body: dict[str, object] | None,
):
    routes, requests = api
    routes[method, path] = ok({"done": True})

    result = await call_tool(tool, **arguments)

    assert result.structured_content == {"done": True}
    if body is not None:
        assert sent(requests, method, path) == body


LESSONS = f"{DOMAINS}/rates/lessons"


def lesson(status: str = "hypothesis", **statement: object) -> dict[str, object]:
    """A candidate lesson as the lessons routes show it (_lesson_view).

    Its freeze could not be replayed, so the explanation is of the model as it
    stands, and says so.
    """
    explain = {
        "from": "current model",
        "realised": "hike",
        "readings_waiting": 0,
        "perspectives": [
            {
                "perspective": "inflation_outlook",
                "version": 2,
                "before_reading": 0.3,
                "forecast": 0.2,
                "readings": 4,
                "away_from_outcome": [
                    {
                        "passage": "d1#0",
                        "variable": "inflation",
                        "leaning": "falling",
                        "move": -0.08,
                    }
                ],
            }
        ],
        "freeze_not_replayed": "the freeze was made under another method version",
        "matches_freeze": False,
    }
    record = {
        "schema": "kma.lesson.v1",
        "id": "lesson_0123456789abcdef",
        "home": "rates",
        "scope": "rates",
        "kind": None,
        "cause": None,
        "effect": None,
        "measure": None,
        "rule": None,
        "check": None,
        **statement,
        "raised_from": {
            "detector": "surprise",
            "domain": "rates",
            "case_id": "c1",
            "agent": "a1",
            "realised": "hike",
            "forecast": {"hike": 0.2, "hold": 0.7, "cut": 0.1},
            "frozen_seq": 9,
            "resolution_seq": 12,
            "surprisal_bits": 2.321928,
            "explain": explain,
        },
    }
    return {
        "id": "lesson_0123456789abcdef",
        "record": record,
        "record_seq": 1,
        "status": status,
        "indexed": False,
        "events": [{"action": "lesson_open", "by": "user-1", "seq": 13}],
        "tests": [],
        "case": {
            "case_id": "c1",
            "title": "October",
            "question": "Hike, hold or cut?",
            "resolution": {"state": "hike", "date": "2026-10-28"},
        },
        "passages": {"d1#0": {"text": "Prices fell.", "date": "2026-10-20"}},
        "quotes": {"d1#0|inflation": "Prices fell"},
    }


async def test_list_kma_lessons_returns_each_lesson_with_its_explanation(
    api: FakeApi,
):
    routes, _ = api
    listed = {
        "domain": "rates",
        "lessons": [lesson()],
        "names": {"a1": "Rates KMA"},
        "switches": {"a1": True, "a2": False},
    }
    routes["GET", LESSONS] = ok(listed)

    result = await call_tool("list_kma_lessons", domain_id="rates")

    assert result.structured_content == listed


async def test_state_kma_lesson_sends_only_the_parts_given(api: FakeApi):
    routes, requests = api
    path = f"{LESSONS}/lesson_0123456789abcdef/revise"
    cause = "The explainer was read as news of the meeting."
    stated = lesson(cause=cause, kind="process")
    routes["POST", path] = ok(stated)

    result = await call_tool(
        "state_kma_lesson",
        domain_id="rates",
        lesson_id="lesson_0123456789abcdef",
        reason="The owner read the quoted passage.",
        cause=cause,
        kind="process",
    )

    assert sent(requests, "POST", path) == {
        "reason": "The owner read the quoted passage.",
        "cause": cause,
        "kind": "process",
    }
    assert result.structured_content == stated


async def test_state_kma_lesson_needs_a_part_to_state(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "state_kma_lesson",
        domain_id="rates",
        lesson_id="lesson_0123456789abcdef",
        reason="r",
    )

    assert "at least one part" in error_text(result)
    assert requests == []


async def test_withdraw_kma_lesson_sends_the_reason(api: FakeApi):
    routes, requests = api
    path = f"{LESSONS}/lesson_0123456789abcdef/withdraw"
    routes["POST", path] = ok(lesson(status="withdrawn"))

    result = await call_tool(
        "withdraw_kma_lesson",
        domain_id="rates",
        lesson_id="lesson_0123456789abcdef",
        reason="The outcome was corrected.",
    )

    assert sent(requests, "POST", path) == {"reason": "The outcome was corrected."}
    assert result.structured_content is not None
    assert result.structured_content["status"] == "withdrawn"


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "status", "detail"),
    [
        (
            "list_kma_lessons",
            {"domain_id": "rates"},
            "GET",
            LESSONS,
            403,
            "Lessons hold forecasts: the domain's owner's and its KMAs' owners' only",
        ),
        (
            "state_kma_lesson",
            {"domain_id": "rates", "lesson_id": "l1", "reason": "r", "cause": "c"},
            "POST",
            f"{LESSONS}/l1/revise",
            409,
            "the lesson is withdrawn",
        ),
        (
            "withdraw_kma_lesson",
            {"domain_id": "rates", "lesson_id": "l1", "reason": "r"},
            "POST",
            f"{LESSONS}/l1/withdraw",
            403,
            "Only the domain's owner or the owner of the KMA the lesson was raised "
            + "from states or withdraws it",
        ),
    ],
)
async def test_a_lesson_tool_passes_on_crowdsmarts_refusal(
    api: FakeApi,
    tool: str,
    arguments: dict[str, object],
    method: str,
    path: str,
    status: int,
    detail: str,
):
    routes, _ = api
    routes[method, path] = httpx2.Response(status, json={"detail": detail})

    result = await call_tool(tool, **arguments)

    assert error_text(result).endswith(f"CrowdSmart API error {status}: {detail}")
