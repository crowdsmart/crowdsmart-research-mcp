"""The documents that a KMA reads: review each extraction, and tag each document.

A KMA reads only the documents whose extraction its owner approved and that are tagged:
as a domain source, which builds its models, or as evidence for one case. The documents
themselves are a Knowledge Agent's, so the Knowledge Agent tools add and delete them.
"""

import asyncio
from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import CHANGES, READS, Id, kma, kma_v2
from crowdsmart_mcp.app import kma_documents


def _kma_document(
    document: dict[str, Any], tag: dict[str, Any] | None
) -> dict[str, Any]:
    extraction = document["extraction"]
    review = document["review"]
    return {
        "id": document["id"],
        "filename": document["filename"],
        "created_at": document.get("created_at"),
        "extraction": extraction["status"],
        "issues": extraction["issues"],
        "passages": len(extraction["blocks"]),
        "extraction_digest": document.get("extraction_digest"),
        "review": {
            key: review.get(key)
            for key in ("state", "notes", "reviewer_id", "created_at")
            if key in review
        },
        "tag": None if tag is None else _tag(tag),
    }


def _tag(tag: dict[str, Any]) -> dict[str, Any]:
    """A document's tag: its role, its case, and its publication date or why it has none."""
    shown = {key: tag.get(key) for key in ("role", "case_id", "published", "tagged")}
    if tag.get("undated"):
        shown["undated"] = tag["undated"]
    return shown


@kma_documents.tool(annotations=READS)
async def list_kma_documents(agent_id: Id) -> dict[str, Any]:
    """List a KMA's documents with their extraction review and their tag.

    A KMA reads only documents whose extraction is approved ("review.state" is
    "approved") and that are tagged: as a domain source (role "domain", used to
    build its models) or as evidence for one case (role "case"). In a tag,
    "published" is the document's publication date in force, which decides
    admission: case evidence counts only if published by the case's as-of
    date. "tagged" is the date that was given with the tag. The two differ
    when the date was stated again with set_document_publication_date. When
    "published" is null, "undated" says why (for example, the date was
    withdrawn, or the document's text changed since), and the KMA sets the
    document aside as case evidence until its date is stated again, with a new
    tag or with set_document_publication_date. "extraction_digest" identifies
    the extraction that review_kma_document approves. Read the text that the
    KMA reads with read_kma_extraction.

    Args:
        agent_id: KMA ID, from list_kmas.
    """
    view, tags = await asyncio.gather(
        api.call("GET", kma(agent_id)),
        api.call("GET", f"{kma_v2(agent_id)}/documents/tags"),
    )
    return {
        "domain_id": tags["domain"],
        "documents": [
            _kma_document(document, tags["tags"].get(document["id"]))
            for document in view["documents"]
        ],
    }


@kma_documents.tool(annotations=READS)
async def read_kma_extraction(
    agent_id: Id,
    document_id: Id,
    start: Annotated[int, Field(ge=1)] = 1,
    max_chars: Annotated[int, Field(ge=1)] = 20_000,
) -> dict[str, Any]:
    """Read a KMA document's extracted text as the KMA reads it, to review the extraction.

    This is the text that review_kma_document approves: the stored passages
    without their "title | Part n of m:" headers, cleaned, and with
    near-duplicate passages left out. It can differ from read_document, which
    shows the stored passages as they are, so compare this text with the
    original: check that nothing the original says is missing or changed. Each
    passage gives its location: the stored passage it comes from.

    Passages are returned whole, from passage "start" until max_chars.
    "next_start" is the next passage to read, or null after the last one. A
    passage longer than max_chars is cut, and "truncated" is true: read it
    again with a larger max_chars. Approve with the extraction_digest returned
    here, so that the review applies to the text that was read.

    Args:
        agent_id: KMA ID, from list_kmas.
        document_id: Document ID, from list_kma_documents.
        start: The first passage to return, counting from 1.
        max_chars: Maximum number of characters of text to return (default 20,000).
    """
    view = await api.call("GET", kma(agent_id))
    document = next((d for d in view["documents"] if d["id"] == document_id), None)
    if document is None:
        raise ToolError(
            f"KMA {agent_id} has no document {document_id}. "
            + "Find its documents with list_kma_documents."
        )
    extraction = document["extraction"]
    blocks: list[dict[str, Any]] = extraction["blocks"]
    passages: list[dict[str, Any]] = []
    used = 0
    truncated = False
    index = start - 1
    while index < len(blocks) and not truncated:
        text: str = blocks[index]["text"]
        if passages and used + len(text) > max_chars:
            break
        if len(text) > max_chars:  # only the first passage can be cut
            text, truncated = text[:max_chars], True
        passages.append({"location": blocks[index]["location"], "text": text})
        used += len(text)
        index += 1
    summary = _kma_document(document, None)
    return {
        "document_id": document_id,
        "filename": summary["filename"],
        "extraction": summary["extraction"],
        "issues": summary["issues"],
        "extraction_digest": summary["extraction_digest"],
        "review": summary["review"],
        "total_passages": len(blocks),
        "passages": passages,
        "truncated": truncated,
        "next_start": index + 1 if index < len(blocks) else None,
    }


