"""Tests for the Knowledge Agent tools, through an MCP client and a fake API."""

import asyncio
import time
from pathlib import Path

import httpx2
import pytest

from crowdsmart_mcp import knowledge_agents
from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent

pytestmark = pytest.mark.anyio

AGENTS = "/api/knowledge-agents"
COMMUNITIES = "/api/communities/mine"


def agent(agent_id: str, **fields: object) -> dict[str, object]:
    """A Knowledge Agent as the API returns it (KnowledgeAgentInfo)."""
    return {
        "id": agent_id,
        "user_id": USER_ID,
        "owner_id": USER_ID,
        "name": f"Agent {agent_id}",
        "expertise_headline": "Testing",
        "system_prompt": "A long system prompt the client does not need.",
        "document_count": 2,
        "chunk_count": 10,
        "visibility": "private",
        "generation_mode": "foundation_assisted",
        "allow_foundation_backfill": False,
        "strict_rag": True,
        "model_choice": "open_weight",
        **fields,
    }


async def test_list_my_communities_returns_ids_and_the_default(api: FakeApi):
    routes, requests = api
    community = {
        "id": "c1",
        "name": "CSLabs Researchers",
        "slug": "cslabs-researchers",
        "description": "Researchers",
        "is_private": False,
        "my_role": "member",
        "is_default": True,
    }
    routes["GET", COMMUNITIES] = ok(
        {"default_community_id": "c1", "communities": [community]}
    )

    result = await call_tool("list_my_communities")

    assert requests[-1].url.params["participant_id"] == USER_ID
    assert result.structured_content == {
        "default_community_id": "c1",
        "communities": [
            {
                "id": "c1",
                "name": "CSLabs Researchers",
                "description": "Researchers",
                "your_role": "member",
            }
        ],
    }


async def test_list_community_members_returns_names_types_and_roles(api: FakeApi):
    routes, requests = api
    member = {
        "participant_id": "p1",
        "name": "Grace Hopper",
        "email": "grace@example.com",
        "type": "human",
        "role": "admin",
        "is_default": False,
        "joined_at": "2026-10-01T12:00:00Z",
    }
    routes["GET", "/api/communities/c1/members"] = ok(
        {"success": True, "members": [member], "count": 1}
    )

    result = await call_tool("list_community_members", community_id="c1")

    assert requests[-1].url.params["participant_id"] == USER_ID
    assert result.structured_content == {
        "members": [
            {
                "id": "p1",
                "name": "Grace Hopper",
                "email": "grace@example.com",
                "type": "human",
                "role": "admin",
                "joined_at": "2026-10-01T12:00:00Z",
            }
        ]
    }


async def test_list_community_members_reports_a_private_community_you_are_not_in(
    api: FakeApi,
):
    routes, _ = api
    routes["GET", "/api/communities/c2/members"] = httpx2.Response(
        403, json={"detail": "Not a member of this community"}
    )

    result = await call_tool("list_community_members", community_id="c2")

    assert "403: Not a member of this community" in error_text(result)


async def test_list_knowledge_agents_separates_own_and_shared(api: FakeApi):
    routes, requests = api
    routes["GET", f"{AGENTS}/user/{USER_ID}"] = ok([agent("a1")])
    routes["GET", f"{AGENTS}/published"] = ok(
        [
            agent("a1", visibility="public"),  # your own agent, also published
            agent(
                "a2",
                user_id="someone",
                owner_id="someone",
                visibility="platform",
                generation_mode="strict_corpus",
            ),
        ]
    )

    result = await call_tool("list_knowledge_agents")

    assert result.structured_content == {
        "yours": [
            {
                "id": "a1",
                "name": "Agent a1",
                "expertise_headline": "Testing",
                "document_count": 2,
                "chunk_count": 10,
                "mode": "generative",
                "model": "open_weight",
                "visibility": "private",
                "allow_foundation_backfill": False,
            }
        ],
        "shared_with_you": [
            {
                "id": "a2",
                "name": "Agent a2",
                "expertise_headline": "Testing",
                "document_count": 2,
                "chunk_count": 10,
                "mode": "referenced",
                "model": "open_weight",
                "visibility": "platform",
                "allow_foundation_backfill": False,
            }
        ],
    }
    assert requests[-1].url.params["include_public"] == "true"


