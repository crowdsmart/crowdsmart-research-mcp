"""Knowledge Agent (KA) tools: create and share agents, ask them questions, manage their documents.

A Knowledge Agent answers questions from its own documents and cites them. Community
tools are here too, because a community is where an agent is created and shared.
"""

import asyncio
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, CHANGES, READS, Day, Id
from crowdsmart_mcp.app import knowledge_agents

AGENTS = "/api/knowledge-agents"

# The API's names for the two knowledge modes, by their product names.
MODES = {"generative": "foundation_assisted", "referenced": "strict_corpus"}
Mode = Literal["generative", "referenced"]

# The digest of the document set of an as-of answer, as the answer records it. The API
# refuses an empty one (error 422) and one that it does not know (error 404).
DocumentSet = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
# A publication date: a day (2026-03-14), a month (2026-03) or a year (2026).
PublicationDate = Annotated[str, Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")]

# The kinds of entry in a history. The API refuses any other kind (error 422).
HistoryKind = Literal[
    "asked",
    "asked_an_agent",
    "jam_response",
    "review_given",
    "review_received",
    "reply_asked",
    "reply_given",
    "document_read",
    "wiki_changed",
    "model_published",
    "build_started",
    "refit_started",
    "revision_started",
    "rolled_back",
    "forecast_frozen",
    "case_resolved",
]

# How long upload_document waits for text extraction: under the 60-second request
# timeout that many MCP clients use, so that the client still gets the document_id.
UPLOAD_WAIT_SECONDS = 45
UPLOAD_POLL_SECONDS = 3


@knowledge_agents.tool(annotations=READS)
async def list_my_communities() -> dict[str, Any]:
    """List the communities you belong to, and your default community.

    A community ID places a new agent or Jam in that community, or shares a
    Knowledge Agent with its members.
    """
    user = await api.me()
    result = await api.my_communities(user["user_id"])
    return {
        "default_community_id": result["default_community_id"],
        "communities": [
            {
                "id": community["id"],
                "name": community["name"],
                "description": community.get("description"),
                "your_role": community.get("my_role"),
            }
            for community in result["communities"]
        ],
    }


@knowledge_agents.tool(annotations=READS)
async def list_community_members(community_id: Id) -> dict[str, Any]:
    """List the members of a community, with their roles and email addresses.

    You can list a public community, or a private one that you belong to.
    "type" is "human" for a person or "ai_agent" for an agent. Knowledge Agents
    shared with a community are not members: see list_knowledge_agents. "role"
    is "admin" or "member". To invite members to a Jam, give their emails to
    create_jam (jams toolset) as invite_emails.

    Args:
        community_id: Community ID, from list_my_communities.
    """
    user = await api.me()
    result = await api.call(
        "GET",
        f"/api/communities/{community_id}/members",
        params={"participant_id": user["user_id"]},
    )
    return {
        "members": [
            {
                "id": member["participant_id"],
                "name": member.get("name"),
                "email": member.get("email"),
                "type": member.get("type"),
                "role": member["role"],
                "joined_at": member.get("joined_at"),
            }
            for member in result["members"]
        ]
    }


def _agent_summary(agent: dict[str, Any]) -> dict[str, Any]:
    # The API treats every mode except foundation_assisted as Referenced Retrieval.
    generative = agent["generation_mode"] == MODES["generative"]
    return {
        "id": agent["id"],
        "name": agent["name"],
        "expertise_headline": agent["expertise_headline"],
        "document_count": agent["document_count"],
        "chunk_count": agent["chunk_count"],
        "mode": "generative" if generative else "referenced",
        "model": agent.get("model_choice"),
        "visibility": agent.get("visibility"),
        "allow_foundation_backfill": agent["allow_foundation_backfill"],
    }


@knowledge_agents.tool(annotations=READS)
async def list_knowledge_agents() -> dict[str, Any]:
    """List the Knowledge Agents you can ask: your own, and those of other people.

    A Knowledge Agent answers from its own corpus of documents. Other people's
    agents are those published to one of your communities, to the whole platform
    or to the public (and, for an administrator, every agent).
    "mode" is the agent's default way of answering (see ask_knowledge_agent), and
    "model" the language model for its generative answers. "chunk_count" is the
    number of stored passages.
    "allow_foundation_backfill" means the agent can also answer from the model's
    general knowledge. Such answers are labeled.
    """
    user_id = (await api.me())["user_id"]
    listed = await api.call("GET", f"{AGENTS}/user/{user_id}")
    published = await api.call(
        "GET", f"{AGENTS}/published", params={"include_public": True}
    )
    listed_ids = {agent["id"] for agent in listed}
    agents = listed + [agent for agent in published if agent["id"] not in listed_ids]
    # For an administrator the user's list holds every agent, so check the owner.
    return {
        "yours": [_agent_summary(a) for a in agents if a["user_id"] == user_id],
        "shared_with_you": [
            _agent_summary(a) for a in agents if a["user_id"] != user_id
        ],
    }


@knowledge_agents.tool(annotations=ADDS)
async def create_knowledge_agent(
    name: str,
    expertise_headline: str,
    system_prompt: str | None = None,
    mode: Mode = "generative",
    allow_foundation_backfill: bool = False,
    community_id: str | None = None,
) -> dict[str, Any]:
    """Create a Knowledge Agent that you own. It is private and has no documents yet.

    Add documents with upload_document or add_text_document. To let others ask the
    agent, share it with set_knowledge_agent_visibility. To have several agents
    discuss a topic, give each one its own perspective (expertise_headline and
    system_prompt) and its own documents, then put them in a Jam with create_jam
    (jams toolset). Your agents do not need to be shared to take part in your Jam.

    Args:
        name: The agent's name.
        expertise_headline: One line on what the agent knows, shown on its card.
        system_prompt: How the agent describes itself and its focus. It does not
            need to tell the agent to keep to its documents: it does that already.
        mode: Default way of answering. "generative" writes answers that cite
            passages. "referenced" returns the passages word for word.
        allow_foundation_backfill: Let the agent answer from the model's general
            knowledge when its documents cannot. Such answers are labeled.
        community_id: Home community, from list_my_communities. Default: your
            default community.
    """
    user = await api.me()
    body = {
        "user_id": user["user_id"],
        "name": name,
        "expertise_headline": expertise_headline,
        "system_prompt": system_prompt,
        "generation_mode": MODES[mode],
        "allow_foundation_backfill": allow_foundation_backfill,
        "community_id": community_id or await api.default_community(user["user_id"]),
    }
    return await api.call("POST", f"{AGENTS}/", json=body)


@knowledge_agents.tool(annotations=CHANGES)
async def update_knowledge_agent(
    agent_id: Id,
    name: str | None = None,
    expertise_headline: str | None = None,
    system_prompt: str | None = None,
    mode: Mode | None = None,
    model: Literal["open_weight", "gpt-4o-mini"] | None = None,
    kar_observations: bool | None = None,
    kar_type_gains: bool | None = None,
) -> dict[str, Any]:
    """Change the settings of a Knowledge Agent you own. Settings you leave out keep their values.

    The two causal-map settings are off until you turn them on. The reply's "kar"
    gives both as they now stand, and "applied": what CrowdSmart did for the
    change, for example a new reading of the documents, which makes model calls.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        name: New name.
        expertise_headline: New one-line description.
        system_prompt: New system prompt. It replaces the current one.
        mode: New default way of answering: "generative" or "referenced".
        model: Language model for generative answers.
        kar_observations: Whether the agent's causal map also reads and shows the
            observations that its documents report about each concept.
        kar_type_gains: Whether the causal map counts each claim by the gain of
            its claim type.
    """
    settings = {
        "name": name,
        "expertise_headline": expertise_headline,
        "system_prompt": system_prompt,
        "generation_mode": MODES[mode] if mode is not None else None,
        "model_choice": model,
        "kar_observations": kar_observations,
        "kar_type_gains": kar_type_gains,
    }
    changes = {key: value for key, value in settings.items() if value is not None}
    return await api.call("PATCH", f"{AGENTS}/{agent_id}/settings", json=changes)


@knowledge_agents.tool(annotations=CHANGES)
async def set_knowledge_agent_visibility(
    agent_id: Id,
    visibility: Literal["private", "community", "platform", "public"],
    community_id: str | None = None,
) -> dict[str, Any]:
    """Choose who can ask a Knowledge Agent you own, and read its documents.

    "private": you and platform administrators. "community": the members of one
    community (give community_id). "platform": anyone signed in who belongs to a
    community. "public": anyone with the agent's link, without signing in.
    Those people can ask the agent, and can also list, read and download its
    documents and read its causal map. Widen an agent's visibility only when
    its owner decides it in the conversation.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        visibility: "private", "community", "platform" or "public".
        community_id: The community, for "community", from list_my_communities.
    """
    user = await api.me()
    return await api.call(
        "PATCH",
        f"{AGENTS}/{agent_id}/visibility",
        params={"participant_id": user["user_id"]},
        json={"visibility": visibility, "community_id": community_id},
    )


@knowledge_agents.tool(annotations=ADDS)
async def ask_knowledge_agent(
    agent_id: Id,
    question: str,
    mode: Mode | None = None,
    max_chunks: Annotated[int, Field(ge=1)] | None = None,
    verbose: bool = False,
    as_of: Day | None = None,
) -> dict[str, Any]:
    """Ask a Knowledge Agent a question and get an answer from its documents, with citations.

    Generative mode writes an answer. A sentence ending in a citation such as [1]
    is evidence: it was checked against passage 1, or is shown in the passage's
    exact words. A sentence without a citation is the agent's own reasoning, and
    is not checked against the passages.
    Referenced mode returns the cited passages word for word, with no model writing.
    When the documents do not cover the question, the agent says so. A citation
    with "jam_claim" is a claim from a Jam, offered by its author, with who made
    it: it is not a document, so read_document cannot check it.

    "confidence" is a number from 0 to 1 about the passages. It does not show
    whether the answer is right. In a written answer it is the highest
    similarity measured between the question and a passage that the search
    found. In a referenced answer, and when the agent declines before writing,
    it is CrowdSmart's retrieval confidence.
    "generation_source" says how the answer was produced (for example
    "corpus_extractive" or "abstained"). "knowledge_source" is "documents" unless
    general-knowledge backfill contributed. Each question is asked on its own,
    without earlier questions as context. CrowdSmart records each question in
    the agent's history and in yours (get_agent_history).

    A written answer has a length limit (1,000 tokens). An answer that reaches
    it is cut off: CrowdSmart gives the complete sentences, each checked as any
    other, and the answer ends with "[The answer was cut off before it was
    finished.]". Such an answer is incomplete: say so, and ask again with a
    smaller max_chunks for a shorter one. With verbose, "decision_trace" gives
    the reason "synthesis_cut_off", and "evidence" has "cut_off": true with the
    output as it came ("raw_output"). When the answer was cut off before one
    sentence was complete, there is no answer to give: the reason is then
    "synthesis_cut_off_despite_retrieval" (the passages are shown instead) or
    "synthesis_cut_off_after_weak_retrieval" (the agent abstains). A reason
    that starts "model_refused" means that the model itself declined.

    as_of gives the answer as of a past day. The agent then reads only its
    documents with a publication date on or before that day, as they are stored
    now. It leaves out later and undated documents, and it does not use the
    model's general knowledge or Jam claims. A sentence without a citation is
    still the model's reasoning, which is not limited to that day.
    list_document_dates shows the dates. When no document is dated on or before
    the day, the answer says so and no model is called ("generation_source":
    "none"): that is a gap in the documents, not an answer to the question.

    "notices" holds what CrowdSmart tells the reader about this answer, for
    example how many documents an as-of answer left out. Show each notice with
    the answer. The reply has "notices" only when there is one.

    verbose adds the details needed to check or repeat an answer:
    - "evidence": each written sentence, as "evidence" (with its passage number,
      quote, chunk_id and check "status": "verified", "quote_used" when the exact
      quote replaced the sentence, or "quote_not_found" when it was removed) or
      as "reasoning"; with "counts" per kind and the number "removed". Present
      only for answers written as typed sentences.
    - "passages": the number of passages "requested" (max_chunks, or "default")
      and "returned" with the answer. More can be returned than requested: see
      max_chunks. When the agent declines before writing, the returned passages
      are the closest ones; they were not used to write.
    - each citation's chunk_id, "similarity" and "relevance_probability". A
      passage that the search found by a title or phrase match has "found_by"
      and "ranked_by_boost", the fixed boost that ranked it. Its "similarity"
      is then the measured similarity, unless "similarity_is" is
      "keyword_boost": none could be measured, and the number is the boost.
    - "decision_trace" (why the agent answered, declined or fell back),
      "effective_config" (the settings applied, when CrowdSmart reports them)
      and "interaction_id" (the recorded question). Each is null if absent. In
      "effective_config", "confidence_is" says whether "confidence" is a
      measured similarity ("cosine") or a ranking boost ("keyword_boost"), and
      "retrieval_confidence" is a different, calibrated score: the one that
      decides whether the agent declines. "neighbours" and "searched_parts"
      record how the passages were read and searched, and "jam_claims" the Jam
      claims given to the writer. For an as-of answer, "as_of" records the day,
      the counts of documents read and left out, and the digests of the
      document set.

    Args:
        agent_id: Knowledge Agent ID, from list_knowledge_agents.
        question: The question to answer from the agent's documents.
        mode: "generative" or "referenced". Omit to use the agent's own setting.
        max_chunks: The number of passages that the search returns. Omit it for
            CrowdSmart's default (10 on 1 December 2026). It does not limit what
            the agent reads: for a written answer, each passage found is read
            with the two passages before it and the two after it in its
            document, and those are cited too. So 3 can return 15 citations. A
            question that names several things is searched once for each part.
        verbose: Add the evidence record, passage counts and settings (default
            false). The response is longer.
        as_of: A day, as YYYY-MM-DD: answer only from the documents published
            on or before it. Omit for an ordinary answer.
    """
    body: dict[str, Any] = {"question": question}
    if max_chunks is not None:
        body["max_chunks"] = max_chunks
    if mode is not None:
        body["query_generation_mode"] = MODES[mode]
    if as_of is not None:
        body["as_of"] = as_of
    result = await api.call("POST", f"{AGENTS}/{agent_id}/query", json=body)
    answer = {
        "answer": result["answer"],
        "citations": api.citations(result["citations"], verbose=verbose),
        "confidence": result.get("confidence"),
        "generation_source": result["generation_source"],
        "knowledge_source": result.get("knowledge_source") or "documents",
    }
    if result.get("notices"):
        answer["notices"] = result["notices"]
    if verbose:
        answer["evidence"] = result.get("evidence")
        answer["passages"] = {
            "requested": "default" if max_chunks is None else max_chunks,
            "returned": len(result["citations"] or []),
        }
        answer["decision_trace"] = result.get("decision_trace")
        answer["effective_config"] = result.get("effective_config")
        answer["interaction_id"] = result.get("interaction_id")
    return answer


@knowledge_agents.tool(annotations=READS)
async def list_documents(agent_id: Id) -> dict[str, Any]:
    """List the documents in a Knowledge Agent's corpus.

    Args:
        agent_id: Knowledge Agent ID, from list_knowledge_agents.
    """
    return {"documents": await api.call("GET", f"{AGENTS}/{agent_id}/documents")}


@knowledge_agents.tool(annotations=READS)
async def read_document(
    agent_id: Id,
    document_id: Id,
    max_chars: Annotated[int, Field(ge=1)] = 20_000,
) -> dict[str, Any]:
    """Read the text of a document in a Knowledge Agent's corpus, for example to check a citation.

    The text is rebuilt from the stored passages: each passage starts with a
    "title | Part n of m:" header, and neighboring passages can overlap.

    Args:
        agent_id: Knowledge Agent ID.
        document_id: Document ID, from list_documents or an answer's citations.
        max_chars: Maximum number of characters to return (default 20,000).
    """
    # One extra character shows whether the text was cut.
    document = await api.call(
        "GET",
        f"{AGENTS}/{agent_id}/documents/{document_id}",
        params={"max_chars": max_chars + 1},
    )
    content = document["content"]
    return {
        "name": document["name"],
        "content": content[:max_chars],
        "truncated": len(content) > max_chars,
    }


@knowledge_agents.tool(annotations=ADDS)
async def upload_document(agent_id: Id, path: str) -> dict[str, Any]:
    """Upload a file from this computer to a Knowledge Agent you own, and wait for its text.

    Formats: PDF, DOCX, TXT, MD, JSON, CSV, TSV and XLSX. This waits up to 45
    seconds while CrowdSmart extracts the text, and returns the status:
    "completed" (with the number of passages), "failed" (with the error) or
    "processing" (check later with get_document_status). Upload only files the
    user chose.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        path: Path of the file on the computer that runs this server.
    """
    file = Path(path).expanduser()
    try:
        content = file.read_bytes()
    except OSError as error:  # the SDK hides an unexpected error's message
        raise ToolError(f"Cannot read {file}: {error.strerror}") from error
    upload = await api.call(
        "POST", f"{AGENTS}/{agent_id}/documents", files={"file": (file.name, content)}
    )
    document_id = upload["document_id"]
    status = upload
    try:
        async with asyncio.timeout(UPLOAD_WAIT_SECONDS):
            while True:
                status = await get_document_status(agent_id, document_id)
                if status["status"] in ("completed", "failed"):
                    break
                await asyncio.sleep(UPLOAD_POLL_SECONDS)
    except TimeoutError:
        pass  # still processing: return the last status, with its document_id
    except ToolError as error:
        raise ToolError(
            f"Uploaded as document {document_id}, but its status could not be read "
            + f"({error}). Check it with get_document_status before you upload it again."
        ) from error
    return status


@knowledge_agents.tool(annotations=READS)
async def get_document_status(agent_id: Id, document_id: Id) -> dict[str, Any]:
    """Show whether CrowdSmart has extracted the text of an uploaded document.

    Use it when upload_document returned "processing". "status" is "pending" or
    "processing", then "completed" (with the number of passages) or "failed"
    (with the error).

    Args:
        agent_id: Knowledge Agent ID.
        document_id: Document ID, from upload_document.
    """
    return await api.call("GET", f"{AGENTS}/{agent_id}/documents/{document_id}/status")


@knowledge_agents.tool(annotations=ADDS)
async def add_text_document(
    agent_id: Id,
    title: str,
    text: str,
    source_url: str | None = None,
    author: str | None = None,
    timestamp: str | None = None,
    source_type: str | None = None,
) -> dict[str, Any]:
    """Add text to a Knowledge Agent you own, as a new document that keeps its source.

    The text is split into passages and can be asked about at once. The source
    details are stored with every passage, for citations. The reply gives the
    publication date that the timestamp set ("published"), or why it set none
    ("published_note"). With no timestamp, both are null. To state or change
    the date later, use set_document_publication_date.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        title: Document title, shown in citations.
        text: The text to add.
        source_url: URL of the original source.
        author: Author of the original source.
        timestamp: The day the source was published, as YYYY-MM-DD. It becomes
            the document's publication date, which ask_knowledge_agent's as_of
            uses. A date with a time is kept with the source but sets no
            publication date.
        source_type: Kind of source, for example "web", "note", "transcript" or "email".
    """
    body = {
        "title": title,
        "text": text,
        "source_url": source_url,
        "author": author,
        "timestamp": timestamp,
        "source_type": source_type,
    }
    return await api.call("POST", f"{AGENTS}/{agent_id}/text", json=body)


@knowledge_agents.tool(annotations=READS)
async def list_document_dates(agent_id: Id) -> dict[str, Any]:
    """List the publication date of each document of a Knowledge Agent, or why it has none.

    ask_knowledge_agent with as_of reads only the documents with a date on or
    before its day, so use this first to see how much of the agent is dated.
    Each dated document has its date as stated ("published": a day, a month or
    a year), the day it counts as ("counts_as": a month or a year counts as its
    last day) and where the date comes from ("source"). An undated document has
    "why" instead. "dated" and "undated" count them. A date belongs to the text
    that the document holds now.

    Args:
        agent_id: Knowledge Agent ID.
    """
    return await api.call("GET", f"{AGENTS}/{agent_id}/document-dates")


@knowledge_agents.tool(annotations=CHANGES)
async def set_document_publication_date(
    agent_id: Id,
    document_id: Id,
    published: PublicationDate | None,
    reason: str,
) -> dict[str, Any]:
    """State the publication date of a document of a Knowledge Agent you own, or withdraw it.

    ask_knowledge_agent with as_of uses this date. Each call adds a record with
    who stated the date and why. The new date replaces the date in force, and
    the earlier one stays on record. The date belongs to the text that the
    document holds now: if that text is replaced, the date no longer applies.
    A document has one date, which as-of answers and a KMA both use. A KMA
    admits a document as case evidence by this date, and sets aside a document
    with no date or with a withdrawn one. tag_kma_document (kma_documents
    toolset) states the date too, so the newest statement is the date in
    force, whether it was made here or with a tag.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        document_id: Document ID, from list_documents or list_document_dates.
        published: The publication date: a day (2026-03-14), a month (2026-03)
            or a year (2026). A month or a year counts as its last day. null
            withdraws the date, and the document is then undated.
        reason: Where the date comes from, or why it is withdrawn. It cannot be
            empty.
    """
    return await api.call(
        "POST",
        f"{AGENTS}/{agent_id}/documents/{document_id}/date",
        json={"published": published, "reason": reason},
    )


@knowledge_agents.tool(annotations=CHANGES)
async def delete_document(agent_id: Id, document_id: Id) -> dict[str, Any]:
    """Delete a document from a Knowledge Agent you own. This cannot be undone.

    To fix a damaged document, delete it, then upload the original file again.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        document_id: Document ID, from list_documents.
    """
    return await api.call("DELETE", f"{AGENTS}/{agent_id}/documents/{document_id}")


@knowledge_agents.tool(annotations=READS)
async def check_corpus_quality(agent_id: Id) -> dict[str, Any]:
    """Find damaged documents in a Knowledge Agent's corpus, with a recommended fix for each.

    Damaged text makes an agent miss topics its documents hold. The check flags
    text broken one word per line, garbled OCR, words split by stray spaces and
    near-duplicate documents. It returns a summary and the flagged documents only.
    "unrecorded_uploads" lists uploads that stopped after storing passages but
    before recording the document: the agent does not use them, so upload the
    file again.

    Args:
        agent_id: Knowledge Agent ID.
    """
    report = await api.call("GET", f"{AGENTS}/{agent_id}/corpus-quality")
    flagged = [
        document
        for document in report["documents"]
        if document["severity"] != "healthy"
    ]
    return {
        "summary": report["summary"],
        "flagged": flagged,
        "unrecorded_uploads": report.get("unrecorded_uploads") or [],
    }


@knowledge_agents.tool(annotations=READS)
async def get_knowledge_agent_causal_map(agent_id: Id) -> dict[str, Any]:
    """Show a Knowledge Agent's causal map: the causes and effects that its documents claim, with their quotes.

    CrowdSmart reads each document of an agent for causal claims, and builds
    the map from them. "concepts" lists the things that the claims are about,
    each with its number of arrows and documents. "arrows" gives each claimed
    link: its "sentence" and "sign", the claims "for" and "against" it and the
    number of documents that make them ("observers_for", "observers_against"),
    its "strength", the "kinds" of its claims (an assertion, an association, a
    claimed mechanism or a reported intervention) and "citations": each
    claim's quote, with its document and passage. "groups" gives the map's
    separate parts.

    An arrow is a claim that the documents make, not an established effect,
    and its strength is not a probability: show "note" and "strength_note"
    with the map, and check a claim against its quote. "status" says how many
    documents are read, queued or failed, and when the map was built: a map
    with documents still queued is not whole. Claims from Jams, offered by
    their authors, are shown apart from the documents' claims ("jam_note"): as
    "jam_claims" on an arrow that they agree with, whose counts and strength
    they do not change, and otherwise in "jam_arrows". "settings" gives the
    agent's two map settings (update_knowledge_agent). This reads only and
    calls no model. The reply leaves out the map's drawing data, which repeats
    the arrows, and it can still be large.

    Args:
        agent_id: ID of a Knowledge Agent you can read, from
            list_knowledge_agents.
    """
    drawn = await api.call("GET", f"{AGENTS}/{agent_id}/kar/structure")
    return {key: value for key, value in drawn.items() if key != "graph"}


@knowledge_agents.tool(annotations=READS)
async def get_answer_claims(
    agent_id: Id,
    question: str,
    citations: list[dict[str, Any]],
    document_set: DocumentSet | None = None,
) -> dict[str, Any]:
    """Show the causal claims behind an answer of a Knowledge Agent, from the agent's causal map.

    "cited" lists the arrows of the map that rest on a passage that the answer
    cites, each with the answer's citation numbers ("answer_citations").
    "elsewhere" lists the arrows at the concepts that the question names,
    from any of the agent's documents. Each arrow is as in
    get_knowledge_agent_causal_map: a claim that the documents make, with its
    quotes, not an established effect. Show "note" and "strength_note" with
    the claims. "read" is false when the agent has no map yet. This reads only
    and calls no model.

    For an answer as of a day, give document_set. The claims then come only
    from the documents that the answer could read, and the reply adds "as_of"
    and "admitted_documents". CrowdSmart refuses a set that it does not know
    (error 404). Without document_set, the claims come from the map as it is
    today.

    Args:
        agent_id: The Knowledge Agent that gave the answer.
        question: The question that was asked.
        citations: The answer's citations, from ask_knowledge_agent with
            verbose: the "index" and "chunk_id" of each are used.
        document_set: For an as-of answer: its
            "effective_config"."as_of"."set_sha256", from ask_knowledge_agent
            with verbose.
    """
    body: dict[str, Any] = {
        "question": question,
        "citations": [
            {"index": citation.get("index"), "chunk_id": citation.get("chunk_id")}
            for citation in citations
        ],
    }
    if document_set is not None:
        body["document_set"] = document_set
    return await api.call("POST", f"{AGENTS}/{agent_id}/kar/behind", json=body)


@knowledge_agents.tool(annotations=READS)
async def get_agent_history(
    agent_id: Id | None = None,
    limit: Annotated[int, Field(ge=1, le=500)] = 20,
    before: str | None = None,
    kinds: list[HistoryKind] | None = None,
) -> dict[str, Any]:
    """Show the history of an agent of yours, or your own: the questions, Jam responses, reviews and changes that CrowdSmart recorded.

    "entries" are newest first. Each has its "kind" and its time "at", in UTC;
    entries with no recorded time come last. "counts" gives the number of
    entries of each kind in the whole history, not only on this page. Show
    "not_included" with the history as it is: it says what CrowdSmart does not
    record here.

    "more" is true when older entries remain. For the next page, give
    "next_before" as before, exactly as it is, with the same kinds: the pages
    then leave out no entry and repeat none, while the history stays the same.
    An entry that changes between two pages, such as a build that is
    published, can come twice.

    A person's history is only for that person. An agent's is for its owner
    and for those who may change the agent. An administrator can read any. It
    holds the ratings and comments of reviews, and never names the reviewer.

    A KMA's sealed records are not here in full: get_kma_history,
    get_kma_published_version, get_kma_build_record and
    get_kma_frozen_forecast (kma_history toolset) give them.

    Args:
        agent_id: ID of an agent of yours, from list_knowledge_agents, or of a
            KMA of yours. Omit for your own history.
        limit: The most entries to return, 1 to 500 (default 20). An entry can
            hold a whole answer.
        before: The "next_before" of the page before, for the next page. Or a
            time (ISO 8601): only the entries older than it, and those with no
            recorded time.
        kinds: Only entries of these kinds. "asked" is a question to the
            agent, and "asked_an_agent" one that a person asked. "reply_asked"
            and "reply_given" are follow-up questions on a Jam response.
            "document_read" is a document read into the agent's causal map, and
            "wiki_changed" a change to a person's wiki. "model_published" and
            the kinds after it are a KMA's.
    """
    if agent_id is None:
        user = await api.me()
        agent_id = user["user_id"]
    params: dict[str, Any] = {"limit": limit}
    if before is not None:
        params["before"] = before
    if kinds is not None:
        params["kind"] = kinds
    return await api.call("GET", f"/api/participants/{agent_id}/history", params=params)
