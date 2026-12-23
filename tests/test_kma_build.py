"""Tests for the tools that make a domain and its KMAs, through an MCP client and a fake API."""

import json

import httpx2
import pytest

from tests.helpers import FakeApi, call_tool, error_text, ok, sent
from tests.kma_fixtures import DOMAINS, KMA, KMAS, OUTCOME, kma_document, kma_view

pytestmark = pytest.mark.anyio


async def test_create_kma_domain_sends_its_subject_field(api: FakeApi):
    routes, requests = api
    routes["POST", DOMAINS] = ok({"id": "fda_1a2b3c", "domain": {"name": "FDA"}})
    fields = {"drug": {"type": "text", "description": "the drug under review"}}

    result = await call_tool(
        "create_kma_domain",
        name="FDA",
        outcome=OUTCOME,
        profile_fields=fields,
        subject_field="drug",
    )

    assert result.structured_content == {"id": "fda_1a2b3c", "name": "FDA"}
    # No base_rate: the API takes a missing one as none.
    assert sent(requests, "POST", DOMAINS) == {
        "name": "FDA",
        "description": "",
        "outcome": OUTCOME,
        "profile_fields": fields,
        "template_fields": [],
        "subject_field": "drug",
    }


async def test_create_kma_domain_needs_a_subject_field(api: FakeApi):
    _, requests = api
    fields = {"with_mpr": {"type": "bool", "description": "an MPR is released"}}

    result = await call_tool(
        "create_kma_domain", name="Rates", outcome=OUTCOME, profile_fields=fields
    )

    assert "subject_field" in error_text(result)
    assert requests == []


async def test_create_kma_domain_reports_a_subject_that_is_not_a_text_field(
    api: FakeApi,
):
    routes, _ = api
    detail = "the subject field must be one of the domain's text profile fields"
    routes["POST", DOMAINS] = httpx2.Response(409, json={"detail": detail})
    fields = {"with_mpr": {"type": "bool", "description": "an MPR is released"}}

    result = await call_tool(
        "create_kma_domain",
        name="Rates",
        outcome=OUTCOME,
        profile_fields=fields,
        subject_field="with_mpr",
    )

    assert error_text(result).endswith(f"409: {detail}")


async def test_create_kma_makes_a_kma_on_its_domain_in_one_request(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/communities/mine"] = ok(
        {"default_community_id": "c1", "communities": []}
    )
    routes["POST", KMAS] = ok(kma_view([]))

    result = await call_tool(
        "create_kma",
        name="Rates KMA",
        perspective="Reads for inflation.",
        domain_id="rates",
    )

    body = sent(requests, "POST", KMAS)
    key = body.pop("request_key")
    assert body == {
        "name": "Rates KMA",
        "perspective": "Reads for inflation.",
        "community_id": "c1",
        "domain_id": "rates",
    }
    assert result.structured_content == {
        "agent_id": "a1",
        "name": "Rates KMA",
        "community_id": "c1",
        "domain_id": "rates",
        "request_key": key,
    }
    # The one route makes the agent, makes it a KMA and attaches it.
    assert [r.url.path for r in requests if r.method == "POST"] == [KMAS]


async def test_create_kma_asks_for_a_community_when_you_have_no_default(
    api: FakeApi,
):
    routes, requests = api
    # What a platform administrator gets: no communities and no default.
    routes["GET", "/api/communities/mine"] = ok(
        {"communities": [], "default_community_id": None, "platform_only": True}
    )

    result = await call_tool("create_kma", name="Rates KMA", perspective="p")

    assert "give community_id" in error_text(result)
    assert not [r for r in requests if r.method == "POST"]


async def test_create_kma_makes_a_new_key_for_each_new_kma(api: FakeApi):
    routes, requests = api
    routes["POST", KMAS] = ok(kma_view([]))

    for _ in range(2):
        _ = await call_tool(
            "create_kma", name="Rates KMA", perspective="p", community_id="c1"
        )

    first, second = [json.loads(r.content) for r in requests if r.url.path == KMAS]
    assert first["request_key"] != second["request_key"]
    assert "domain_id" not in first