async def test_list_knowledge_agents_does_not_call_an_admins_view_yours(
    api: FakeApi,
):
    routes, _ = api
    # For an administrator, the user's list holds every agent on the platform.
    routes["GET", f"{AGENTS}/user/{USER_ID}"] = ok(
        [agent("a1"), agent("a2", user_id="u2", owner_id="u2")]
    )
    routes["GET", f"{AGENTS}/published"] = ok([agent("a1", visibility="public")])

    result = await call_tool("list_knowledge_agents")

    assert result.structured_content is not None
    assert [a["id"] for a in result.structured_content["yours"]] == ["a1"]
    assert [a["id"] for a in result.structured_content["shared_with_you"]] == ["a2"]


async def test_create_knowledge_agent_sends_owner_mode_and_default_community(
    api: FakeApi,
):
    routes, requests = api
    routes["GET", COMMUNITIES] = ok({"default_community_id": "c1", "communities": []})
    created = {"success": True, "agent_id": "a9", "name": "Kanji", "message": "Done"}
    routes["POST", f"{AGENTS}/"] = ok(created)

    result = await call_tool(
        "create_knowledge_agent",
        name="Kanji",
        expertise_headline="Kanji etymology",
        mode="referenced",
    )

    assert sent(requests, "POST", f"{AGENTS}/") == {
        "user_id": USER_ID,
        "name": "Kanji",
        "expertise_headline": "Kanji etymology",
        "system_prompt": None,
        "generation_mode": "strict_corpus",
        "allow_foundation_backfill": False,
        "community_id": "c1",
    }
    assert result.structured_content == created


async def test_update_knowledge_agent_sends_only_the_settings_given(api: FakeApi):
    routes, requests = api
    routes["PATCH", f"{AGENTS}/a1/settings"] = ok({"success": True})

    _ = await call_tool(
        "update_knowledge_agent", agent_id="a1", mode="generative", model="gpt-4o-mini"
    )

    assert sent(requests, "PATCH", f"{AGENTS}/a1/settings") == {
        "generation_mode": "foundation_assisted",
        "model_choice": "gpt-4o-mini",
    }


async def test_update_knowledge_agent_sets_the_causal_map_settings(api: FakeApi):
    routes, requests = api
    reply = {
        "kar": {"observations": True, "type_gains": False, "applied": "rereading"},
        "success": True,
    }
    routes["PATCH", f"{AGENTS}/a1/settings"] = ok(reply)

    result = await call_tool(
        "update_knowledge_agent",
        agent_id="a1",
        kar_observations=True,
        kar_type_gains=False,
    )

    # false is a setting, so it is sent; only a setting left out is not.
    assert sent(requests, "PATCH", f"{AGENTS}/a1/settings") == {
        "kar_observations": True,
        "kar_type_gains": False,
    }
    assert result.structured_content == reply


async def test_set_knowledge_agent_visibility_acts_as_you(api: FakeApi):
    routes, requests = api
    routes["PATCH", f"{AGENTS}/a1/visibility"] = ok({"visibility": "community"})

    _ = await call_tool(
        "set_knowledge_agent_visibility",
        agent_id="a1",
        visibility="community",
        community_id="c1",
    )

    assert requests[-1].url.params["participant_id"] == USER_ID
    assert sent(requests, "PATCH", f"{AGENTS}/a1/visibility") == {
        "visibility": "community",
        "community_id": "c1",
    }


async def test_ask_knowledge_agent_returns_answer_citations_and_confidence(
    api: FakeApi,
):
    routes, requests = api
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "A frame groups slots [1]. Frames suit narrow domains.",
            "citations": [
                {
                    "index": 1,
                    "source": "kr.pdf",
                    "excerpt": "kr | Part 1 of 3: A frame groups slots...",
                    "similarity": 0.8,
                    "document_id": "d1",
                    "chunk_id": "c1",
                    "relevance_probability": 0.2,
                }
            ],
            "sources_used": ["kr.pdf"],
            "confidence": 0.8,
            "generation_source": "open_weight_api",
            "knowledge_source": None,
            "evidence": {"mode": "evidence_v4", "parsed": True, "sentences": []},
            "notices": [],
        }
    )

    result = await call_tool(
        "ask_knowledge_agent", agent_id="a1", question="What is a frame?"
    )

    # No max_chunks: CrowdSmart then uses its own default.
    assert sent(requests, "POST", f"{AGENTS}/a1/query") == {
        "question": "What is a frame?"
    }
    assert result.structured_content == {
        "answer": "A frame groups slots [1]. Frames suit narrow domains.",
        "citations": [
            {
                "index": 1,
                "document": "kr.pdf",
                "document_id": "d1",
                "excerpt": "kr | Part 1 of 3: A frame groups slots...",
            }
        ],
        "confidence": 0.8,
        "generation_source": "open_weight_api",
        "knowledge_source": "documents",
    }


