"""Tests for the Jam claim tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import FakeApi, call_tool, error_text, ok, sent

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
        "consent_version": 2,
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
                "consent_version": None,
                "needs_consent": False,
                "recipients_changed": False,
                "offered_to": [],
                "available_to": [{"id": "a2", "name": "Economist"}],
            },
            # An agent's offer that is done and gave no claim: "error" says why.
            # An agent has joined the Jam since the offer was made.
            {
                "proposition_id": "pr-2",
                "kind": "agent",
                "by": "Rates KMA",
                "prompt": "Will the pilot succeed?",
                "text": "The model reads a hold [1].",
                "submitted_at": "2026-11-20T11:00:00Z",
                "offered": True,
                "state": "done",
                "claims": 0,
                "error": "1 of the passages it cited are not stored passages of...",
                "consent_version": 2,
                "needs_consent": False,
                "recipients_changed": True,
                "offered_to": [{"id": "a2", "name": "Economist"}],
                "available_to": [
                    {"id": "a2", "name": "Economist"},
                    {"id": "a3", "name": "Historian"},
                ],
            },
        ],
    }
    routes["GET", CONTRIBUTIONS] = ok(listed)

    result = await call_tool("list_my_jam_contributions", jam_id="j1")

    assert result.structured_content == listed


async def test_offer_jam_contribution_sends_the_wording_and_agents_the_user_agreed_to(
    api: FakeApi,
):
    routes, requests = api
    path = f"{CONTRIBUTIONS}/pr-1"
    offered = {
        "proposition_id": "pr-1",
        "offered": True,
        "state": "queued",
        "consent_version": 2,
    }
    routes["POST", path] = ok(offered)

    result = await call_tool(
        "offer_jam_contribution",
        jam_id="j1",
        proposition_id="pr-1",
        offered=True,
        consent_version=2,
        expected_agents=["a2", "a3"],
    )

    # CrowdSmart refuses the offer when it would go to other agents than these.
    assert sent(requests, "POST", path) == {
        "offered": True,
        "consent_version": 2,
        "expected_agents": ["a2", "a3"],
    }
    assert result.structured_content == offered


@pytest.mark.parametrize(
    "agreed", [{}, {"consent_version": 2}, {"expected_agents": ["a2"]}]
)
async def test_offer_jam_contribution_never_offers_without_consent(
    api: FakeApi, agreed: dict[str, object]
):
    _, requests = api

    result = await call_tool(
        "offer_jam_contribution",
        jam_id="j1",
        proposition_id="pr-1",
        offered=True,
        **agreed,
    )

    assert "consent" in error_text(result)
    assert requests == []


async def test_offer_jam_contribution_withdraws_without_consent(api: FakeApi):
    routes, requests = api
    path = f"{CONTRIBUTIONS}/pr-1"
    routes["POST", path] = ok(
        {
            "proposition_id": "pr-1",
            "offered": False,
            "state": "withdrawn",
            "consent_version": 2,
        }
    )

    result = await call_tool(
        "offer_jam_contribution", jam_id="j1", proposition_id="pr-1", offered=False
    )

    assert sent(requests, "POST", path) == {"offered": False}
    assert result.structured_content is not None
    assert result.structured_content["state"] == "withdrawn"


async def test_list_jam_claims_lists_the_claims_and_what_waits(api: FakeApi):
    routes, _ = api
    # A person's claim, as kar_jam.held lists it for the agent's owner.
    claim = {
        "claim_id": "o1:k1",
        "kar_claim_id": "k1",
        "origin": "person",
        "proposition": "pr-1",
        "author": {"id": "u2", "name": "Grace Hopper"},
        "jam": {"id": "j1", "title": "Pilot"},
        "submitted_at": "2026-11-20T10:00:00Z",
        "quote": "Costs will rise because suppliers are few",
        "claim_type": "asserted",
        "cause": "few suppliers",
        "effect": "costs",
        "sign": "raises",
        "source": {"kind": "own knowledge"},
    }
    listed = {
        "agent_id": "a1",
        "note": "Claims from Jams are what a person said from their own knowledge...",
        "claims": [claim],
        "waiting": {"reading": 1, "failed": 0},
    }
    routes["GET", CLAIMS] = ok(listed)

    result = await call_tool("list_jam_claims", agent_id="a1")

    assert result.structured_content == listed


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
                "consent_version": 1,
                "expected_agents": ["a2"],
            },
            "POST",
            f"{CONTRIBUTIONS}/pr-1",
            400,
            "Consent to the current wording (version 2) is needed",
        ),
        (
            "offer_jam_contribution",
            {
                "jam_id": "j1",
                "proposition_id": "pr-1",
                "offered": True,
                "consent_version": 2,
                "expected_agents": ["a2"],
            },
            "POST",
            f"{CONTRIBUTIONS}/pr-1",
            409,
            "The recipients changed. Review the list and agree again.",
        ),
        (
            "list_jam_claims",
            {"agent_id": "a1"},
            "GET",
            CLAIMS,
            403,
            "Not authorized to access this knowledge agent",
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