@kma_documents.tool(annotations=CHANGES)
async def review_kma_document(
    agent_id: Id,
    document_id: Id,
    decision: Literal["approved", "needs_correction"],
    extraction_digest: str,
    full_document_checked: bool = False,
    notes: str = "",
) -> dict[str, Any]:
    """Record your review of a KMA document's extracted text. It replaces an earlier review.

    Approve a document only when the user has checked the full extracted text,
    as read_kma_extraction gives it, against the original and says so:
    "approved" requires full_document_checked. "needs_correction" requires
    notes that say what is wrong and where. The review applies to the
    extraction with this digest: if the document changed, review it again.
    A review starts no build. It queues the document for the KMA's causal map:
    CrowdSmart reads an approved document into the map, which can make model
    calls, and takes a document marked "needs_correction" out of it.

    Args:
        agent_id: ID of a KMA you own.
        document_id: Document ID, from list_kma_documents.
        decision: "approved" or "needs_correction".
        extraction_digest: The extraction_digest that read_kma_extraction gave
            with the text that was checked.
        full_document_checked: The user confirms that the full extraction was checked
            against the original.
        notes: What was checked, or what needs correcting (at most 4000 characters).
    """
    body = {
        "decision": decision,
        "notes": notes,
        "full_document_checked": full_document_checked,
        "extraction_digest": extraction_digest,
    }
    path = f"{kma(agent_id)}/documents/{document_id}/review"
    view = await api.call("POST", path, json=body)
    review = next(d["review"] for d in view["documents"] if d["id"] == document_id)
    return {"document_id": document_id, "review": review}


@kma_documents.tool(annotations=CHANGES)
async def tag_kma_document(
    agent_id: Id,
    document_id: Id,
    role: Literal["domain", "case"],
    published: str,
    case_id: str | None = None,
) -> dict[str, Any]:
    """Tag a KMA document as a domain source or as evidence for one case. It replaces an earlier tag.

    The KMA must be attached to a domain. Domain sources build its models: tag
    them before a build starts, since a build keeps the sources it started
    with. Case evidence is read by every KMA of the domain when it forecasts
    that case. Only approved documents are read.

    The tag states the document's publication date, which as-of answers use
    too: it replaces a date stated earlier, with a tag or with
    set_document_publication_date. The reply's "tagged" is the date given
    here, and "published" the date now in force, which the KMA admits case
    evidence by. If "published" is null, the date could not be recorded, and
    "undated" says why: the KMA then sets the document aside as case evidence.

    Args:
        agent_id: ID of a KMA you own.
        document_id: Document ID, from list_kma_documents.
        role: "domain" (a domain source) or "case" (evidence for case_id).
        published: ISO date (YYYY-MM-DD) when the document was published. Case
            evidence is admitted only if published by the case's as-of date.
        case_id: The case, for role "case".
    """
    body: dict[str, Any] = {"role": role, "published": published}
    if case_id is not None:
        body["case_id"] = case_id
    path = f"{kma_v2(agent_id)}/documents/{document_id}/tag"
    tag = await api.call("POST", path, json=body)
    return {"document_id": document_id, **_tag(tag)}
