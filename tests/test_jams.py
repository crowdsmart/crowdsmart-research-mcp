"""Tests for the Jam tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent

pytestmark = pytest.mark.anyio

JAM = "/api/jams/j1"


def prompt(
    order: int, kind: str, text: str, requires_probability: bool, min_length: int = 0
) -> dict[str, object]:
    """A Jam prompt as GET /api/jams/{id}/questions returns it."""
    return {
        "id": f"p{order}",
        "collaboration_id": "j1",
        "text": text,
        "prompt_type": kind,
        "description": "",
        "order_index": order,
        "require_probability": requires_probability,
        "require_reasoning": True,
        "min_reasoning_length": min_length,
        "max_reasoning_length": 2000,
        "enable_beta_sampling": True,
    }


QUESTIONS = {
    "jam_id": "j1",
    "is_multi_prompt": True,
    "question_count": 2,
    "questions": [
        prompt(1, "qualitative", "What would change your mind?", False),
        prompt(0, "prediction", "Will the pilot succeed?", True, min_length=20),
    ],
}


def jam(creator_id: str = USER_ID, status: str = "active") -> dict[str, object]:
    """A Jam as GET /api/jams/{id} returns it."""
    return {
        "jam_id": "j1",
        "title": "Pilot",
        "description": "Should we expand the pilot?",
        "status": status,
        "creator_id": creator_id,
        "creator_name": "Ada Lovelace",
        "created_at": "2026-10-20T00:00:00",
        "selected_agents": ["a1"],
        "invited_emails": ["grace@example.com"],
        "prompts": [],
        "as_of": None,
    }


def listed_jam(
    jam_id: str,
    kind: str,
    public: bool,
    creator: str = "Grace Hopper",
    status: str = "active",
) -> dict[str, object]:
    """A Jam as GET /api/collaborations/active lists it."""
    return {
        "id": jam_id,
        "title": f"Pilot {jam_id}",
        "description": "Should we expand the pilot?",
        "status": status,
        "created_at": "2026-10-20",
        "template_id": None,
        "creator_id": USER_ID if kind == "created" else "u2",
        "is_public": public,
        "folder_id": None,
        "community_id": "c1",
        "type": kind,
        "can_join": kind == "public",
        "is_creator": kind == "created",
        "is_contributor": kind == "contributing",
        "creator_name": creator,
    }


async def test_list_jams_trims_each_jam(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/collaborations/active"] = ok(
        {
            "collaborations": [
                listed_jam("j1", "created", public=False, creator="Ada Lovelace"),
                listed_jam("j2", "public", public=True),
                # Open to an invited person, although it is not a public Jam.
                listed_jam("j3", "public", public=False),
                # Listed because of the community, and closed to the caller.
                listed_jam("j4", "private", public=False),
                # A draft that the caller is invited to, registered in it or not.
                listed_jam("j5", "invited_pending", public=False, status="draft"),
                listed_jam("j6", "contributing", public=False),
            ],
            "summary": {
                "total": 6,
                "public": 2,
                "private": 1,
                "created": 1,
                "contributing": 1,
            },
        }
    )

    result = await call_tool("list_jams", community_id="c1")

    # One request: CrowdSmart takes the caller from the key.
    (request,) = requests
    assert dict(request.url.params) == {"community_id": "c1"}
    assert result.structured_content is not None
    jams = result.structured_content["jams"]
    assert jams[0] == {
        "id": "j1",
        "title": "Pilot j1",
        "description": "Should we expand the pilot?",
        "status": "active",
        "relation": "created",
        "creator_name": "Ada Lovelace",
        "created_at": "2026-10-20",
        "public": False,
    }
    assert [
        (jam["id"], jam["relation"], jam["status"], jam["public"]) for jam in jams[1:]
    ] == [
        ("j2", "public", "active", True),
        ("j3", "public", "active", False),
        ("j4", "private", "active", False),
        ("j5", "invited_pending", "draft", False),
        ("j6", "contributing", "active", False),
    ]


async def test_list_jams_lists_the_jams_of_every_community_by_default(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/collaborations/active"] = ok({"collaborations": []})

    result = await call_tool("list_jams")

    (request,) = requests
    assert dict(request.url.params) == {}
    assert result.structured_content == {"jams": []}


async def test_get_jam_shows_its_prompts_in_order(api: FakeApi):
    routes, _ = api
    routes["GET", JAM] = ok(jam(creator_id="u2"))
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)

    result = await call_tool("get_jam", jam_id="j1")

    assert result.structured_content == {
        "id": "j1",
        "title": "Pilot",
        "description": "Should we expand the pilot?",
        "status": "active",
        "creator_name": "Ada Lovelace",
        "as_of": None,
        "prompts": [
            {
                "order": 0,
                "type": "prediction",
                "text": "Will the pilot succeed?",
                "description": "",
                "requires_probability": True,
                "min_reasoning_length": 20,
            },
            {
                "order": 1,
                "type": "qualitative",
                "text": "What would change your mind?",
                "description": "",
                "requires_probability": False,
                "min_reasoning_length": 0,
            },
        ],
    }


async def test_get_jam_shows_the_day_its_agents_answer_as_of(api: FakeApi):
    routes, _ = api
    routes["GET", JAM] = ok({**jam(creator_id="u2"), "as_of": "2026-06-30"})
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)

    result = await call_tool("get_jam", jam_id="j1")

    assert result.structured_content is not None
    assert result.structured_content["as_of"] == "2026-06-30"


async def test_get_jam_shows_invitees_only_to_its_creator(api: FakeApi):
    routes, _ = api
    routes["GET", JAM] = ok(jam(creator_id=USER_ID))
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)

    result = await call_tool("get_jam", jam_id="j1")

    assert result.structured_content is not None
    assert result.structured_content["invited_emails"] == ["grace@example.com"]
    assert result.structured_content["agent_ids"] == ["a1"]


async def test_create_jam_sends_the_day_its_agents_answer_as_of(api: FakeApi):
    routes, requests = api
    routes["POST", "/api/jams/build-from-plan"] = ok(
        {"success": True, "jam_id": "j9", "status": "draft", "warnings": []}
    )

    _ = await call_tool(
        "create_jam", title="Pilot", prompts=[{"text": "q"}], as_of="2026-06-30"
    )

    assert sent(requests, "POST", "/api/jams/build-from-plan")["plan"]["as_of"] == (
        "2026-06-30"
    )


async def test_create_jam_refuses_an_as_of_that_is_not_a_day(api: FakeApi):
    _, requests = api

    result = await call_tool(
        "create_jam", title="Pilot", prompts=[{"text": "q"}], as_of="June 2026"
    )

    assert result.is_error
    assert requests == []


async def test_create_jam_builds_a_draft_from_the_plan(api: FakeApi):
    routes, requests = api
    built: dict[str, object] = {
        "success": True,
        "jam_id": "j9",
        "status": "draft",
        "warnings": [],
    }
    routes["POST", "/api/jams/build-from-plan"] = ok(built)

    result = await call_tool(
        "create_jam",
        title="Pilot",
        description="Should we expand the pilot?",
        decision_goal="Decide by December",
        prompts=[
            {
                "text": "Will the pilot succeed?",
                "seed_reasons": ["Strong early uptake"],
            },
            {"text": "What would change your mind?", "type": "qualitative"},
        ],
        materials=[{"name": "Pilot report", "content": "Uptake was 40%."}],
        invite_emails=["grace@example.com"],
        agent_ids=["a1"],
    )

    assert sent(requests, "POST", "/api/jams/build-from-plan") == {
        "creator_id": USER_ID,
        "plan": {
            "title": "Pilot",
            "description": "Should we expand the pilot?",
            "decision_goal": "Decide by December",
            "expected_output": "",
            "audience_notes": "",
            "assumptions": [],
            "materials": [{"name": "Pilot report", "content": "Uptake was 40%."}],
            "prompts": [
                {
                    "order": 0,
                    "prompt_type": "prediction",
                    "text": "Will the pilot succeed?",
                    "seed_reasons": ["Strong early uptake"],
                },
                {
                    "order": 1,
                    "prompt_type": "qualitative",
                    "text": "What would change your mind?",
                    "seed_reasons": [],
                },
            ],
            "invited_emails": ["grace@example.com"],
            "selected_agent_ids": ["a1"],
            "is_public": False,
            "community_id": None,
        },
    }
    assert result.structured_content == built


@pytest.mark.parametrize("send_invitations", [True, False])
async def test_launch_jam_starts_its_agents_and_invites_its_people(
    api: FakeApi, send_invitations: bool
):
    routes, requests = api
    routes["GET", JAM] = ok(jam(status="draft"))
    launched: dict[str, object] = {
        "jam_id": "j1",
        "launch_status": "launched",
        "participant_links": {},
    }
    routes["POST", f"{JAM}/launch"] = ok(launched)

    result = await call_tool(
        "launch_jam", jam_id="j1", send_invitations=send_invitations
    )

    assert sent(requests, "POST", f"{JAM}/launch") == {
        "agent_ids": ["a1"],
        "participant_emails": ["grace@example.com"],
        "send_emails": send_invitations,
        "engage_agents": True,
    }
    assert result.structured_content == launched


@pytest.mark.parametrize(
    ("stored", "message"),
    [
        (jam(creator_id="u2", status="draft"), "Only the Jam's creator can launch it"),
        (jam(status="active"), "Jam j1 is active: only a draft can be launched"),
    ],
)
async def test_launch_jam_refuses_what_the_app_would_not_allow(
    api: FakeApi, stored: dict[str, object], message: str
):
    routes, requests = api
    routes["GET", JAM] = ok(stored)

    result = await call_tool("launch_jam", jam_id="j1")

    assert message in error_text(result)
    assert all(request.method == "GET" for request in requests)


async def test_add_agents_to_jam_starts_them(api: FakeApi):
    routes, requests = api
    routes["GET", JAM] = ok(jam())
    routes["POST", f"{JAM}/activate-agents"] = ok({"status": "in_progress"})

    _ = await call_tool("add_agents_to_jam", jam_id="j1", agent_ids=["a2"])

    assert sent(requests, "POST", f"{JAM}/activate-agents") == {"agent_ids": ["a2"]}


async def test_add_agents_to_jam_is_for_its_creator(api: FakeApi):
    routes, requests = api
    routes["GET", JAM] = ok(jam(creator_id="u2"))

    result = await call_tool("add_agents_to_jam", jam_id="j1", agent_ids=["a2"])

    assert "Only the Jam's creator can add agents" in error_text(result)
    assert all(request.method == "GET" for request in requests)


async def test_get_jam_results_returns_the_summary(api: FakeApi):
    routes, requests = api
    summary: dict[str, object] = {
        "jam_id": "j1",
        "funnel": {"agents": 3, "responded": 3, "reviewers": 2, "reviews": 6},
        "prompts": [{"order": 0, "responses": 3, "mean_probability": 0.6}],
        "top_ideas": [],
    }
    routes["GET", f"{JAM}/summary"] = ok(summary)

    result = await call_tool("get_jam_results", jam_id="j1")

    assert result.structured_content == summary
    assert [request.url.path for request in requests] == [f"{JAM}/summary"]


# The replies of the routes behind get_jam_agents_waiting and get_jam_fault_line
# (agent_engagement_endpoints.agents_waiting, jam_fault_line.fault_line).
WAITING: dict[str, object] = {
    "jam_id": "j1",
    "step": "review",
    "agents": [
        {"agent_id": "a2", "name": "Economist", "why": "the review failed twice"}
    ],
    "last_activity": "2026-12-12T10:00:00+00:00",
    "working": False,
    "may_carry_on": True,
}
# Every agent has reviewed, and the work stopped before the next prompt.
STOPPED_BETWEEN_STEPS: dict[str, object] = {
    "jam_id": "j1",
    "step": "review",
    "agents": [],
    "last_activity": "2026-12-12T10:00:00+00:00",
    "working": False,
    "may_carry_on": True,
}
# The agents' part is over, or it has not started.
NOTHING_LEFT: dict[str, object] = {
    "jam_id": "j1",
    "step": None,
    "agents": [],
    "last_activity": None,
    "working": False,
    "may_carry_on": False,
}


def side(member: str, position: float) -> dict[str, object]:
    """One side of a fault line: its members and its cited reasons."""
    return {
        "members": [{"id": f"id-{member}", "name": member, "position": position}],
        "citations_within": 0,
        "reasons": [
            {
                "id": f"pr-{member}",
                "text": "Uptake is strong.",
                "author": f"id-{member}",
                "author_name": member,
                "prompt_order": 0,
                "cited": 1,
                "from_own_side": 0,
                "from_other_side": 1,
            }
        ],
        "reasons_not_cited": 0,
    }


FAULT_LINE: dict[str, object] = {
    "jam_id": "j1",
    "rule": "Each citation counts one. The two sides are the signs of...",
    "participants": 3,
    "citations": 3,
    "left_out": {"citations_of_seed_reasons": 2},
    "connected": True,
    "pieces": None,
    "fiedler_value": 1.0,
    "next_value": 3.0,
    "sides": [side("Economist", 0.7), side("Grace Hopper", -0.7)],
    "on_the_line": [{"id": "id-Ada", "name": "Ada Lovelace"}],
    "citations_across": 1,
    "why_not": None,
}
NO_FAULT_LINE: dict[str, object] = {
    **FAULT_LINE,
    "participants": 2,
    "connected": None,
    "fiedler_value": None,
    "next_value": None,
    "sides": None,
    "on_the_line": [],
    "citations_across": None,
    "why_not": "A fault line needs at least three participants who gave or cited a reason.",
}


@pytest.mark.parametrize(
    ("tool", "path", "reply"),
    [
        ("get_jam_agents_waiting", f"{JAM}/agents-waiting", WAITING),
        ("get_jam_agents_waiting", f"{JAM}/agents-waiting", STOPPED_BETWEEN_STEPS),
        ("get_jam_agents_waiting", f"{JAM}/agents-waiting", NOTHING_LEFT),
        ("get_jam_fault_line", f"{JAM}/fault-line", FAULT_LINE),
        ("get_jam_fault_line", f"{JAM}/fault-line", NO_FAULT_LINE),
    ],
)
async def test_a_jam_tool_returns_what_crowdsmart_works_out(
    api: FakeApi, tool: str, path: str, reply: dict[str, object]
):
    routes, requests = api
    routes["GET", path] = ok(reply)

    result = await call_tool(tool, jam_id="j1")

    assert result.structured_content == reply
    assert [request.url.path for request in requests] == [path]


def proposition(
    text: str,
    author: str,
    author_type: str,
    rating: float | None,
    seed: bool = False,
    citations: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """A response as GET /api/jams/{id}/propositions returns it."""
    metadata: dict[str, object] = {"jam_id": "j1"}
    if citations is not None:
        metadata["citations"] = citations
    return {
        "proposition_id": f"pr-{author}",
        "contributor_id": None if seed else f"id-{author}",
        "contributor_name": author,
        "contributor_rating": rating,
        "prompt_order": 0,
        "text": text,
        "contributor_reason": text[:40],
        "is_seed": seed,
        "participant_type": author_type,
        "metadata": None if seed else metadata,
        "created_at": "2026-10-28T20:01:00+00:00",
    }


CITATION: dict[str, object] = {
    "index": 1,
    "source": "uptake.pdf",
    "document": "uptake.pdf",
    "excerpt": "uptake | Part 1 of 2: Uptake was 40%...",
    "chunk_id": "c1",
    "similarity": 0.65,
    "document_id": "d1",
    "agent_id": "id-Economist",
    "download_url": "/api/knowledge-agents/id-Economist/documents/d1/download",
}


async def test_get_jam_responses_shows_who_wrote_what_and_its_citations(api: FakeApi):
    routes, requests = api
    routes["GET", f"{JAM}/propositions"] = ok(
        {
            "jam_id": "j1",
            "total_propositions": 3,
            "propositions": [
                proposition("An example idea.", "Session Creator", "seed", 0.5, True),
                proposition(
                    "Uptake is strong [1].",
                    "Economist",
                    "ai_agent",
                    0.7,
                    citations=[CITATION],
                ),
                proposition("Costs will rise.", "Grace Hopper", "human", 0.4),
            ],
        }
    )

    result = await call_tool("get_jam_responses", jam_id="j1", prompt_order=0)

    assert requests[-1].url.params["prompt_order"] == "0"
    assert result.structured_content == {
        "responses": [
            {
                "id": "pr-Session Creator",
                "prompt_order": 0,
                "author": "Session Creator",
                "author_id": None,
                "author_type": "seed",
                "probability": None,  # the stored 0.5 is a placeholder
                "text": "An example idea.",
                "citations": [],
            },
            {
                "id": "pr-Economist",
                "prompt_order": 0,
                "author": "Economist",
                "author_id": "id-Economist",
                "author_type": "ai_agent",
                "probability": 0.7,
                "text": "Uptake is strong [1].",
                "citations": [
                    {
                        "index": 1,
                        "document": "uptake.pdf",
                        "document_id": "d1",
                        "excerpt": "uptake | Part 1 of 2: Uptake was 40%...",
                        "agent_id": "id-Economist",
                    }
                ],
            },
            {
                "id": "pr-Grace Hopper",
                "prompt_order": 0,
                "author": "Grace Hopper",
                "author_id": "id-Grace Hopper",
                "author_type": "human",
                "probability": 0.4,
                "text": "Costs will rise.",
                "citations": [],
            },
        ]
    }


async def test_get_jam_responses_keeps_the_notices_of_an_as_of_narrative(
    api: FakeApi,
):
    routes, _ = api
    notice = "Answered as of 30 June 2026, from the 2 of this KA's 5 documents..."
    as_of = {
        "as_of": "2026-06-30",
        "meaning": "published on or before",
        "rule": "ka_as_of.v1",
        "counts": {"admitted": 2, "published_later": 1, "undated": 2},
        "admitted_sha256": "a" * 64,
        "set_sha256": "s" * 64,
    }
    narrative = proposition("Uptake is strong [1].", "Economist", "ai_agent", 0.7)
    # An agent's narrative keeps its provenance in metadata.generation_metadata.
    narrative["metadata"] = {
        "citations": [CITATION],
        "generation_metadata": {
            "pipeline": "two_stage_v2",
            "notices": [notice],
            "as_of": as_of,
        },
    }
    plain = proposition("Costs will rise.", "Grace Hopper", "human", 0.4)
    routes["GET", f"{JAM}/propositions"] = ok({"propositions": [narrative, plain]})

    result = await call_tool("get_jam_responses", jam_id="j1")

    assert result.structured_content is not None
    first, second = result.structured_content["responses"]
    assert first["notices"] == [notice]
    assert first["as_of"] == as_of
    assert "notices" not in second
    assert "as_of" not in second


async def test_get_jam_responses_names_the_agent_that_holds_what_a_kma_cites(
    api: FakeApi,
):
    routes, _ = api
    answer = proposition("The model reads a hold [1].", "Rates KMA", "ai_agent", 0.3)
    # A KMA's answer from its model (kma_v2_collective._Cites). Another KMA of the
    # domain holds the first document, and CrowdSmart knows no holder of the
    # second. The third is as stored before 22 December 2026: no "source".
    answer["metadata"] = {
        "citations": [
            {
                "index": 1,
                "document": "boc_statement.txt",
                "source": "boc_statement.txt",
                "document_id": "d7",
                "chunk_id": "d7#0",
                "excerpt": "The Bank held its policy rate.",
                "agent_id": "id-Growth KMA",
                "download_url": "/api/knowledge-agents/id-Growth KMA/documents/d7/download",
            },
            {
                "index": 2,
                "document": "minutes.txt",
                "source": "minutes.txt",
                "document_id": "d8",
                "chunk_id": "d8#0",
                "excerpt": "Members agreed to wait.",
                "agent_id": None,
                "download_url": None,
            },
            {
                "index": 3,
                "document": "speech.txt",
                "document_id": "d9",
                "chunk_id": "d9#0",
                "excerpt": "Inflation is easing.",
            },
        ],
        "generation_metadata": {"ka_v2": True, "pipeline": "kma_model"},
    }
    routes["GET", f"{JAM}/propositions"] = ok({"propositions": [answer]})

    result = await call_tool("get_jam_responses", jam_id="j1")

    assert result.structured_content is not None
    assert result.structured_content["responses"][0]["citations"] == [
        {
            "index": 1,
            "document": "boc_statement.txt",
            "document_id": "d7",
            "excerpt": "The Bank held its policy rate.",
            "agent_id": "id-Growth KMA",
        },
        {
            "index": 2,
            "document": "minutes.txt",
            "document_id": "d8",
            "excerpt": "Members agreed to wait.",
            "agent_id": None,
        },
        {
            "index": 3,
            "document": "speech.txt",
            "document_id": "d9",
            "excerpt": "Inflation is easing.",
            "agent_id": None,
        },
    ]


async def test_get_jam_responses_reads_every_prompt_by_default(api: FakeApi):
    routes, requests = api
    routes["GET", f"{JAM}/propositions"] = ok({"propositions": []})

    _ = await call_tool("get_jam_responses", jam_id="j1")

    assert "prompt_order" not in requests[-1].url.params


async def test_carry_on_jam_agents_starts_what_is_left(api: FakeApi):
    routes, requests = api
    # A KMA's second answer waits for the worker: it is waited for, not failed.
    started = {
        "jam_id": "j1",
        "workflow_id": "w1",
        "status": "started",
        "step": "answer",
        "waiting": [
            {
                "agent_id": "a2",
                "why": "92 re-readings are still waiting for the worker",
            }
        ],
    }
    routes["POST", f"{JAM}/carry-on-agents"] = ok(started)

    result = await call_tool("carry_on_jam_agents", jam_id="j1")

    assert requests[-1].content == b""  # the route takes no body
    assert result.structured_content == started


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (404, "No agents have been engaged in this Jam"),
        (409, "This Jam's agents have nothing left to do"),
        (409, "This Jam's agents are working now"),
    ],
)
async def test_carry_on_jam_agents_says_why_nothing_was_started(
    api: FakeApi, status: int, detail: str
):
    routes, _ = api
    routes["POST", f"{JAM}/carry-on-agents"] = httpx2.Response(
        status, json={"detail": detail}
    )

    result = await call_tool("carry_on_jam_agents", jam_id="j1")

    assert error_text(result).endswith(f"CrowdSmart API error {status}: {detail}")


async def test_invite_to_jam_sends_the_emails(api: FakeApi):
    routes, requests = api
    invited = {
        "jam_id": "j1",
        "invited_emails": ["grace@example.com"],
        "message": "Invitations will be sent at launch",
        "result": None,
    }
    routes["POST", f"{JAM}/invite"] = ok(invited)

    result = await call_tool("invite_to_jam", jam_id="j1", emails=["grace@example.com"])

    assert sent(requests, "POST", f"{JAM}/invite") == {"emails": ["grace@example.com"]}
    assert result.structured_content == invited


async def test_invite_to_jam_reports_a_closed_jam(api: FakeApi):
    routes, _ = api
    detail = "Session j1 is closed (status: completed)"
    routes["POST", f"{JAM}/invite"] = httpx2.Response(409, json={"detail": detail})

    result = await call_tool("invite_to_jam", jam_id="j1", emails=["grace@example.com"])

    assert error_text(result).endswith(f"409: {detail}")


SUBMIT = "/api/user-responses/submit"
STORED = {
    "success": True,
    "proposition_id": "pr-1",
    "message": "User response stored successfully",
    "metadata": {"blanket_id": "b1", "contributor_rating": 0.7},
}
REASONING = "Early uptake is strong and costs are falling."


async def test_submit_jam_response_acts_for_the_keys_own_account(api: FakeApi):
    routes, requests = api
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)
    routes["POST", SUBMIT] = ok(STORED)

    result = await call_tool(
        "submit_jam_response",
        jam_id="j1",
        prompt_order=0,
        text=REASONING,
        probability=0.7,
    )

    # The body of the app's own response form, for the key's account.
    assert sent(requests, "POST", SUBMIT) == {
        "jam_id": "j1",
        "template_id": "j1",
        "user_id": USER_ID,
        "user_name": "Ada Lovelace",
        "user_email": "ada@example.com",
        "reasoning_text": REASONING,
        "question_order": 0,
        "question_id": "p0",
        "question_text": "Will the pilot succeed?",
        "is_qualitative_only": False,
        "probability_estimate": 0.7,
    }
    assert result.structured_content == {
        "id": "pr-1",
        "prompt_order": 0,
        "probability": 0.7,
        "author": "Ada Lovelace",
    }


async def test_submit_jam_response_sends_no_probability_to_a_reasoning_prompt(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)
    routes["POST", SUBMIT] = ok(STORED)

    _ = await call_tool(
        "submit_jam_response", jam_id="j1", prompt_order=1, text="A failed audit."
    )

    body = sent(requests, "POST", SUBMIT)
    assert body["is_qualitative_only"] is True
    assert "probability_estimate" not in body
    assert body["question_id"] == "p1"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"prompt_order": 5, "text": REASONING}, "has no prompt 5"),
        # A response cannot be withdrawn, so an empty one is never sent.
        ({"prompt_order": 1, "text": "   "}, "at least 1 characters"),
        ({"prompt_order": 0, "text": REASONING}, "asks for a probability"),
        (
            {"prompt_order": 1, "text": REASONING, "probability": 0.5},
            "asks for reasoning only",
        ),
        (
            {"prompt_order": 0, "text": "Too short.", "probability": 0.5},
            "at least 20 characters",
        ),
    ],
)
async def test_submit_jam_response_submits_nothing_that_the_prompt_does_not_take(
    api: FakeApi, arguments: dict[str, object], message: str
):
    routes, requests = api
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)

    result = await call_tool("submit_jam_response", jam_id="j1", **arguments)

    assert message in error_text(result)
    assert not [r for r in requests if r.method == "POST"]


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (403, "No access to this jam"),
        (409, "Jam is still a draft"),
        (409, "Jam is closed"),
    ],
)
async def test_submit_jam_response_reports_a_jam_that_takes_no_response_from_you(
    api: FakeApi, status: int, detail: str
):
    routes, _ = api
    routes["GET", f"{JAM}/questions"] = ok(QUESTIONS)
    routes["POST", SUBMIT] = httpx2.Response(status, json={"detail": detail})

    result = await call_tool(
        "submit_jam_response",
        jam_id="j1",
        prompt_order=0,
        text=REASONING,
        probability=0.7,
    )

    assert error_text(result).endswith(f"{status}: {detail}")