async def test_create_kma_gives_the_key_that_finishes_a_failed_creation(
    api: FakeApi,
):
    routes, requests = api
    routes["POST", KMAS] = httpx2.Response(409, json={"detail": "unknown domain nope"})

    result = await call_tool(
        "create_kma",
        name="Rates KMA",
        perspective="p",
        domain_id="nope",
        community_id="c1",
    )

    key = sent(requests, "POST", KMAS)["request_key"]
    message = error_text(result)
    assert "409: unknown domain nope" in message
    assert f'request_key of this creation is "{key}"' in message

    # The retry sends the same key, so CrowdSmart finishes the first creation.
    routes["POST", KMAS] = ok(kma_view([]))
    retried = await call_tool(
        "create_kma",
        name="Rates KMA",
        perspective="p",
        domain_id="rates",
        community_id="c1",
        request_key=key,
    )

    assert retried.structured_content is not None
    assert retried.structured_content["request_key"] == key
    posted = [json.loads(r.content) for r in requests if r.url.path == KMAS]
    assert [body["request_key"] for body in posted] == [key, key]


@pytest.mark.parametrize(
    ("arguments", "body"),
    [({}, {"community_id": None}), ({"community_id": "c2"}, {"community_id": "c2"})],
)
async def test_enable_kma_makes_an_existing_agent_a_kma(
    api: FakeApi, arguments: dict[str, str], body: dict[str, object]
):
    routes, requests = api
    routes["POST", f"{KMA}/enable"] = ok(kma_view([kma_document()]))

    result = await call_tool("enable_kma", agent_id="a1", **arguments)

    assert result.structured_content == {
        "agent_id": "a1",
        "name": "Rates KMA",
        "documents": 1,
    }
    assert sent(requests, "POST", f"{KMA}/enable") == body


async def test_start_kma_build_sends_only_what_is_given(api: FakeApi):
    routes, requests = api
    routes["POST", f"{KMA}/v2/build"] = ok({"build": "b1", "stage": "S1_variables"})

    result = await call_tool(
        "start_kma_build", agent_id="a1", perspective="inflation_outlook", brief="b"
    )

    assert result.structured_content == {"build": "b1", "stage": "S1_variables"}
    assert sent(requests, "POST", f"{KMA}/v2/build") == {
        "perspective": "inflation_outlook",
        "brief": "b",
    }


async def test_start_kma_build_from_the_map_names_its_tables(api: FakeApi):
    routes, requests = api
    started = {
        "build": "b2",
        "stage": "S1_variables",
        "source": "map",
        "tables_from": "arrows",
        "map": {"basis": "documents", "note": "", "concepts": 7, "arrows": 9},
    }
    routes["POST", f"{KMA}/v2/build"] = ok(started)

    result = await call_tool(
        "start_kma_build",
        agent_id="a1",
        perspective="supply_chain",
        source="map",
        tables="arrows",
    )

    assert result.structured_content == started
    assert sent(requests, "POST", f"{KMA}/v2/build") == {
        "perspective": "supply_chain",
        "source": "map",
        "tables": "arrows",
    }


async def test_start_kma_build_from_the_map_needs_its_tables(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "start_kma_build", agent_id="a1", perspective="supply_chain", source="map"
    )

    assert '"arrows" or "elicitation"' in error_text(result)
    assert requests == []


async def test_start_kma_build_reports_a_kma_with_no_causal_map(api: FakeApi):
    routes, _ = api
    detail = "KAR has no causal map of this KMA's domain sources"
    routes["POST", f"{KMA}/v2/build"] = httpx2.Response(409, json={"detail": detail})

    result = await call_tool(
        "start_kma_build",
        agent_id="a1",
        perspective="supply_chain",
        source="map",
        tables="elicitation",
    )

    assert error_text(result).endswith(f"409: {detail}")


