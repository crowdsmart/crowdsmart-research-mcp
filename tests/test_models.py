"""Tests for the model tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import FakeApi, call_tool, error_text, ok, sent

pytestmark = pytest.mark.anyio

RUNS = "/api/bbm/runs"

VERSION = {
    "id": "v1",
    "version_id": "v1",
    "bbm_id": "m1",
    "model_id": "m1",
    "version_number": 3,
    "status": "released",
    "checksum": "c" * 64,
    "schema_version": "bbm.v1",
    "payload": {
        "nodes": [
            {"semantic_key": "rain", "states": ["yes", "no"]},
            {"semantic_key": "wet_grass", "states": ["yes", "no"]},
        ],
        "edges": [{"source_key": "rain", "target_key": "wet_grass"}],
        "factors": [
            {
                "node_key": "rain",
                "parent_keys": [],
                "distribution": [{"given": {}, "p": {"yes": 0.2, "no": 0.8}}],
            }
        ],
        "bindings": [],
    },
    "validation": [{"check_name": "acyclic", "passed": True}],
}


def receipt(**fields: object) -> dict[str, object]:
    """A run's receipt as the API returns it."""
    return {
        "run_id": "r1",
        "mode": "posterior",
        "status": "succeeded",
        "error": None,
        "evidence": {"wet_grass": "yes"},
        "interventions": {},
        "posteriors": {
            "rain": {"yes": 0.7, "no": 0.3},
            "wet_grass": {"yes": 1.0, "no": 0.0},
        },
        "diagnostics": {"assignments_scored": 2},
        "version_id": "v1",
        "model_id": "m1",
        "version_number": 3,
        "checksum": "c" * 64,
        "engine_version": "enumerate.log.v2",
        "request_key": "k1",
        "created_at": "2026-11-12T20:00:00Z",
        "finished_at": "2026-11-12T20:00:01Z",
        **fields,
    }


async def test_run_model_sends_the_version_evidence_and_request_key(api: FakeApi):
    routes, requests = api
    routes["POST", RUNS] = ok(receipt(replayed=False))

    result = await call_tool(
        "run_model", version_id="v1", evidence={"wet_grass": "yes"}, request_key="k1"
    )

    assert sent(requests, "POST", RUNS) == {
        "version_id": "v1",
        "evidence": {"wet_grass": "yes"},
        "request_key": "k1",
    }
    assert result.structured_content == receipt(replayed=False)


async def test_run_model_without_a_request_key_returns_the_key_crowdsmart_made(
    api: FakeApi,
):
    routes, requests = api
    made = receipt(evidence={}, request_key="made-by-crowdsmart", replayed=False)
    routes["POST", RUNS] = ok(made)

    result = await call_tool("run_model", version_id="v1")

    assert sent(requests, "POST", RUNS) == {"version_id": "v1", "evidence": {}}
    assert result.structured_content == made


async def test_run_model_names_a_version_by_its_model_and_number(api: FakeApi):
    routes, requests = api
    routes["POST", RUNS] = ok(receipt(replayed=False))

    _ = await call_tool(
        "run_model", model_id="m1", version_number=3, evidence={"wet_grass": "yes"}
    )

    assert sent(requests, "POST", RUNS) == {
        "model_id": "m1",
        "version_number": 3,
        "evidence": {"wet_grass": "yes"},
    }


async def test_run_model_sends_interventions(api: FakeApi):
    routes, requests = api
    what_if = receipt(mode="what-if", interventions={"rain": "yes"}, replayed=False)
    routes["POST", RUNS] = ok(what_if)

    result = await call_tool(
        "run_model",
        version_id="v1",
        evidence={"wet_grass": "yes"},
        interventions={"rain": "yes"},
    )

    assert sent(requests, "POST", RUNS) == {
        "version_id": "v1",
        "evidence": {"wet_grass": "yes"},
        "interventions": {"rain": "yes"},
    }
    assert result.structured_content == what_if


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"version_id": "v1", "model_id": "m1", "version_number": 3},
        {"version_id": "v1", "version_number": 3},
        {"model_id": "m1"},
        {"version_number": 3},
    ],
)
@pytest.mark.parametrize("tool", ["run_model", "get_model_version"])
async def test_a_version_is_named_in_exactly_one_way(
    api: FakeApi, tool: str, arguments: dict[str, object]
):
    _, requests = api

    result = await call_tool(tool, **arguments)

    assert "version_id, or model_id with version_number" in error_text(result)
    assert requests == []