async def test_ask_knowledge_agent_verbose_keeps_evidence_passages_and_settings(
    api: FakeApi,
):
    routes, _ = api
    evidence = {
        "mode": "evidence_v4",
        "parsed": True,
        "sentences": [
            {
                "type": "evidence",
                "text": "A frame groups slots.",
                "passage": 1,
                "quote": "A frame groups slots",
                "quote_span": [17, 37],
                "status": "verified",
                "chunk_id": "c1",
                "context": {"before": "", "quote": "A frame groups slots"},
            },
            {"type": "reasoning", "text": "Frames suit narrow domains."},
        ],
        "counts": {"verified": 1, "reasoning": 1},
        "removed": 0,
    }
    trace = {"reason": "grounded_synthesis_succeeded", "degraded": False}
    config = {"synthesis_model": "local-instruct", "synthesis_temperature": 0.1}
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "A frame groups slots [1]. Frames suit narrow domains.",
            "citations": [
                {
                    "index": 1,
                    "source": "kr.pdf",
                    "excerpt": "kr | Part 1 of 3: A frame groups slots...",
                    "similarity": 0.8,
                    "document_id": "d1",
                    "chunk_id": "c1",
                    "relevance_probability": 0.2,
                }
            ],
            "confidence": 0.8,
            "generation_source": "open_weight_api",
            "knowledge_source": None,
            "evidence": evidence,
            "decision_trace": trace,
            "effective_config": config,
            "interaction_id": "i1",
        }
    )

    result = await call_tool(
        "ask_knowledge_agent",
        agent_id="a1",
        question="What is a frame?",
        max_chunks=20,
        verbose=True,
    )

    assert result.structured_content is not None
    content = result.structured_content
    assert content["citations"] == [
        {
            "index": 1,
            "document": "kr.pdf",
            "document_id": "d1",
            "excerpt": "kr | Part 1 of 3: A frame groups slots...",
            "chunk_id": "c1",
            "similarity": 0.8,
            "relevance_probability": 0.2,
        }
    ]
    assert content["evidence"] == evidence
    assert content["passages"] == {"requested": 20, "returned": 1}
    assert content["decision_trace"] == trace
    assert content["effective_config"] == config
    assert content["interaction_id"] == "i1"


def keyword_citations() -> list[dict[str, object]]:
    """Two passages found by a title or phrase match, as _build_citations returns them."""
    return [
        {  # its cosine was measured, so "similarity" is the cosine
            "index": 1,
            "source": "kr.pdf",
            "excerpt": "kr | Part 1 of 3: A frame groups slots...",
            "similarity": 0.41,
            "document_id": "d1",
            "chunk_id": "c1",
            "found_by": "title",
            "ranked_by_boost": 0.55,
            "download_url": "/api/knowledge-agents/a1/documents/d1/download",
            "relevance_probability": 0.3,
        },
        {  # no cosine could be measured: "similarity" is the boost, and says so
            "index": 2,
            "source": "kr.pdf",
            "excerpt": "kr | Part 2 of 3: Slots hold values...",
            "similarity": 0.45,
            "document_id": "d1",
            "chunk_id": "c2",
            "found_by": "phrase",
            "ranked_by_boost": 0.45,
            "similarity_is": "keyword_boost",
            "download_url": "/api/knowledge-agents/a1/documents/d1/download",
        },
    ]


async def test_ask_knowledge_agent_verbose_marks_a_passage_found_by_keyword(
    api: FakeApi,
):
    routes, _ = api
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "A frame groups slots [1][2].",
            "citations": keyword_citations(),
            "confidence": 0.41,
            "generation_source": "open_weight_api",
            "effective_config": {"confidence_is": "cosine", "neighbours": 2},
        }
    )

    result = await call_tool(
        "ask_knowledge_agent", agent_id="a1", question="Frames?", verbose=True
    )

    assert result.structured_content is not None
    first, second = result.structured_content["citations"]
    assert first == {
        "index": 1,
        "document": "kr.pdf",
        "document_id": "d1",
        "excerpt": "kr | Part 1 of 3: A frame groups slots...",
        "chunk_id": "c1",
        "similarity": 0.41,
        "relevance_probability": 0.3,
        "found_by": "title",
        "ranked_by_boost": 0.55,
    }
    assert second["similarity"] == 0.45
    assert second["similarity_is"] == "keyword_boost"
    assert second["ranked_by_boost"] == 0.45


