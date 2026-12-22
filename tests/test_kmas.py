"""Tests for the KMA tools that read, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent
from tests.kma_fixtures import (
    ASSUMPTION,
    DOMAINS,
    KMA,
    KMAS,
    OUTCOME,
    domain_summary,
    kma_summary,
)

pytestmark = pytest.mark.anyio


async def test_list_kma_domains_marks_yours(api: FakeApi):
    routes, _ = api
    routes["GET", DOMAINS] = ok(
        {
            "domains": [
                domain_summary("rates", USER_ID, ["a1"]),
                domain_summary("fda", "someone-else", []),
            ]
        }
    )

    result = await call_tool("list_kma_domains")

    domains = result.structured_content["domains"]
    assert [(d["id"], d["yours"], d["kma_ids"]) for d in domains] == [
        ("rates", True, ["a1"]),
        ("fda", False, []),
    ]


async def test_get_kma_domain_summarizes_the_base_rate_table(api: FakeApi):
    routes, _ = api
    base_rate = {
        "table": {"table_id": "t", "version": "1", "rows": [{"row_id": "E1"}] * 40},
        "rules": [{"id": "r_all", "when": {"x": ["a"]}, "quantity": "q"}],
        "cell_fields": {},
        "theta_grid": {"t1": 0.5},
    }
    case = {
        "case_id": "c1",
        "title": "October",
        "question": "Hike, hold or cut?",
        "as_of": "2026-10-26",
        "profile": {"with_mpr": True},
        "bindings": {},
        "resolution_criterion": "The press release.",
        "practice": True,
        "resolution": None,
        "unscored": None,
    }
    routes["GET", f"{DOMAINS}/rates"] = ok(
        {
            "domain": {
                "id": "rates",
                "name": "Rates",
                "owner": USER_ID,
                "outcome": OUTCOME,
                "profile_fields": {},
                "template_fields": [],
                "base_rate": base_rate,
                "description": "d",
            },
            "cases": {"c1": case},
            "kmas": ["a1", "a2"],
            "active": ["a1"],
            "archived": ["a2"],
            "resolved_at": {},
            "criteria": ["Is the labour market cooling?"],
        }
    )

    result = await call_tool("get_kma_domain", domain_id="rates")

    content = result.structured_content
    assert content["yours"] is True
    assert content["criteria"] == ["Is the labour market cooling?"]
    assert content["kma_ids"] == ["a1", "a2"]
    assert content["active_kma_ids"] == ["a1"]
    assert content["archived_kma_ids"] == ["a2"]
    assert content["cases"][0]["as_of_history"] == []
    assert content["base_rate"] == {
        "table_id": "t",
        "version": "1",
        "rows": 40,
        "rules": base_rate["rules"],
        "cell_fields": {},
    }
    assert content["subject_field"] is None
    assert content["cases"][0]["practice"] is True
    assert content["cases"][0]["not_scored"] is None
    assert content["cases"][0]["resolved_at"] is None


async def test_get_kma_domain_gives_the_position_a_correction_replaces(api: FakeApi):
    routes, _ = api

    def case(case_id: str, resolution: dict[str, object] | None) -> dict[str, object]:
        return {
            "case_id": case_id,
            "title": case_id,
            "question": "q",
            "as_of": "2026-10-26",
            "profile": {},
            "resolution_criterion": "r",
            "resolution": resolution,
            "unscored": None,
        }

    corrected: dict[str, object] = {
        "state": "hold",
        "source": "s",
        "date": "2026-10-28",
        "by": USER_ID,
        "seq": 12,
        "corrects": 7,
        "reason": "misread",
    }
    replaced: list[object] = [
        {
            "state": "hike",
            "source": "s",
            "date": "2026-10-28",
            "by": USER_ID,
            "seq": 7,
            "replaced_at": 12,
            "replaced_by": USER_ID,
            "reason": "misread",
            "retracted": False,
        }
    ]
    routes["GET", f"{DOMAINS}/rates"] = ok(
        {
            "domain": {
                "id": "rates",
                "name": "Rates",
                "owner": USER_ID,
                "outcome": OUTCOME,
                "profile_fields": {},
            },
            "cases": {
                "c1": {**case("c1", corrected), "resolution_history": replaced},
                "c2": case("c2", None),
            },
            "kmas": [],
            "resolved_at": {"c1": 12},
        }
    )

    result = await call_tool("get_kma_domain", domain_id="rates")

    resolved, still_open = result.structured_content["cases"]
    assert (resolved["resolved_at"], resolved["resolution"]) == (12, corrected)
    assert resolved["resolution_history"] == replaced
    assert still_open["resolved_at"] is None
    assert still_open["resolution_history"] == []


def kmas_listed(request: httpx2.Request) -> httpx2.Response:
    """The caller's KMAs of every community, archived or not as the request asks."""
    if request.url.params.get("archived") == "true":
        held = {"action": "archive", "by": USER_ID, "at": "2026-11-21T10:00:00"}
        agents = [
            kma_summary("a9", document_count=0, archived=held),
            # Deactivated in the app's agent list: no record of who, when or why.
            kma_summary("a8"),
        ]
        return ok({"agents": agents})
    offer = {"from": USER_ID, "to": "u2", "by": USER_ID}
    return ok(
        {
            "agents": [
                kma_summary(document_count=3, transfer_offer=offer),
                kma_summary("a2", community_id="c2"),
            ]
        }
    )


