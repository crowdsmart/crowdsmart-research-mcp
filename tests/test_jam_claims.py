"""Tests for the Jam claim tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent

pytestmark = pytest.mark.anyio

CONTRIBUTIONS = "/api/kar/jams/j1/contributions"
CLAIMS = "/api/knowledge-agents/a1/kar/jam-claims"


async def test_list_my_jam_contributions_returns_the_consent_wording_unchanged(
    api: FakeApi,
):
    routes, _ = api
    # The route's reply: the wording of both kinds, its version, the contributions.
    listed = {
        "jam_id": "j1",
        "consent": {
            "person": "I offer this contribution to the Knowledge Agents that took...",
            "agent": "As this Knowledge Agent's owner, I offer the passages it cited...",
        },
        "consent_version": 1,
        "contributions": [
            {
                "proposition_id": "pr-1",
                "kind": "person",
                "by": "Ada Lovelace",
                "prompt": "Will the pilot succeed?",
                "text": "Costs will rise because suppliers are few.",
                "submitted_at": "2026-11-20T10:00:00Z",
                "offered": False,
                "state": None,
                "claims": None,
                "error": None,
                "offered_to": [{"id": "a2", "name": "Economist"}],
            }
        ],
    }
    routes["GET", CONTRIBUTIONS] = ok(listed)

    result = await call_tool("list_my_jam_contributions", jam_id="j1")

    assert result.structured_content == listed


async def test_offer_jam_contribution_sends_the_version_the_user_agreed_to(
    api: FakeApi,
):
    routes, requests = api
    path = f"{CONTRIBUTIONS}/pr-1"
    offered = {"proposition_id": "pr-1", "offered": True, "state": "queued"}
    routes["POST", path] = ok(offered)

    result = await call_tool(
        "offer_jam_contribution",
        jam_id="j1",
        proposition_id="pr-1",
        offered=True,
        consent_version=1,
    )

    assert sent(requests, "POST", path) == {"offered": True, "consent_version": 1}
    assert result.structured_content == offered


async def test_offer_jam_contribution_never_offers_without_consent(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "offer_jam_contribution", jam_id="j1", proposition_id="pr-1", offered=True
    )

    assert "consent" in error_text(result)
    assert requests == []


async def test_offer_jam_contribution_withdraws_without_consent(api: FakeApi):
    routes, requests = api
    path = f"{CONTRIBUTIONS}/pr-1"
    routes["POST", path] = ok(
        {"proposition_id": "pr-1", "offered": False, "state": "withdrawn"}
    )

    result = await call_tool(
        "offer_jam_contribution", jam_id="j1", proposition_id="pr-1", offered=False
    )

    assert sent(requests, "POST", path) == {"offered": False}
    assert result.structured_content is not None
    assert result.structured_content["state"] == "withdrawn"


def claim(state: str = "proposed") -> dict[str, object]:
    """A person's claim as kar_jam.proposals lists it for an agent's owner."""
    decision = None
    if state != "proposed":
        decision = {
            "reason": "It matches the filings.",
            "by_user": USER_ID,
            "at": "2026-11-22T09:00:00Z",
        }
    return {
        "claim_id": "o1:k1",
        "kar_claim_id": "k1",
        "origin": "person",
        "proposition": "pr-1",
        "author": {"id": "u2", "name": "Grace Hopper"},
        "jam": {"id": "j1", "title": "Pilot"},
        "submitted_at": "2026-11-20T10:00:00Z",
        "quote": "Costs will rise because suppliers are few",
        "claim_type": "asserted",
        "source": {"kind": "own knowledge"},
        "state": state,
        "decision": decision,
    }


async def test_list_jam_claims_lists_the_claims_and_what_waits(api: FakeApi):
    routes, _ = api
    listed = {
        "agent_id": "a1",
        "note": "Claims from Jams are what a person said from their own knowledge...",
        "claims": [claim(), claim("accepted")],
        "waiting": {"reading": 1, "failed": 0},
    }
    routes["GET", CLAIMS] = ok(listed)

    result = await call_tool("list_jam_claims", agent_id="a1")

    assert result.structured_content == listed


async def test_decide_jam_claim_sends_the_owners_decision_and_reason(api: FakeApi):
    routes, requests = api
    decided = {
        "decision": {
            "agent_id": "a1",
            "claim_id": "o1:k1",
            "decision": "accept",
            "reason": "It matches the filings.",
            "by_user": USER_ID,
        },
        "map": "started",
    }
    routes["POST", f"{CLAIMS}/decide"] = ok(decided)

    result = await call_tool(
        "decide_jam_claim",
        agent_id="a1",
        claim_id="o1:k1",
        decision="accept",
        reason="It matches the filings.",
    )

    assert sent(requests, "POST", f"{CLAIMS}/decide") == {
        "claim_id": "o1:k1",
        "decision": "accept",
        "reason": "It matches the filings.",
    }
    assert result.structured_content == decided


@pytest.mark.parametrize(
    "arguments",
    [
        {"claim_id": "o1:k1", "decision": "accept", "reason": ""},
        {"claim_id": "o1:k1", "decision": "maybe", "reason": "r"},
        {"claim_id": "", "decision": "reject", "reason": "r"},
    ],
)
async def test_decide_jam_claim_needs_a_decision_and_a_reason(
    api: FakeApi, arguments: dict[str, object]
):
    _, requests = api

    result = await call_tool("decide_jam_claim", agent_id="a1", **arguments)

    assert result.is_error
    assert requests == []


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "status", "detail"),
    [
        (
            "list_my_jam_contributions",
            {"jam_id": "j1"},
            "GET",
            CONTRIBUTIONS,
            403,
            "No access to this jam",
        ),
        (
            "offer_jam_contribution",
            {"jam_id": "j1", "proposition_id": "pr-9", "offered": False},
            "POST",
            f"{CONTRIBUTIONS}/pr-9",
            403,
            "Only its author may offer or withdraw a contribution",
        ),
        (
            "offer_jam_contribution",
            {
                "jam_id": "j1",
                "proposition_id": "pr-1",
                "offered": True,
                "consent_version": 0,
            },
            "POST",
            f"{CONTRIBUTIONS}/pr-1",
            400,
            "Consent to the current wording (version 1) is needed",
        ),
        (
            "list_jam_claims",
            {"agent_id": "a1"},
            "GET",
            CLAIMS,
            403,
            "Not authorized to access this knowledge agent",
        ),
        (
            "decide_jam_claim",
            {"agent_id": "a1", "claim_id": "x", "decision": "reject", "reason": "r"},
            "POST",
            f"{CLAIMS}/decide",
            404,
            "No such claim is proposed to this Knowledge Agent",
        ),
    ],
)
async def test_a_jam_claim_tool_passes_on_crowdsmarts_refusal(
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