async def test_ask_knowledge_agent_keeps_who_made_a_cited_jam_claim(api: FakeApi):
    routes, _ = api
    # A claim that the agent's map holds, as kar_jam.shown gives it to an answer.
    claim = {
        "id": "k1",
        "origin": "person",
        "by": "Grace Hopper",
        "jam": {"id": "j1", "title": "Rates"},
        "quote": "Higher rates slow lending",
        "claim_type": "mechanism",
        "kind": "claimed mechanism",
        "source": "their own knowledge",
        "submitted_at": "2026-11-20T10:00:00Z",
    }
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "Higher rates slow lending [1].",
            "citations": [
                {
                    "index": 1,
                    "source": "Jam claim: Grace Hopper",
                    "excerpt": "Higher rates slow lending",
                    "similarity": 0.62,
                    "document_id": None,
                    "chunk_id": "jam:k1",
                    "jam_claim": claim,
                }
            ],
            "confidence": 0.6,
            "generation_source": "open_weight_api",
        }
    )

    result = await call_tool("ask_knowledge_agent", agent_id="a1", question="Rates?")

    assert result.structured_content is not None
    assert result.structured_content["citations"] == [
        {
            "index": 1,
            "document": "Jam claim: Grace Hopper",
            "document_id": None,
            "excerpt": "Higher rates slow lending",
            "jam_claim": claim,
        }
    ]


async def test_ask_knowledge_agent_verbose_reports_absent_details_as_null(
    api: FakeApi,
):
    routes, _ = api
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "The documents do not cover this.",
            "citations": [],
            "confidence": 0.1,
            "generation_source": "abstained",
        }
    )

    result = await call_tool(
        "ask_knowledge_agent", agent_id="a1", question="Weather?", verbose=True
    )

    assert result.structured_content is not None
    content = result.structured_content
    assert content["passages"] == {"requested": "default", "returned": 0}
    assert content["evidence"] is None
    assert content["decision_trace"] is None
    assert content["effective_config"] is None
    assert content["interaction_id"] is None


AS_OF_NOTICE = (
    "Answered as of 30 June 2026, from the 2 of this KA's 5 documents published on or "
    + "before that date. 1 was published later and 2 have no publication date; none of "
    + "those was read. Sentences without a citation are the model's reasoning and are "
    + "not limited to that date."
)


async def test_an_as_of_answer_with_no_dated_document_shows_its_notice(api: FakeApi):
    routes, _ = api
    nothing_read = (
        "No document of this Knowledge Agent has a publication date on or before that "
        + "day, so nothing was read and no model was called."
    )
    notice = (
        "Answered as of 1 January 2020, from the 0 of this KA's 5 documents published "
        + "on or before that date. 3 were published later and 2 have no publication "
        + "date; none of those was read. Sentences without a citation are the model's "
        + "reasoning and are not limited to that date."
    )
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": nothing_read,
            "citations": [],
            "confidence": 0.0,
            "generation_source": "none",
            "decision_trace": {"reason": "no_document_admitted", "degraded": False},
            "effective_config": {"as_of": {"as_of": "2020-01-01"}},
            "notices": [notice],
        }
    )

    result = await call_tool(
        "ask_knowledge_agent", agent_id="a1", question="Rates?", as_of="2020-01-01"
    )

    assert result.structured_content == {
        "answer": nothing_read,
        "citations": [],
        "confidence": 0.0,
        "generation_source": "none",
        "knowledge_source": "documents",
        "notices": [notice],
    }


async def test_ask_knowledge_agent_as_of_sends_the_day_and_shows_the_notice(
    api: FakeApi,
):
    routes, requests = api
    as_of = {"as_of": "2026-06-30", "counts": {"admitted": 2, "undated": 2}}
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "Rates held [1].",
            "citations": [],
            "confidence": 0.7,
            "generation_source": "open_weight_api",
            "knowledge_source": None,
            "effective_config": {"as_of": as_of},
            "notices": [AS_OF_NOTICE],
        }
    )

    result = await call_tool(
        "ask_knowledge_agent", agent_id="a1", question="Rates?", as_of="2026-06-30"
    )

    assert sent(requests, "POST", f"{AGENTS}/a1/query") == {
        "question": "Rates?",
        "as_of": "2026-06-30",
    }
    assert result.structured_content == {
        "answer": "Rates held [1].",
        "citations": [],
        "confidence": 0.7,
        "generation_source": "open_weight_api",
        "knowledge_source": "documents",
        "notices": [AS_OF_NOTICE],
    }