async def test_list_kmas_finds_each_community_and_domain(api: FakeApi):
    routes, requests = api
    routes["GET", DOMAINS] = ok({"domains": [domain_summary("rates", USER_ID, ["a1"])]})
    routes["GET", KMAS] = kmas_listed

    result = await call_tool("list_kmas")

    assert result.structured_content == {
        "kmas": [
            {
                "id": "a1",
                "name": "Rates KMA",
                "community_id": "c1",
                "domain_id": "rates",
                "documents": 3,
                "created_at": "2026-11-09T00:00:00",
                "transfer_offer": {"from": USER_ID, "to": "u2", "by": USER_ID},
            },
            {
                "id": "a2",
                "name": "Rates KMA",
                "community_id": "c2",
                "domain_id": None,
                "documents": 1,
                "created_at": "2026-11-09T00:00:00",
            },
        ]
    }
    # One list for every community, and nothing asked about the account.
    assert sorted(r.url.path for r in requests) == sorted([KMAS, DOMAINS])
    (listed,) = [r for r in requests if r.url.path == KMAS]
    assert dict(listed.url.params) == {}


async def test_list_kmas_lists_the_archived_kmas_instead(api: FakeApi):
    routes, requests = api
    routes["GET", DOMAINS] = ok({"domains": [domain_summary("rates", USER_ID, ["a9"])]})
    routes["GET", KMAS] = kmas_listed

    result = await call_tool("list_kmas", archived=True)

    assert result.structured_content is not None
    kma, deactivated = result.structured_content["kmas"]
    assert (kma["id"], kma["domain_id"]) == ("a9", "rates")
    assert kma["archived"]["action"] == "archive"
    assert "archived" not in deactivated
    (listed,) = [r for r in requests if r.url.path == KMAS]
    assert dict(listed.url.params) == {"archived": "true"}


async def test_get_kma_forecast_before_a_model_is_published(api: FakeApi):
    routes, _ = api
    routes["GET", f"{KMA}/v2/cases/c1/belief"] = ok({"published": False})

    result = await call_tool("get_kma_forecast", agent_id="a1", case_id="c1")

    assert result.structured_content == {"published": False}


READ_COVERAGE = {
    "calls": 5,
    "accepted": 2,
    "not_stated": 1,
    "off_subject": 0,
    "rejected": 1,
    "failed": 1,
    "waiting": 0,
}


COUNTED_ONCE: dict[str, object] = {
    "rule": "decision 7",
    "dropped": [],
    "opposite": [],
    "near": [],
}


