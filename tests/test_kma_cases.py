"""Tests for the tools that work a domain's cases, through an MCP client and a fake API."""

import json

import httpx2
import pytest

from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent
from tests.kma_fixtures import ASSUMPTION, DOMAINS

pytestmark = pytest.mark.anyio


async def test_set_kma_case_profile_returns_the_case(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/fda/cases/c1/profile"
    case = {
        "case_id": "c1",
        "title": "Orforglipron",
        "question": "Approved by 15 April?",
        "as_of": "2026-03-31",
        "profile": {"drug": "orforglipron"},
        "bindings": {},
        "resolution_criterion": "The FDA's letter.",
        "practice": False,
        "resolution": None,
        "unscored": None,
    }
    routes["POST", path] = ok({"case": case})

    result = await call_tool(
        "set_kma_case_profile",
        domain_id="fda",
        case_id="c1",
        field="drug",
        value="orforglipron",
    )

    assert sent(requests, "POST", path) == {"field": "drug", "value": "orforglipron"}
    content = result.structured_content
    assert content["profile"] == {"drug": "orforglipron"}
    assert content["not_scored"] is None


async def test_freeze_kma_forecast_leaves_out_the_recorded_inputs(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/rates/cases/c1/freeze"
    # The sealed record as kma_v2_forecasts.freeze returns it, at a set freeze date.
    frozen = {
        "action": "freeze",
        "case_id": "c1",
        "agent": "a1",
        "definition_version": 2,
        "distribution": {"hike": 0.2, "hold": 0.7, "cut": 0.1},
        "predicted": "hold",
        "evidence_cutoff": "2026-10-26",
        "after_cutoff": {"corrections": 1, "answers": 0},
        "closing": "2026-10-27T18:00:00+00:00",
        "inputs_snapshot": {"calls": {"x": "y" * 10_000}},
        "seq": 9,
    }
    routes["POST", path] = ok(frozen)

    result = await call_tool(
        "freeze_kma_forecast", domain_id="rates", case_id="c1", agent_id="a1"
    )

    content = result.structured_content
    assert "inputs_snapshot" not in content
    assert content["distribution"] == frozen["distribution"]
    assert content["withdrawn_sources"] is None
    assert content["seq"] == 9
    assert content["evidence_cutoff"] == "2026-10-26"
    assert content["after_cutoff"] == {"corrections": 1, "answers": 0}
    assert content["closing"] == "2026-10-27T18:00:00+00:00"
    assert sent(requests, "POST", path) == {"agent": "a1"}


async def test_freeze_kma_forecast_passes_on_a_closed_forecast(api: FakeApi):
    routes, _ = api
    detail = (
        "this KMA was frozen at the case's set freeze date: its forecast for the "
        + "case is closed"
    )
    routes["POST", f"{DOMAINS}/rates/cases/c1/freeze"] = httpx2.Response(
        409, json={"detail": detail}
    )

    result = await call_tool(
        "freeze_kma_forecast", domain_id="rates", case_id="c1", agent_id="a1"
    )

    assert error_text(result).endswith(f"409: {detail}")


async def test_freeze_kma_forecast_keeps_the_withdrawn_source_mark(api: FakeApi):
    routes, _ = api
    path = f"{DOMAINS}/rates/cases/c1/freeze"
    mark = [{"perspective": "p_main", "documents": ["d0"], "repair": "s1"}]
    routes["POST", path] = ok(
        {
            "case_id": "c1",
            "agent": "a1",
            "distribution": {"hike": 0.2, "hold": 0.8},
            "inputs_snapshot": {"calls": {}, "withdrawn_sources": mark},
        }
    )

    result = await call_tool(
        "freeze_kma_forecast", domain_id="rates", case_id="c1", agent_id="a1"
    )

    content = result.structured_content
    assert "inputs_snapshot" not in content
    assert content["withdrawn_sources"] == mark


async def test_resolve_kma_case_returns_the_resolution_and_raised_needs(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/rates/cases/c1/resolve"
    resolution = {
        "state": "hike",
        "source": "https://example.org",
        "date": "2026-10-28",
    }
    # raise_surprise: one entry for each active KMA, then the reliability record.
    raised = [
        {
            "agent": "a1",
            "status": "raised",
            "against": "the frozen forecast",
            "called": "hold",
            "p_realised": 0.2,
            "lesson": "lesson_0123456789abcdef",
        },
        {
            "agent": "a2",
            "status": "not surprised",
            "against": "the current forecast",
            "called": "hike",
            "p_realised": 0.7,
        },
        {"agent": None, "status": "reliability scored", "reliability": {"scored": 2}},
    ]
    routes["POST", path] = ok({"case": {"resolution": resolution}, "surprise": raised})

    result = await call_tool(
        "resolve_kma_case",
        domain_id="rates",
        case_id="c1",
        state="hike",
        source="https://example.org",
        date="2026-10-28",
    )

    assert result.structured_content == {
        "resolution": resolution,
        "needs_raised": raised,
    }
    assert sent(requests, "POST", path) == {
        "state": "hike",
        "source": "https://example.org",
        "date": "2026-10-28",
    }


async def test_mark_kma_case_unscored_returns_the_reason(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/rates/cases/c1/unscored"
    reason = {"reason": "decided before the freeze", "by": USER_ID}
    routes["POST", path] = ok({"case": {"unscored": reason}})

    result = await call_tool(
        "mark_kma_case_unscored",
        domain_id="rates",
        case_id="c1",
        reason="decided before the freeze",
    )

    assert result.structured_content == {"case_id": "c1", "not_scored": reason}
    assert sent(requests, "POST", path) == {"reason": "decided before the freeze"}


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "body"),
    [
        (
            "add_kma_case",
            {
                "domain_id": "rates",
                "case_id": "c1",
                "title": "t",
                "question": "q",
                "as_of": "2026-10-26",
                "resolution_criterion": "r",
            },
            "POST",
            f"{DOMAINS}/rates/cases",
            {
                "case_id": "c1",
                "title": "t",
                "question": "q",
                "as_of": "2026-10-26",
                "resolution_criterion": "r",
                "profile": {},
                "bindings": {},
                "practice": False,
            },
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


CASE = f"{DOMAINS}/rates/cases/c1"


async def test_set_kma_case_as_of_returns_the_case_with_each_move(api: FakeApi):
    routes, requests = api
    path = f"{CASE}/as-of"
    # The case as kma_v2_domain.domain_state gives it once its date has moved.
    moved = {
        "as_of": "2026-10-26",
        "moved_to": "2026-11-15",
        "by": USER_ID,
        "seq": 41,
        "at": "2026-11-27T09:00:00+00:00",
    }
    case = {
        "case_id": "c1",
        "title": "December",
        "question": "Hike, hold or cut?",
        "as_of": "2026-11-15",
        "profile": {"meeting": "December"},
        "bindings": {},
        "resolution_criterion": "The press release.",
        "practice": False,
        "resolution": None,
        "unscored": None,
        "as_of_history": [moved],
    }
    routes["POST", path] = ok({"case": case})

    result = await call_tool(
        "set_kma_case_as_of", domain_id="rates", case_id="c1", as_of="2026-11-15"
    )

    assert sent(requests, "POST", path) == {"as_of": "2026-11-15"}
    content = result.structured_content
    assert content is not None
    assert content["as_of"] == "2026-11-15"
    assert content["as_of_history"] == [moved]


async def test_set_kma_case_as_of_refuses_a_value_that_is_not_a_day(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "set_kma_case_as_of", domain_id="rates", case_id="c1", as_of="15 November"
    )

    assert result.is_error
    assert requests == []


LINK = {
    "title": "Monetary Policy Report",
    "url": "https://example.org/mpr",
    "published": "2026-10-28",
}
TIMES = {
    "freeze_at": "2026-12-08T18:00:00-08:00",
    "freeze_by": "2026-12-09T18:00:00-08:00",
}


# A domain's state, as far as the freeze-date tool reads it: its cases.
DOMAIN_STATE = {"domain": {"id": "rates"}, "cases": {"c1": {"case_id": "c1"}}}


def schedules(schedule: dict[str, object] | None) -> dict[str, object]:
    """GET .../schedules: each case's schedule, with who wrote it."""
    return {
        "schedules": {} if schedule is None else {"c1": {**schedule, "by": USER_ID}}
    }


async def test_set_kma_case_freeze_date_sends_the_schedule_back_unchanged(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(
        schedules({"max_chars": 12000, "evidence": [LINK]})
    )
    written = {"max_chars": 12000, "evidence": [LINK], **TIMES, "by": USER_ID}
    routes["POST", f"{CASE}/schedule"] = ok({"schedule": written})

    result = await call_tool(
        "set_kma_case_freeze_date", domain_id="rates", case_id="c1", **TIMES
    )

    # The route replaces the whole schedule, so the text limit and the evidence
    # list go back as they were read.
    assert sent(requests, "POST", f"{CASE}/schedule") == {
        "max_chars": 12000,
        "evidence": [LINK],
        **TIMES,
    }
    assert result.structured_content == {"case_id": "c1", "schedule": written}


async def test_set_kma_case_freeze_date_removes_the_date_and_keeps_the_rest(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(
        schedules({"max_chars": 12000, "evidence": [LINK], **TIMES})
    )
    written = {"max_chars": 12000, "evidence": [LINK], "by": USER_ID}
    routes["POST", f"{CASE}/schedule"] = ok({"schedule": written})

    _ = await call_tool("set_kma_case_freeze_date", domain_id="rates", case_id="c1")

    assert sent(requests, "POST", f"{CASE}/schedule") == {
        "max_chars": 12000,
        "evidence": [LINK],
    }


async def test_set_kma_case_freeze_date_makes_the_schedule_of_a_case_with_none(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(schedules(None))
    routes["GET", f"{DOMAINS}/rates"] = ok(DOMAIN_STATE)
    routes["POST", f"{CASE}/schedule"] = ok({"schedule": {"max_chars": 8000}})

    _ = await call_tool(
        "set_kma_case_freeze_date",
        domain_id="rates",
        case_id="c1",
        max_chars=8000,
        evidence=[],
        **TIMES,
    )

    assert sent(requests, "POST", f"{CASE}/schedule") == {
        "max_chars": 8000,
        "evidence": [],
        **TIMES,
    }


@pytest.mark.parametrize(
    ("schedule", "arguments", "message"),
    [
        # One time alone is refused before anything is read.
        (None, {"freeze_at": TIMES["freeze_at"]}, "freeze_at and freeze_by"),
        # No schedule: the route needs a text limit and an evidence list.
        (None, TIMES, "give max_chars and evidence too"),
        (None, {**TIMES, "max_chars": 8000}, "give max_chars and evidence too"),
        (None, {}, "no freeze date to remove"),
        (
            {"max_chars": 12000, "evidence": [LINK]},
            {},
            "no freeze date to remove",
        ),
        # A schedule's own text limit and evidence are not replaced here.
        (
            {"max_chars": 12000, "evidence": [LINK]},
            {**TIMES, "max_chars": 500},
            "leave both out",
        ),
        (
            {"max_chars": 12000, "evidence": [LINK]},
            {**TIMES, "evidence": []},
            "leave both out",
        ),
    ],
)
async def test_set_kma_case_freeze_date_writes_nothing_it_cannot_complete(
    api: FakeApi,
    schedule: dict[str, object] | None,
    arguments: dict[str, object],
    message: str,
):
    routes, requests = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(schedules(schedule))
    routes["GET", f"{DOMAINS}/rates"] = ok(DOMAIN_STATE)

    result = await call_tool(
        "set_kma_case_freeze_date", domain_id="rates", case_id="c1", **arguments
    )

    assert message in error_text(result)
    assert not [r for r in requests if r.method == "POST"]


async def test_set_kma_case_freeze_date_names_a_case_that_does_not_exist(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(schedules(None))
    routes["GET", f"{DOMAINS}/rates"] = ok(DOMAIN_STATE)

    # Not "has no schedule yet": the case is not one of the domain's.
    result = await call_tool(
        "set_kma_case_freeze_date", domain_id="rates", case_id="c9", **TIMES
    )

    assert "has no case c9" in error_text(result)
    assert not [r for r in requests if r.method == "POST"]


async def test_get_kma_case_freezes_returns_the_view_with_its_assumptions(
    api: FakeApi,
):
    routes, _ = api
    # kma_v2_forecasts.case_view, with the names and assumptions the route adds.
    freeze = {
        "seq": 9,
        "frozen_at": "2026-10-27 01:00:00+00",
        "by": USER_ID,
        "distribution": {"hike": 0.2, "hold": 0.7, "cut": 0.1},
        "predicted": "hold",
        "evidence_cutoff": "2026-10-26",
        "passages": 4,
        "after_cutoff": {"corrections": 0, "answers": 0},
        "closing": False,
        "definition_version": 2,
        "since_last": None,
    }
    view = {
        "domain": "rates",
        "case_id": "c1",
        "title": "October",
        "target": "hike",
        "as_of": "2026-10-26",
        "as_of_history": [],
        "resolution": None,
        "unscored": None,
        "freeze_date": None,
        "open": True,
        "schedule": None,
        "kmas": {"a1": {"freezes": [freeze], "active": True, "closed": None}},
        "names": {"a1": "Rates KMA"},
        "assumptions": [ASSUMPTION],
    }
    routes["GET", f"{CASE}/freezes"] = ok(view)

    result = await call_tool("get_kma_case_freezes", domain_id="rates", case_id="c1")

    assert result.structured_content == view


async def test_start_kma_case_jam_makes_a_draft_among_the_kmas(api: FakeApi):
    routes, requests = api
    draft = {
        "jam_id": "j1",
        "title": "October (c1)",
        "status": "draft",
        "url": "https://collectivereasoningcommons.com/jam/j1",
        "edit_url": "https://collectivereasoningcommons.com/create?jam_id=j1",
        "community_id": "c1",
        "prompts": 3,
        "passes": 2,
    }
    routes["POST", f"{CASE}/jams"] = ok(draft)

    result = await call_tool(
        "start_kma_case_jam",
        domain_id="rates",
        case_id="c1",
        kma_ids=["a1", "a2"],
        invite_emails=["grace@example.com"],
    )

    # No title: CrowdSmart then uses the case's title and ID.
    assert sent(requests, "POST", f"{CASE}/jams") == {
        "kmas": ["a1", "a2"],
        "invite_emails": ["grace@example.com"],
    }
    assert result.structured_content == draft

    _ = await call_tool(
        "start_kma_case_jam",
        domain_id="rates",
        case_id="c1",
        kma_ids=["a1"],
        title="Rates panel",
    )

    assert json.loads(requests[-1].content) == {
        "kmas": ["a1"],
        "invite_emails": [],
        "title": "Rates panel",
    }


def collective(**fields: object) -> dict[str, object]:
    """A case's collective model as kma_v2_collective.view gives it to an owner."""
    return {
        "domain": "rates",
        "case_id": "c1",
        "question": "Hike, hold or cut?",
        "target": "hike",
        "criteria": [],
        "jams": [{"jam_id": "j1", "case_id": "c1", "title": "October (c1)"}],
        "accepted": {"jam_id": "j1", "by": USER_ID, "at": "2026-10-27 02:00:00+00"},
        "shown": "j1",
        "model": {
            "jam_id": "j1",
            "status": "active",
            "phase": "agent_eval",
            "passes": 2,
            "prompts": [],
            "reasons": [],
            "silent": [],
            "failed_reviews": [],
            "waiting": {
                "step": "answer",
                "prompt_order": 1,
                "agents": ["a2"],
                "why": {"a2": "92 re-readings are still waiting for the worker"},
                "last_activity": "2026-12-02T16:59:00+00:00",
            },
        },
        "passes": 2,
        "forecast": 0.31,
        "forecast_why_not": None,
        "comparators": {
            "members": {"a1": {"probability": 0.2, "frozen": False, "complete": True}},
            "members_equal_average": 0.2,
            "jam_answers_equal_average": 0.35,
            "first_answers_by_relevance": 0.28,
            "first_answers_equal_average": 0.3,
        },
        "movement": [],
        "frozen": None,
        "resolution": None,
        "freezes": [],
        "blind": False,
        "names": {"a1": "Rates KMA", "a2": "Rates Labour KMA"},
        "assumptions": [ASSUMPTION],
        **fields,
    }


async def test_get_kma_case_collective_returns_the_forecast_and_its_comparators(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{CASE}/collective"] = ok(collective())

    result = await call_tool("get_kma_case_collective", domain_id="rates", case_id="c1")

    assert "jam_id" not in requests[-1].url.params
    assert result.structured_content == collective()

    _ = await call_tool(
        "get_kma_case_collective", domain_id="rates", case_id="c1", jam_id="j0"
    )

    assert requests[-1].url.params["jam_id"] == "j0"


async def test_accept_kma_case_collective_names_the_jam(api: FakeApi):
    routes, requests = api
    path = f"{CASE}/collective/accept"
    accepted = {
        "accepted": {"jam_id": "j1", "by": USER_ID, "at": "2026-10-27 02:00:00+00"}
    }
    routes["POST", path] = ok(accepted)

    result = await call_tool(
        "accept_kma_case_collective", domain_id="rates", case_id="c1", jam_id="j1"
    )

    assert sent(requests, "POST", path) == {"jam_id": "j1"}
    assert result.structured_content == accepted


async def test_freeze_kma_case_collective_returns_the_sealed_record(api: FakeApi):
    routes, requests = api
    path = f"{CASE}/collective/freeze"
    # The record as kma_v2_collective.freeze seals it.
    sealed: dict[str, object] = {
        "action": "collective_freeze",
        "case_id": "c1",
        "jam_id": "j1",
        "evidence_cutoff": "2026-10-26",
        "jam_started_at": "2026-10-25T10:00:00+00:00",
        "after_cutoff": {"jam_answers": 1, "of": 6, "undated": 0},
        "target": "hike",
        "probability": 0.31,
        "passes": 2,
        "prompts": [],
        "reasons": [],
        "comparators": {"members": {}, "members_equal_average": None},
        "seq": 57,
    }
    routes["POST", path] = ok(sealed)

    result = await call_tool(
        "freeze_kma_case_collective", domain_id="rates", case_id="c1"
    )

    (request,) = [r for r in requests if r.url.path == path]
    assert request.content == b""  # the route takes no body
    assert result.structured_content == sealed


async def test_get_kma_panel_record_returns_the_means_with_their_case_counts(
    api: FakeApi,
):
    routes, _ = api
    # kma_v2_collective.record, with the names and assumptions the route adds.
    record = {
        "domain": "rates",
        "name": "Rates",
        "criteria": [],
        "cases": [
            {
                "case_id": "c1",
                "title": "October",
                "as_of": "2026-10-26",
                "jams": 1,
                "accepted": "j1",
                "frozen": {
                    "probability": 0.31,
                    "frozen_at": "2026-10-27 03:00:00+00",
                    "jam_id": "j1",
                    "freezes": 1,
                },
                "resolution": None,
                "unscored": None,
                "score": None,
            }
        ],
        "scored": 0,
        "collective": {"cases": 0, "brier": None, "bits": None},
        "comparators": {},
        "names": {},
        "assumptions": [ASSUMPTION],
    }
    routes["GET", f"{DOMAINS}/rates/collective"] = ok(record)

    result = await call_tool("get_kma_panel_record", domain_id="rates")

    assert result.structured_content == record


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "status", "detail"),
    [
        (
            "set_kma_case_as_of",
            {"domain_id": "rates", "case_id": "c1", "as_of": "2026-10-01"},
            "POST",
            f"{CASE}/as-of",
            409,
            "the as-of date cannot be earlier than 2026-10-26, the evidence cutoff "
            + "of a forecast already frozen for this case",
        ),
        (
            "get_kma_case_freezes",
            {"domain_id": "rates", "case_id": "c1"},
            "GET",
            f"{CASE}/freezes",
            403,
            "A case's freezes hold forecasts: its domain's owner's and its KMAs' "
            + "owners' only",
        ),
        (
            "start_kma_case_jam",
            {"domain_id": "rates", "case_id": "c1", "kma_ids": ["a1"]},
            "POST",
            f"{CASE}/jams",
            409,
            "The domain's outcome names no target state, so a probability given in "
            + "a Jam has no meaning for its KMAs' models",
        ),
        (
            "get_kma_case_collective",
            {"domain_id": "rates", "case_id": "c1"},
            "GET",
            f"{CASE}/collective",
            403,
            "Only the domain's owner, the owner of one of its KMAs or a member of "
            + "its cohort",
        ),
        (
            "accept_kma_case_collective",
            {"domain_id": "rates", "case_id": "c1", "jam_id": "j9"},
            "POST",
            f"{CASE}/collective/accept",
            409,
            "that Jam was not started on this case",
        ),
        (
            "freeze_kma_case_collective",
            {"domain_id": "rates", "case_id": "c1"},
            "POST",
            f"{CASE}/collective/freeze",
            409,
            "accept a Jam's model for this case first",
        ),
        (
            "get_kma_panel_record",
            {"domain_id": "rates"},
            "GET",
            f"{DOMAINS}/rates/collective",
            403,
            "The panel's record holds forecasts and scores: its owner's and its "
            + "KMAs' owners' only",
        ),
    ],
)
async def test_a_new_case_tool_passes_on_crowdsmarts_refusal(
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


async def test_set_kma_case_freeze_date_passes_on_a_fixed_schedule(api: FakeApi):
    routes, _ = api
    routes["GET", f"{DOMAINS}/rates/schedules"] = ok(
        schedules({"max_chars": 12000, "evidence": [LINK], **TIMES})
    )
    detail = "the case's set freeze time has come: its schedule is fixed"
    routes["POST", f"{CASE}/schedule"] = httpx2.Response(409, json={"detail": detail})

    result = await call_tool(
        "set_kma_case_freeze_date", domain_id="rates", case_id="c1"
    )

    assert error_text(result).endswith(f"409: {detail}")