async def test_ask_knowledge_agent_verbose_keeps_the_as_of_record(api: FakeApi):
    routes, _ = api
    as_of = {"as_of": "2026-06-30", "admitted_sha256": "a" * 64, "set_sha256": "s" * 64}
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "No document of this Knowledge Agent has a publication date...",
            "citations": [],
            "confidence": 0.0,
            "generation_source": "none",
            "effective_config": {"as_of": as_of},
            "notices": [AS_OF_NOTICE],
        }
    )

    result = await call_tool(
        "ask_knowledge_agent",
        agent_id="a1",
        question="Rates?",
        as_of="2026-06-30",
        verbose=True,
    )

    content = result.structured_content
    assert content is not None
    assert content["effective_config"] == {"as_of": as_of}
    assert content["notices"] == [AS_OF_NOTICE]


async def test_list_document_dates_returns_each_documents_date(api: FakeApi):
    routes, requests = api
    dates = {
        "agent_id": "a1",
        "documents": [
            {
                "document": "d1",
                "published": "2026-03",
                "date_precision": "month",
                "counts_as": "2026-03-31",
                "source": "owner",
            },
            {"document": "d2", "why": "no publication date is stated for its text"},
        ],
        "dated": 1,
        "undated": 1,
    }
    routes["GET", f"{AGENTS}/a1/document-dates"] = ok(dates)

    result = await call_tool("list_document_dates", agent_id="a1")

    assert [r.url.path for r in requests] == [f"{AGENTS}/a1/document-dates"]
    assert result.structured_content == dates


@pytest.mark.parametrize("published", ["2026-03-14", "2026-03", "2026", None])
async def test_set_document_publication_date_sends_the_date_and_the_reason(
    api: FakeApi, published: str | None
):
    routes, requests = api
    path = f"{AGENTS}/a1/documents/d1/date"
    stated = {"document": "d1", "published": published, "source": "owner"}
    routes["POST", path] = ok(stated)

    result = await call_tool(
        "set_document_publication_date",
        agent_id="a1",
        document_id="d1",
        published=published,
        reason="the date on the report's cover",
    )

    assert sent(requests, "POST", path) == {
        "published": published,
        "reason": "the date on the report's cover",
    }
    assert result.structured_content == stated


async def test_set_document_publication_date_never_withdraws_by_omission(
    api: FakeApi,
):
    _, requests = api

    result = await call_tool(
        "set_document_publication_date",
        agent_id="a1",
        document_id="d1",
        reason="r",
    )

    assert result.is_error
    assert requests == []


async def test_ask_knowledge_agent_sends_the_api_name_of_a_mode(api: FakeApi):
    routes, requests = api
    routes["POST", f"{AGENTS}/a1/query"] = ok(
        {
            "answer": "Passages...",
            "citations": [],
            "confidence": 0.4,
            "generation_source": "corpus_extractive",
            "knowledge_source": None,
        }
    )

    _ = await call_tool(
        "ask_knowledge_agent",
        agent_id="a1",
        question="q",
        mode="referenced",
        max_chunks=8,
    )

    assert sent(requests, "POST", f"{AGENTS}/a1/query") == {
        "question": "q",
        "max_chunks": 8,
        "query_generation_mode": "strict_corpus",
    }


# Where the next page of a history starts: its last entry's time, digest and occurrence.
NEXT_PAGE = f"v1.20261208090000000000.{'d' * 64}.1"
# A page of a history (agent_history.history and page).
HISTORY: dict[str, object] = {
    "participant": {
        "id": "a1",
        "name": "Economist",
        "type": "ai_agent",
        "subtype": "knowledge",
    },
    "entries": [
        {
            "at": "2026-12-08T10:00:00+00:00",
            "kind": "review_received",
            "jam": "j1",
            "response": "pr-1",
            "quality": 4,
            "comment": "Clear.",
        },
        {
            "at": "2026-12-08T09:00:00+00:00",
            "kind": "jam_response",
            "jam": "j1",
            "response": "pr-1",
            "question": "Will the pilot succeed?",
            "probability": 0.7,
            "reason": "Uptake is strong.",
        },
    ],
    "counts": {"jam_response": 4, "review_received": 9, "asked": 2},
    "not_included": ["Questions put to a published agent through the public..."],
    "more": True,
    "next_before": NEXT_PAGE,
}