# kma_v2_definition_warning.warnings: one definition of three is marked.
DEFINITION_WARNINGS: dict[str, object] = {
    "reader": True,
    "variables": {
        "tone": {"states": {"hawkish": "opinion"}, "why": "No line is drawn."}
    },
    "checked": 2,
    "waiting": 1,
    "failed": 0,
}


def belief(**fields: object) -> dict[str, object]:
    """A case's forecast as GET .../v2/cases/{case_id}/belief returns it.

    This is kma_v2_build.belief_with for a KMA with the default switches
    (count_once on), with what the route adds: each perspective's support, the
    definition warnings and the assumptions.
    """
    reading = {
        "variable": "inflation",
        "passage": "d1#0",
        "likelihood": {"rising": 3.0},
        "source_id": "d1",
        "quote": "prices rose",
        "call": "k1",
    }
    return {
        "published": True,
        "definition_version": 2,
        "domain": "rates",
        "case": {"case_id": "c1"},
        "base_rate": {"source": "elicited"},
        "admission": [],
        "perspectives": [
            {
                "perspective": "p_main",
                "evidence": [reading],
                "support": {"inflation": {"documents": 1, "readings": {"rising": 1}}},
            }
        ],
        "average": {"hike": 0.6, "hold": 0.4},
        "facts": [],
        "readings_waiting": 0,
        "readings_failed": 1,
        "failed_calls": ["k2"],
        "readings_rejected": [],
        "read_coverage": READ_COVERAGE,
        "duplicate_passages": {"d2#0": "d1#0"},
        "complete": False,
        "counted_once": COUNTED_ONCE,
        "definition_warnings": DEFINITION_WARNINGS,
        "assumptions": [ASSUMPTION],
        **fields,
    }


async def test_get_kma_forecast_keeps_what_the_forecast_rests_on(api: FakeApi):
    routes, _ = api
    routes["GET", f"{KMA}/v2/cases/c1/belief"] = ok(belief())

    result = await call_tool("get_kma_forecast", agent_id="a1", case_id="c1")

    content = result.structured_content
    assert content is not None
    assert content["assumptions"] == [ASSUMPTION]
    assert content["read_coverage"] == READ_COVERAGE
    assert content["definition_version"] == 2
    assert content["counted_once"] == COUNTED_ONCE
    assert content["duplicate_passages"] == {"d2#0": "d1#0"}
    assert content["definition_warnings"] == DEFINITION_WARNINGS
    assert content["perspectives"][0]["support"] == {
        "inflation": {"documents": 1, "readings": {"rising": 1}}
    }
    # The pool and the reliability weights appear only with their switches.
    assert "pool" not in content
    assert "reliability" not in content
    assert "case" not in content


async def test_get_kma_forecast_shows_the_pool_and_the_reliability_weights(
    api: FakeApi,
):
    routes, _ = api
    pool = {"used": True, "precision": [1.2, 0.8], "why": None, "confidence_bits": 0.4}
    weights = {"person:u2": 0.7}
    routes["GET", f"{KMA}/v2/cases/c1/belief"] = ok(
        belief(pool=pool, reliability=weights)
    )

    result = await call_tool("get_kma_forecast", agent_id="a1", case_id="c1")

    content = result.structured_content
    assert content is not None
    assert content["pool"] == pool
    assert content["reliability"] == weights


async def test_get_kma_forecast_shows_what_a_correction_names(api: FakeApi):
    routes, _ = api
    corrections = {"set_aside": [{"call": "k7"}], "owner": [], "retried": []}
    withdrawn = [{"perspective": "p_main", "documents": ["d0"], "note": "n"}]
    routes["GET", f"{KMA}/v2/cases/c1/belief"] = ok(
        belief(reading_corrections=corrections, withdrawn_sources=withdrawn)
    )

    result = await call_tool("get_kma_forecast", agent_id="a1", case_id="c1")

    content = result.structured_content
    assert content["perspectives"][0]["evidence"][0]["call"] == "k1"
    assert content["failed_calls"] == ["k2"]
    assert content["reading_corrections"] == corrections
    assert content["withdrawn_sources"] == withdrawn