@pytest.mark.parametrize(
    ("arguments", "path", "body"),
    [
        (
            {
                "action": "accept_variables",
                "accept": ["a", "b"],
                "edits": {"a": "x" * 12},
            },
            "/b1/accept_variables",
            {"accept": ["a", "b"], "edits": {"a": "x" * 12}},
        ),
        (
            {
                "action": "accept_structure",
                "accept": True,
                "parents": {"rate_decision": ["a"], "a": []},
                "polarity": {"a->rate_decision": "positive"},
            },
            "/b1/accept_structure",
            {
                "accept": True,
                "parents": {"rate_decision": ["a"], "a": []},
                "polarity": {"a->rate_decision": "positive"},
            },
        ),
        (
            {"action": "accept_structure", "accept": False},
            "/b1/accept_structure",
            {"accept": False},
        ),
        (  # a build from the map: the pair of states of a concept
            {
                "action": "accept_variables",
                "accept": ["tariffs", "demand"],
                "states": {"tariffs": "up_down"},
            },
            "/b1/accept_variables",
            {"accept": ["tariffs", "demand"], "states": {"tariffs": "up_down"}},
        ),
        (  # tables from the arrows: what each parent of the outcome favours
            {
                "action": "accept_structure",
                "accept": True,
                "favours": {"tariffs": "hike"},
            },
            "/b1/accept_structure",
            {"accept": True, "favours": {"tariffs": "hike"}},
        ),
        ({"action": "publish"}, "/b1/publish", {}),
        ({"action": "stop"}, "/b1/stop", {}),
        ({"action": "revise"}, "/b1/revise", {}),
    ],
)
async def test_decide_kma_build_posts_each_action(
    api: FakeApi, arguments: dict[str, object], path: str, body: dict[str, object]
):
    routes, requests = api
    routes["POST", f"{KMA}/v2/build{path}"] = ok({"build": "b1", "stage": "S2"})

    result = await call_tool(
        "decide_kma_build", agent_id="a1", build_id="b1", **arguments
    )

    assert not result.is_error
    assert sent(requests, "POST", f"{KMA}/v2/build{path}") == body


async def test_decide_kma_build_never_fills_in_a_missing_accept(api: FakeApi):
    routes, requests = api
    refusal = (
        "accept_structure needs accept: true; to reject the structure, "
        + "stop or revise the build"
    )
    routes["POST", f"{KMA}/v2/build/b1/accept_structure"] = httpx2.Response(
        409, json={"detail": refusal}
    )

    result = await call_tool(
        "decide_kma_build", agent_id="a1", build_id="b1", action="accept_structure"
    )

    assert sent(requests, "POST", f"{KMA}/v2/build/b1/accept_structure") == {}
    assert error_text(result).endswith(f"CrowdSmart API error 409: {refusal}")


async def test_get_kma_builds_shows_refits_and_revisions(api: FakeApi):
    routes, _ = api
    # A build has the reader's warnings only while it waits for its definitions
    # to be accepted (kma_v2_definition_warning.with_build_warnings).
    build = {
        "build": "b1",
        "awaiting": "accept_definitions",
        "definition_warnings": {
            "reader": True,
            "variables": {"tone": {"states": {"hawkish": "opinion"}, "why": "w"}},
            "checked": 4,
            "waiting": 0,
            "failed": 0,
        },
    }
    refit = {"refit": "r2", "perspective": "p_main", "stage": "waiting", "waiting": 36}
    revision = {"revision": "a1", "perspective": "p_main", "stage": "review"}
    routes["GET", f"{KMA}/v2/build"] = ok(
        {
            "reader_registered": True,
            "reader": {"model": "m"},
            "domain": {"id": "rates"},
            "builds": [build],
            "refits": [refit],
            "revisions": [revision],
            "published": None,
            "domain_sources": 54,
            "worker": {"state": "watching"},
        }
    )

    result = await call_tool("get_kma_builds", agent_id="a1")

    assert result.structured_content == {
        "domain": {"id": "rates"},
        "reader": {"model": "m"},
        "worker": {"state": "watching"},
        "domain_sources": 54,
        "published": None,
        "builds": [build],
        "refits": [refit],
        "revisions": [revision],
    }


async def test_kma_build_lists_proposals_once_the_variables_are_chosen(api: FakeApi):
    routes, _ = api
    proposal = {"key": "inflation_trend", "definition": "d", "states": ["a", "b"]}
    s1 = {"proposals": [proposal], "rejected": [], "calls": 7, "topics": []}

    def build(stage: str) -> dict[str, object]:
        return {"build": "b1", "stage": stage, "stages": {"S1": s1, "S2": {"x": 1}}}

    routes["GET", f"{KMA}/v2/build"] = ok(
        {
            "reader": None,
            "domain": None,
            "builds": [build("S1_variables"), build("S2_definitions")],
            "refits": [],
            "revisions": [],
            "published": None,
            "domain_sources": 0,
            "worker": None,
        }
    )

    result = await call_tool("get_kma_builds", agent_id="a1")

    choosing, later = result.structured_content["builds"]
    assert choosing["stages"]["S1"] == s1
    assert later["stages"] == {
        "S1": {"proposed": ["inflation_trend"], "calls": 7},
        "S2": {"x": 1},
    }


SWITCHES = [
    "counts",
    "predict",
    "lessons",
    "notify",
    "count_once",
    "reliability",
    "confidence",
    "learned_base_rate",
    "pool",
    "jam_claims",
]