async def test_get_agent_history_reads_one_page_of_an_agents_history(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/participants/a1/history"] = ok(HISTORY)

    result = await call_tool(
        "get_agent_history",
        agent_id="a1",
        limit=2,
        before=NEXT_PAGE,
        kinds=["jam_response", "review_received"],
    )

    (request,) = requests
    # CrowdSmart takes several kinds as one parameter, repeated.
    assert request.url.params.multi_items() == [
        ("limit", "2"),
        ("before", NEXT_PAGE),
        ("kind", "jam_response"),
        ("kind", "review_received"),
    ]
    assert result.structured_content == HISTORY


async def test_get_agent_history_reads_your_own_history_by_default(api: FakeApi):
    routes, requests = api
    routes["GET", f"/api/participants/{USER_ID}/history"] = ok(HISTORY)

    result = await call_tool("get_agent_history")

    assert dict(requests[-1].url.params) == {"limit": "20"}
    assert result.structured_content == HISTORY


async def test_list_documents_returns_the_documents(api: FakeApi):
    routes, _ = api
    document = {"id": "d1", "name": "kr.pdf", "processed": True, "chunk_count": 3}
    routes["GET", f"{AGENTS}/a1/documents"] = ok([document])

    result = await call_tool("list_documents", agent_id="a1")

    assert result.structured_content == {"documents": [document]}


async def test_read_document_reports_truncation(api: FakeApi):
    routes, requests = api
    routes["GET", f"{AGENTS}/a1/documents/d1"] = ok(
        {"id": "d1", "name": "kr.pdf", "content": "abcdef"}
    )

    result = await call_tool(
        "read_document", agent_id="a1", document_id="d1", max_chars=5
    )

    assert requests[-1].url.params["max_chars"] == "6"
    assert result.structured_content == {
        "name": "kr.pdf",
        "content": "abcde",
        "truncated": True,
    }


async def test_upload_document_sends_the_file_and_waits_for_extraction(
    api: FakeApi, tmp_path: Path
):
    routes, requests = api
    file = tmp_path / "notes.md"
    _ = file.write_text("# Notes")
    routes["POST", f"{AGENTS}/a1/documents"] = ok(
        {
            "success": True,
            "document_id": "d5",
            "filename": "notes.md",
            "status": "processing",
        }
    )
    done = {
        "document_id": "d5",
        "filename": "notes.md",
        "status": "completed",
        "chunk_count": 2,
    }
    routes["GET", f"{AGENTS}/a1/documents/d5/status"] = ok(done)

    result = await call_tool("upload_document", agent_id="a1", path=str(file))

    upload = next(request for request in requests if request.method == "POST")
    assert upload.headers["content-type"].startswith("multipart/form-data")
    assert b'filename="notes.md"' in upload.content
    assert b"# Notes" in upload.content
    assert result.structured_content == done


async def test_upload_document_returns_while_extraction_continues(
    api: FakeApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    routes, _ = api
    # The status is read once, then the wait ends during the sleep.
    monkeypatch.setattr(knowledge_agents, "UPLOAD_WAIT_SECONDS", 0.5)
    monkeypatch.setattr(knowledge_agents, "UPLOAD_POLL_SECONDS", 10)
    file = tmp_path / "scan.pdf"
    _ = file.write_bytes(b"%PDF-1.4")
    routes["POST", f"{AGENTS}/a1/documents"] = ok(
        {"document_id": "d6", "status": "processing"}
    )
    processing = {"document_id": "d6", "filename": "scan.pdf", "status": "processing"}
    routes["GET", f"{AGENTS}/a1/documents/d6/status"] = ok(processing)

    result = await call_tool("upload_document", agent_id="a1", path=str(file))

    assert result.structured_content == processing


async def test_upload_document_keeps_the_document_id_when_status_fails(
    api: FakeApi, tmp_path: Path
):
    routes, requests = api
    file = tmp_path / "notes.md"
    _ = file.write_text("# Notes")
    routes["POST", f"{AGENTS}/a1/documents"] = ok(
        {"document_id": "d7", "status": "processing"}
    )
    routes["GET", f"{AGENTS}/a1/documents/d7/status"] = httpx2.Response(
        503, json={"detail": "Status service unavailable"}
    )

    result = await call_tool("upload_document", agent_id="a1", path=str(file))

    assert "Uploaded as document d7" in error_text(result)
    assert "before you upload it again" in error_text(result)
    assert [r.method for r in requests if r.url.path.endswith("/documents")] == ["POST"]


async def test_upload_document_stops_waiting_at_its_deadline(
    api: FakeApi, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    routes, _ = api
    monkeypatch.setattr(knowledge_agents, "UPLOAD_WAIT_SECONDS", 0.05)
    file = tmp_path / "slow.pdf"
    _ = file.write_bytes(b"%PDF-1.4")
    receipt = {"document_id": "d8", "status": "processing"}
    routes["POST", f"{AGENTS}/a1/documents"] = ok(receipt)

    async def slow_status(*_: object) -> dict[str, object]:
        await asyncio.sleep(10)
        raise AssertionError("not reached")

    monkeypatch.setattr(knowledge_agents, "get_document_status", slow_status)

    started = time.monotonic()
    result = await call_tool("upload_document", agent_id="a1", path=str(file))

    assert time.monotonic() - started < 2
    assert result.structured_content == receipt


async def test_get_document_status_reads_the_upload_status(api: FakeApi):
    routes, _ = api
    failed = {"document_id": "d9", "status": "failed", "error": "Unreadable PDF"}
    routes["GET", f"{AGENTS}/a1/documents/d9/status"] = ok(failed)

    result = await call_tool("get_document_status", agent_id="a1", document_id="d9")

    assert result.structured_content == failed


@pytest.mark.parametrize("name", ["missing.pdf", "a-folder"])
async def test_upload_document_reports_a_file_it_cannot_read(
    api: FakeApi, tmp_path: Path, name: str
):
    _, requests = api
    (tmp_path / "a-folder").mkdir()

    result = await call_tool(
        "upload_document", agent_id="a1", path=str(tmp_path / name)
    )

    assert f"Cannot read {tmp_path / name}" in error_text(result)
    assert requests == []


async def test_add_text_document_sends_text_and_source(api: FakeApi):
    routes, requests = api
    created = {
        "success": True,
        "document_id": "d9",
        "title": "Note",
        "chunk_count": 1,
        "published": "2026-03-14",
        "published_note": None,
    }
    routes["POST", f"{AGENTS}/a1/text"] = ok(created)

    result = await call_tool(
        "add_text_document",
        agent_id="a1",
        title="Note",
        text="Body",
        source_url="https://example.com/note",
        timestamp="2026-03-14",
    )

    assert sent(requests, "POST", f"{AGENTS}/a1/text") == {
        "title": "Note",
        "text": "Body",
        "source_url": "https://example.com/note",
        "author": None,
        "timestamp": "2026-03-14",
        "source_type": None,
    }
    assert result.structured_content == created


async def test_delete_document_deletes_it(api: FakeApi):
    routes, requests = api
    routes["DELETE", f"{AGENTS}/a1/documents/d1"] = ok({"success": True})

    result = await call_tool("delete_document", agent_id="a1", document_id="d1")

    assert (requests[-1].method, requests[-1].url.path) == (
        "DELETE",
        f"{AGENTS}/a1/documents/d1",
    )
    assert result.structured_content == {"success": True}


async def test_check_corpus_quality_returns_only_flagged_documents(api: FakeApi):
    routes, _ = api
    healthy: dict[str, object] = {
        "document_id": "d1",
        "severity": "healthy",
        "issues": [],
    }
    damaged = {
        "document_id": "d2",
        "document_name": "scan.pdf",
        "severity": "damaged",
        "issues": [{"code": "garbled", "label": "Garbled text (OCR errors)"}],
        "recommended_action": "Delete this document, then upload the original file again",
    }
    summary = {"damaged": 1, "check": 0, "healthy": 1}
    unrecorded = {
        "document_id": "d3",
        "source": "notes.pdf",
        "passages": 4,
        "parts_expected": 9,
        "complete": False,
    }
    routes["GET", f"{AGENTS}/a1/corpus-quality"] = ok(
        {
            "agent_id": "a1",
            "summary": summary,
            "documents": [healthy, damaged],
            "unrecorded_uploads": [unrecorded],
        }
    )

    result = await call_tool("check_corpus_quality", agent_id="a1")

    assert result.structured_content == {
        "summary": summary,
        "flagged": [damaged],
        "unrecorded_uploads": [unrecorded],
    }


async def test_tools_refuse_a_missing_route_cleanly(api: FakeApi):
    routes, _ = api
    routes["GET", f"{AGENTS}/a1/documents"] = httpx2.Response(
        404, json={"detail": "Knowledge Agent not found"}
    )

    result = await call_tool("list_documents", agent_id="a1")

    assert error_text(result).endswith(
        "CrowdSmart API error 404: Knowledge Agent not found"
    )


def arrow(**fields: object) -> dict[str, object]:
    """One arrow of a causal map as kar_service._arrow gives it."""
    return {
        "source": "rates",
        "target": "lending",
        "sign": "-",
        "sentence": "Higher rates reduce lending",
        "source_name": "rates",
        "target_name": "lending",
        "for": 3,
        "against": 0,
        "observers_for": 2,
        "observers_against": 0,
        "hedged": 0,
        "strength": 0.75,
        "kinds": [{"type": "asserted", "text": "assertion", "claims": 3}],
        "documents": ["d1"],
        "citations": [
            {
                "id": "1",
                "document_id": "d1",
                "filename": "kr.pdf",
                "location": {"kind": "passage", "index": 4},
                "quote": "Higher rates slow lending",
                "claim_type": "asserted",
                "kind": "assertion",
            }
        ],
        **fields,
    }


async def test_get_knowledge_agent_causal_map_leaves_out_the_drawing_data(
    api: FakeApi,
):
    routes, _ = api
    # kar_service.causal_map: the arrows, and the same arrows again as a graph.
    causal_map = {
        "agent_id": "a1",
        "status": {
            "documents": 2,
            "read": 2,
            "queued": 0,
            "failed": 0,
            "built_at": "t",
        },
        "note": "Arrows are causal claims KAR read in the documents...",
        "strength_note": "Strength measures how strongly and how often...",
        "settings": {"observations": False, "type_gains": False},
        "jam_arrows": [],
        "jam_note": "",
        "settings_note": "An arrow's kind is what its documents claim...",
        "observation_note": "",
        "concepts": [{"key": "rates", "name": "rates", "arrows": 1, "documents": 1}],
        "arrows": [arrow()],
        "groups": [["rates", "lending"]],
        "graph": {"title": "Causal map", "nodes": [], "edges": [{"basis": ["..."]}]},
    }
    routes["GET", f"{AGENTS}/a1/kar/structure"] = ok(causal_map)

    result = await call_tool("get_knowledge_agent_causal_map", agent_id="a1")

    del causal_map["graph"]
    assert result.structured_content == causal_map


async def test_get_answer_claims_sends_each_citations_number_and_passage(
    api: FakeApi,
):
    routes, requests = api
    behind = {
        "agent_id": "a1",
        "read": True,
        "note": "Arrows are causal claims KAR read in the documents...",
        "strength_note": "Strength measures how strongly and how often...",
        "cited": [arrow(answer_citations=[1])],
        "elsewhere": [],
        "elsewhere_allowed": True,
    }
    routes["POST", f"{AGENTS}/a1/kar/behind"] = ok(behind)

    result = await call_tool(
        "get_answer_claims",
        agent_id="a1",
        question="Do rates slow lending?",
        # A verbose answer's citations, passed whole.
        citations=[
            {
                "index": 1,
                "document": "kr.pdf",
                "document_id": "d1",
                "excerpt": "Higher rates slow lending...",
                "chunk_id": "c4",
                "similarity": 0.8,
            }
        ],
    )

    assert sent(requests, "POST", f"{AGENTS}/a1/kar/behind") == {
        "question": "Do rates slow lending?",
        "citations": [{"index": 1, "chunk_id": "c4"}],
    }
    assert result.structured_content == behind


async def test_get_answer_claims_of_an_as_of_answer_names_its_document_set(
    api: FakeApi,
):
    routes, requests = api
    routes["POST", f"{AGENTS}/a1/kar/behind"] = ok(
        {"agent_id": "a1", "read": True, "as_of": "2026-06-30", "admitted_documents": 2}
    )

    result = await call_tool(
        "get_answer_claims",
        agent_id="a1",
        question="Rates?",
        citations=[],
        document_set="5" * 64,
    )

    assert sent(requests, "POST", f"{AGENTS}/a1/kar/behind")["document_set"] == "5" * 64
    assert result.structured_content is not None
    assert result.structured_content["as_of"] == "2026-06-30"


@pytest.mark.parametrize("document_set", ["", "not-a-digest"])
async def test_get_answer_claims_refuses_what_is_not_a_document_set(
    api: FakeApi, document_set: str
):
    _, requests = api

    # CrowdSmart takes an empty set as none, and would answer from today's map.
    result = await call_tool(
        "get_answer_claims",
        agent_id="a1",
        question="q",
        citations=[],
        document_set=document_set,
    )

    assert result.is_error
    assert requests == []


@pytest.mark.parametrize(
    ("tool", "arguments", "method", "path", "status", "detail"),
    [
        (
            "get_knowledge_agent_causal_map",
            {"agent_id": "a1"},
            "GET",
            f"{AGENTS}/a1/kar/structure",
            403,
            "Not authorized to access this knowledge agent",
        ),
        (
            "get_answer_claims",
            {
                "agent_id": "a1",
                "question": "q",
                "citations": [],
                "document_set": "0" * 64,
            },
            "POST",
            f"{AGENTS}/a1/kar/behind",
            404,
            "This Knowledge Agent has no such recorded document set",
        ),
    ],
)
async def test_a_causal_map_tool_passes_on_crowdsmarts_refusal(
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