async def test_get_kma_forecast_gives_null_for_no_correction(api: FakeApi):
    routes, _ = api
    routes["GET", f"{KMA}/v2/cases/c1/belief"] = ok(belief())

    result = await call_tool("get_kma_forecast", agent_id="a1", case_id="c1")

    content = result.structured_content
    assert content["reading_corrections"] is None
    assert content["withdrawn_sources"] is None


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "body"),
    [
        (
            "get_kma_scoreboard",
            {"domain_id": "rates"},
            "GET",
            f"{DOMAINS}/rates/scoreboard",
            None,
        ),
        ("get_kma_model", {"agent_id": "a1"}, "GET", f"{KMA}/v2/model", None),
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


async def test_list_kma_case_jams_lists_the_jams_of_a_case(api: FakeApi):
    routes, _ = api
    # A Jam as kma_v2_collective.jams records it, with its page.
    jams = [
        {
            "jam_id": "j1",
            "case_id": "c1",
            "title": "October (c1)",
            "created_by": USER_ID,
            "domain": "rates",
            "passes": 2,
            "url": "https://collectivereasoningcommons.com/jam/j1",
        }
    ]
    routes["GET", f"{DOMAINS}/rates/cases/c1/jams"] = ok({"jams": jams})

    result = await call_tool("list_kma_case_jams", domain_id="rates", case_id="c1")

    assert result.structured_content == {"jams": jams}


async def test_get_kma_gain_report_passes_the_assumptions_through(api: FakeApi):
    routes, requests = api
    # The top of kma_v2_gain.report, with the assumptions that the route adds.
    report: dict[str, object] = {
        "domain": "rates",
        "name": "Rates",
        "states": ["hike", "hold", "cut"],
        "sources": {},
        "recorded_from": "2026-11-21",
        "freezes": [],
        "not_measured": [{"case_id": "c0", "agent": "a1", "frozen_at": "2026-10-01"}],
        "calibration": {"perspectives": {}, "kmas": {}, "domain": {"k": None}},
        "group_test": {"kmas": {}, "domain": {"panel_k": None, "members_k": {}}},
        "domain_cases": [],
        "panel_pool": None,
        "assumptions": [ASSUMPTION],
    }
    routes["GET", f"{DOMAINS}/rates/gain"] = ok(report)

    result = await call_tool("get_kma_gain_report", domain_id="rates", strengths=False)

    assert requests[-1].url.params["strengths"] == "false"
    assert result.structured_content == report


async def test_get_kma_ledger_asks_for_the_replays_only_when_told(api: FakeApi):
    routes, requests = api
    ledger = {
        "domain": "rates",
        "name": "Rates",
        "states": ["hike", "hold", "cut"],
        "config": {"sha256": "f" * 64, "status": "proposed", "unit": "bits"},
        "forecasters": {
            "kma:a1": {
                "scored": 1,
                "total_bits": 0.51,
                "mean_bits": 0.51,
                "slope_bits_per_case": None,
                "curve": [0.51],
            }
        },
        "comparisons": {},
        "cases": [
            {
                "case_id": "c1",
                "as_of": "2026-10-26",
                "outcome": "hold",
                "bits": {"uniform": 1.584963, "kma:a1": 0.51},
            }
        ],
        "replay": None,
        "learning_off_errors": None,
        "assumptions": [ASSUMPTION],
    }
    routes["GET", f"{DOMAINS}/rates/ledger"] = ok(ledger)

    result = await call_tool("get_kma_ledger", domain_id="rates")

    assert dict(requests[-1].url.params) == {"replay": "false", "learning_off": "false"}
    assert result.structured_content == ledger

    _ = await call_tool("get_kma_ledger", domain_id="rates", replay=True)

    assert requests[-1].url.params["replay"] == "true"


async def test_a_kma_read_reports_a_domain_that_does_not_exist(api: FakeApi):
    routes, _ = api
    routes["GET", f"{DOMAINS}/nope/ledger"] = httpx2.Response(
        409, json={"detail": "unknown domain nope"}
    )

    result = await call_tool("get_kma_ledger", domain_id="nope")

    assert error_text(result).endswith("409: unknown domain nope")