async def test_run_model_returns_a_replayed_receipt_unchanged(api: FakeApi):
    routes, _ = api
    routes["POST", RUNS] = ok(receipt(replayed=True))

    result = await call_tool(
        "run_model", version_id="v1", evidence={"wet_grass": "yes"}, request_key="k1"
    )

    assert result.structured_content == receipt(replayed=True)


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (422, "Evidence/interventions have probability zero under this BBM"),
        (422, "Unknown nodes in evidence/interventions: ['snow']"),
        (400, "This request key was already used for a different run"),
        (400, "Inference is allowed only on released BBM versions"),
        (404, "BBM version not found"),
        (409, "This model belongs to a Knowledge Agent's adaptive learning"),
    ],
)
async def test_run_model_errors_reach_the_client(
    api: FakeApi, status: int, detail: str
):
    routes, _ = api
    routes["POST", RUNS] = httpx2.Response(status, json={"detail": detail})

    result = await call_tool("run_model", version_id="v1", evidence={"rain": "no"})

    assert error_text(result).endswith(f"CrowdSmart API error {status}: {detail}")


async def test_get_model_version_returns_the_version_unchanged(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/bbm/versions/v1"] = ok(VERSION)

    result = await call_tool("get_model_version", version_id="v1")

    assert [r.url.path for r in requests] == ["/api/bbm/versions/v1"]
    assert result.structured_content == VERSION


async def test_get_model_version_names_a_version_by_its_model_and_number(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", "/api/bbm/models/m1/versions/3"] = ok(VERSION)

    result = await call_tool("get_model_version", model_id="m1", version_number=3)

    assert [r.url.path for r in requests] == ["/api/bbm/models/m1/versions/3"]
    assert result.structured_content == VERSION


async def test_get_model_version_reports_a_learned_model(api: FakeApi):
    routes, _ = api
    detail = (
        "This model belongs to a Knowledge Agent's adaptive learning and is not "
        + "served here; use that agent's learning routes"
    )
    routes["GET", "/api/bbm/versions/v1"] = httpx2.Response(
        409, json={"detail": detail}
    )

    result = await call_tool("get_model_version", version_id="v1")

    assert error_text(result).endswith(f"CrowdSmart API error 409: {detail}")


async def test_get_model_run_returns_the_receipt_unchanged(api: FakeApi):
    routes, requests = api
    routes["GET", f"{RUNS}/r1"] = ok(receipt())

    result = await call_tool("get_model_run", run_id="r1")

    assert [r.url.path for r in requests] == [f"{RUNS}/r1"]
    assert result.structured_content == receipt()


async def test_list_models_lists_the_models_of_one_jam(api: FakeApi):
    routes, requests = api
    # A model row with its version summaries (BbmRepository.list_models_for_jam).
    listed = {
        "models": [
            {
                "id": "m1",
                "name": "Pilot model",
                "community_id": "c1",
                "owner_id": "user-1",
                "origin_jam_id": "j1",
                "versions": [
                    {
                        "id": "v1",
                        "version_number": 3,
                        "status": "released",
                        "checksum": "c" * 64,
                        "published_at": "2026-11-12T19:00:00Z",
                        "created_at": "2026-11-12T18:00:00Z",
                        "node_count": 2,
                        "edge_count": 1,
                    }
                ],
            }
        ]
    }
    routes["GET", "/api/bbm/models"] = ok(listed)

    result = await call_tool("list_models", jam_id="j1")

    assert dict(requests[-1].url.params) == {"origin_jam_id": "j1"}
    assert result.structured_content == listed


async def test_list_models_reports_a_jam_it_cannot_list(api: FakeApi):
    routes, _ = api
    routes["GET", "/api/bbm/models"] = httpx2.Response(
        400, json={"detail": "origin_jam_id is required"}
    )

    result = await call_tool("list_models", jam_id="j1")

    assert error_text(result).endswith("400: origin_jam_id is required")