@pytest.mark.parametrize("switch", SWITCHES)
async def test_set_kma_switch_sends_each_of_the_platforms_switches(
    api: FakeApi, switch: str
):
    routes, requests = api
    # The default entry of count_once starts every KMA's history.
    default = {
        "switch": "count_once",
        "on": True,
        "reason": "each statement counts once for every KMA",
        "by": "default",
        "at": "2026-11-21",
        "seq": None,
    }
    reply = {
        "switches": {name: name == "count_once" for name in SWITCHES},
        "history": [default],
        "sending": False,
    }
    routes["POST", f"{KMA}/v2/adaptive"] = ok(reply)

    result = await call_tool(
        "set_kma_switch", agent_id="a1", switch=switch, on=False, reason="arm B"
    )

    assert json.loads(requests[-1].content) == {
        "switch": switch,
        "on": False,
        "reason": "arm B",
    }
    assert result.structured_content == reply


async def test_unknown_switch_sends_no_request(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "set_kma_switch", agent_id="a1", switch="kar", on=True, reason="r"
    )

    assert result.is_error
    assert requests == []


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "body"),
    [
        ("get_kma_switches", {"agent_id": "a1"}, "GET", f"{KMA}/v2/adaptive", None),
        (
            "check_kma_build_preflight",
            {"agent_id": "a1"},
            "GET",
            f"{KMA}/v2/build/preflight",
            None,
        ),
        (
            "attach_kma_to_domain",
            {"agent_id": "a1", "domain_id": "rates"},
            "POST",
            f"{KMA}/v2/domain",
            {"domain": "rates"},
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


async def test_set_kma_domain_subject_names_the_field_and_each_cases_subject(
    api: FakeApi,
):
    routes, requests = api
    path = f"{DOMAINS}/fda/subject"
    # The domain's new record, and each case's subject (domain_subject).
    routes["POST", path] = ok(
        {
            "domain": {"id": "fda", "name": "FDA", "subject_field": "drug"},
            "cases": {"c1": "orforglipron", "c0": None},
        }
    )

    result = await call_tool(
        "set_kma_domain_subject",
        domain_id="fda",
        field="drug",
        subjects={"c1": "orforglipron"},
        description="The drug under review.",
    )

    assert sent(requests, "POST", path) == {
        "field": "drug",
        "description": "The drug under review.",
        "subjects": {"c1": "orforglipron"},
    }
    assert result.structured_content == {
        "domain_id": "fda",
        "subject_field": "drug",
        "subjects": {"c1": "orforglipron", "c0": None},
    }


async def test_set_kma_domain_target_returns_the_outcome(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/rates/outcome/target"
    outcome = {**OUTCOME, "target": "hike"}
    routes["POST", path] = ok({"domain": {"id": "rates", "outcome": outcome}})

    result = await call_tool("set_kma_domain_target", domain_id="rates", target="hike")

    assert sent(requests, "POST", path) == {"target": "hike"}
    assert result.structured_content == {"domain_id": "rates", "outcome": outcome}


async def test_set_kma_domain_criteria_replaces_the_list(api: FakeApi):
    routes, requests = api
    path = f"{DOMAINS}/rates/criteria"
    criteria = ["Is the labour market cooling?", "Is inflation near target?"]
    routes["POST", path] = ok({"criteria": criteria})

    result = await call_tool(
        "set_kma_domain_criteria", domain_id="rates", criteria=criteria
    )

    assert sent(requests, "POST", path) == {"criteria": criteria}
    assert result.structured_content == {"domain_id": "rates", "criteria": criteria}


@pytest.mark.parametrize(
    ("tool", "step", "archived"),
    [
        (
            "archive_kma",
            "archive",
            {
                "action": "archive",
                "by": "user-1",
                "at": "2026-11-30T10:00:00+00:00",
                "reason": "superseded",
            },
        ),
        ("restore_kma", "restore", None),
    ],
)
async def test_archive_and_restore_kma_send_the_reason_and_leave_out_the_text(
    api: FakeApi, tool: str, step: str, archived: dict[str, str] | None
):
    routes, requests = api
    # Both routes return the KMA whole (agent_view), with every document's text.
    view = kma_view([kma_document()])
    if archived is not None:
        view["archived"] = archived
    routes["POST", f"{KMA}/{step}"] = ok(view)

    result = await call_tool(tool, agent_id="a1", reason="superseded")

    assert sent(requests, "POST", f"{KMA}/{step}") == {"reason": "superseded"}
    assert result.structured_content == {
        "agent_id": "a1",
        "name": "Rates KMA",
        "archived": archived,
        "documents": 1,
    }


async def test_get_kma_map_changes_reports_what_the_model_lacks(api: FakeApi):
    routes, _ = api
    path = f"{KMA}/v2/build/b2/map-changes"
    # kma_v2_build.map_changes over kma_map_build.map_changes.
    changes = {
        "build": "b2",
        "read": True,
        "added": [
            {
                "link": "tariffs->demand",
                "sign": "negative",
                "evidence": {"for": 2, "against": 0},
                "quotes": ["Tariffs cut demand."],
            }
        ],
        "gone": [{"link": "demand->prices", "sign": "positive"}],
        "turned": [{"link": "tariffs->prices", "then": "positive", "now": "negative"}],
        "concepts_gone": ["inventories"],
        "map_built_at": "2026-11-28T09:00:00+00:00",
    }
    routes["GET", path] = ok(changes)

    result = await call_tool("get_kma_map_changes", agent_id="a1", build_id="b2")

    assert result.structured_content == changes


REQUESTS = "/api/kma/v2/build-requests"


def build_request(**fields: object) -> dict[str, object]:
    """A build request as kma_v2_request.normalise accepts it."""
    return {
        "workspace": "c1",
        "domain_id": "rates",
        "sources_rule": {"text": "Public and dated.", "min_chars": 500},
        "perspectives": [
            {
                "name": "Rates Inflation KMA",
                "build_name": "inflation_outlook",
                "perspective": "Reads for inflation.",
                "sources": [{"url": "https://example.org/mpr", "title": "MPR"}],
            }
        ],
        "limit": 200,
        "check_only": True,
        **fields,
    }


async def test_submit_kma_build_request_sends_the_request_as_given(api: FakeApi):
    routes, requests = api
    stored = {"request_id": "0123456789abcdef0123", "request_key": "k1", "stored": True}
    routes["POST", REQUESTS] = ok(stored)

    result = await call_tool("submit_kma_build_request", request=build_request())

    # No key: CrowdSmart makes one and returns it.
    assert sent(requests, "POST", REQUESTS) == {"request": build_request()}
    assert result.structured_content == stored

    real = build_request(check_only=False, limit=400)
    _ = await call_tool("submit_kma_build_request", request=real, request_key="k1")

    assert json.loads(requests[-1].content) == {"request": real, "request_key": "k1"}


async def test_submit_kma_build_request_sends_a_request_from_the_map(api: FakeApi):
    routes, requests = api
    routes["POST", REQUESTS] = ok({"request_id": "r1", "request_key": "k1"})
    request = build_request(build_source="map", tables="arrows")

    _ = await call_tool("submit_kma_build_request", request=request)

    assert sent(requests, "POST", REQUESTS) == {"request": request}


@pytest.mark.parametrize("check_only", [None, "yes"])
async def test_submit_kma_build_request_needs_to_know_whether_it_is_a_check(
    api: FakeApi, check_only: object
):
    _, requests = api
    request = build_request()
    if check_only is None:
        del request["check_only"]
    else:
        request["check_only"] = check_only

    result = await call_tool("submit_kma_build_request", request=request)

    assert '"check_only"' in error_text(result)
    assert requests == []


async def test_list_kma_build_requests_lists_your_requests(api: FakeApi):
    routes, _ = api
    listed = {
        "requests": [
            {
                "request_id": "0123456789abcdef0123",
                "name": "Rates",
                "check_only": True,
                "stage": "checked: nothing stored (check only)",
                "at": "2026-11-30T10:00:00+00:00",
            }
        ]
    }
    routes["GET", REQUESTS] = ok(listed)

    result = await call_tool("list_kma_build_requests")

    assert result.structured_content == listed


async def test_get_kma_build_request_returns_the_status_whole(api: FakeApi):
    routes, _ = api
    # kma_v2_request.status: the request, the worker's report, and the queue.
    status: dict[str, object] = {
        "request": {"request_id": "r1", "request_key": "k1", "by": "user-1"},
        "status": {
            "request_id": "r1",
            "request_seq": 2,
            "stage": "waiting for the owner",
            "documents": [
                {
                    "name": "source_inflation_outlook_01-MPR.txt",
                    "title": "MPR",
                    "ref": "https://example.org/mpr",
                    "role": "source",
                    "of": "Rates Inflation KMA",
                    "published": "2026-10-28",
                    "date_from": "dateline",
                    "later_dates": [],
                    "characters": 18000,
                    "accepted": "Public and dated.",
                    "stored": True,
                    "stored_published": "2026-10-27",
                    "date_mismatch": True,
                },
                {
                    "name": "evidence_c1_01-Statement.txt",
                    "title": "Statement",
                    "ref": "https://example.org/statement",
                    "role": "case",
                    "of": "c1",
                    "published": "2026-10-20",
                    "date_from": "the request",
                    "later_dates": [],
                    "characters": 2000,
                    "accepted": "Public and dated.",
                    "stored": True,
                    "stored_published": "2026-10-20",
                    "holder": "a1",
                },
            ],
            "perspectives": {
                "Rates Inflation KMA": {
                    "agent_id": "a1",
                    "brief": {"draft": "Reads for the path of inflation..."},
                }
            },
            "cases": {
                "c1": {
                    "added": "already there",
                    "schedule": "left alone because the schedule changed since "
                    + "submission",
                }
            },
            "owner": ["Rates Inflation KMA: accept or edit its drafted brief"],
            "notes": [],
            "limit": {"limit": 200, "counted": 3},
        },
        "queue": {
            "waiting": 0,
            "own": 0,
            "others": 0,
            "readings": 0,
            "others_readings": 0,
            "oldest": None,
            "text": "No calls are waiting in the queue.",
        },
    }
    routes["GET", f"{REQUESTS}/r1"] = ok(status)

    result = await call_tool("get_kma_build_request", request_id="r1")

    assert result.structured_content == status


async def test_accept_kma_build_brief_sends_the_users_brief(api: FakeApi):
    routes, requests = api
    path = f"{REQUESTS}/r1/brief"
    accepted = {
        "brief": {
            "brief": "Reads for the path of inflation.",
            "by": "user-1",
            "at": "2026-11-30T10:05:00+00:00",
        }
    }
    routes["POST", path] = ok(accepted)

    result = await call_tool(
        "accept_kma_build_brief",
        request_id="r1",
        perspective="Rates Inflation KMA",
        brief="Reads for the path of inflation.",
    )

    assert sent(requests, "POST", path) == {
        "perspective": "Rates Inflation KMA",
        "brief": "Reads for the path of inflation.",
    }
    assert result.structured_content == accepted


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "status", "detail"),
    [
        (
            "set_kma_domain_subject",
            {"domain_id": "fda", "field": "drug", "subjects": {}},
            "POST",
            f"{DOMAINS}/fda/subject",
            409,
            "this domain's subject field is drug",
        ),
        (
            "set_kma_domain_target",
            {"domain_id": "rates", "target": "cut"},
            "POST",
            f"{DOMAINS}/rates/outcome/target",
            409,
            "the domain's target state is 'hike': its Jams and collective forecasts "
            + "are about it",
        ),
        (
            "set_kma_domain_criteria",
            {"domain_id": "rates", "criteria": ["a", "a"]},
            "POST",
            f"{DOMAINS}/rates/criteria",
            409,
            "each criterion is written once",
        ),
        (
            "archive_kma",
            {"agent_id": "a1"},
            "POST",
            f"{KMA}/archive",
            409,
            "This KMA is already archived",
        ),
        (
            "restore_kma",
            {"agent_id": "a1"},
            "POST",
            f"{KMA}/restore",
            409,
            "This KMA is not archived",
        ),
        (
            "get_kma_map_changes",
            {"agent_id": "a1", "build_id": "b1"},
            "GET",
            f"{KMA}/v2/build/b1/map-changes",
            409,
            "this build did not start from the map",
        ),
        (
            "submit_kma_build_request",
            {"request": {"workspace": "c9", "check_only": True}},
            "POST",
            REQUESTS,
            403,
            "Only a member of the workspace a request names can send it",
        ),
        (
            "list_kma_build_requests",
            {},
            "GET",
            REQUESTS,
            401,
            "Sign in to take part",
        ),
        (
            "get_kma_build_request",
            {"request_id": "r9"},
            "GET",
            f"{REQUESTS}/r9",
            403,
            "Only the request's owner or a platform admin",
        ),
        (
            "accept_kma_build_brief",
            {"request_id": "r1", "perspective": "p", "brief": "b"},
            "POST",
            f"{REQUESTS}/r1/brief",
            409,
            "accept a brief only for a perspective the request gave none",
        ),
    ],
)
async def test_a_new_build_tool_passes_on_crowdsmarts_refusal(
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
