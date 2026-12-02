"""Tests for the KMA document tools, through an MCP client and a fake API."""

import httpx2
import pytest

from tests.helpers import USER_ID, FakeApi, call_tool, error_text, ok, sent
from tests.kma_fixtures import KMA, kma_document, kma_view

pytestmark = pytest.mark.anyio


async def test_list_kma_documents_gives_review_tag_and_digest(api: FakeApi):
    routes, _ = api
    routes["GET", KMA] = ok(kma_view([kma_document()]))
    routes["GET", f"{KMA}/v2/documents/tags"] = ok(
        {
            "domain": "rates",
            "tags": {
                "d1": {
                    "role": "case",
                    "case_id": "c1",
                    "published": "2026-09-02",
                    "by": USER_ID,
                    "tagged": "2026-09-02",
                }
            },
        }
    )

    result = await call_tool("list_kma_documents", agent_id="a1")

    assert result.structured_content == {
        "domain_id": "rates",
        "documents": [
            {
                "id": "d1",
                "filename": "Policy explainer",
                "created_at": "2026-11-09T00:00:00",
                "extraction": "review_required",
                "issues": [],
                "passages": 2,
                "extraction_digest": "abc123",
                "review": {"state": "unreviewed"},
                "tag": {
                    "role": "case",
                    "case_id": "c1",
                    "published": "2026-09-02",
                    "tagged": "2026-09-02",
                },
            }
        ],
    }


async def test_list_kma_documents_says_why_a_tagged_document_has_no_date(
    api: FakeApi,
):
    routes, _ = api
    routes["GET", KMA] = ok(kma_view([kma_document()]))
    # The date was withdrawn after the tag, so admission sets the document aside.
    undated = {
        "role": "case",
        "case_id": "c1",
        "published": None,
        "by": USER_ID,
        "tagged": "2026-09-02",
        "undated": "its publication date was withdrawn",
    }
    routes["GET", f"{KMA}/v2/documents/tags"] = ok(
        {"domain": "rates", "tags": {"d1": undated}}
    )

    result = await call_tool("list_kma_documents", agent_id="a1")

    assert result.structured_content is not None
    assert result.structured_content["documents"][0]["tag"] == {
        "role": "case",
        "case_id": "c1",
        "published": None,
        "tagged": "2026-09-02",
        "undated": "its publication date was withdrawn",
    }


def extraction_document(texts: list[str]) -> dict[str, object]:
    """A document whose extraction blocks have these texts, from stored passages 1, 3, 5..."""
    document = kma_document()
    document["extraction"] = {
        "status": "review_required",
        "issues": [],
        "blocks": [
            {"location": {"kind": "passage", "index": 2 * i + 1}, "text": text}
            for i, text in enumerate(texts)
        ],
    }
    return document


async def test_read_kma_extraction_gives_the_blocks_and_the_digest(api: FakeApi):
    routes, requests = api
    routes["GET", KMA] = ok(kma_view([extraction_document(["aaaa", "bbbb", "cc"])]))

    result = await call_tool(
        "read_kma_extraction", agent_id="a1", document_id="d1", max_chars=9
    )

    assert result.structured_content == {
        "document_id": "d1",
        "filename": "Policy explainer",
        "extraction": "review_required",
        "issues": [],
        "extraction_digest": "abc123",
        "review": {"state": "unreviewed"},
        "total_passages": 3,
        "passages": [
            {"location": {"kind": "passage", "index": 1}, "text": "aaaa"},
            {"location": {"kind": "passage", "index": 3}, "text": "bbbb"},
        ],
        "truncated": False,
        "next_start": 3,
    }
    # The text and the digest come from one read.
    assert [r.url.path for r in requests] == [KMA]


async def test_read_kma_extraction_continues_from_start(api: FakeApi):
    routes, _ = api
    routes["GET", KMA] = ok(kma_view([extraction_document(["aaaa", "bbbb", "cc"])]))

    result = await call_tool(
        "read_kma_extraction", agent_id="a1", document_id="d1", start=3
    )

    assert result.structured_content is not None
    assert result.structured_content["passages"] == [
        {"location": {"kind": "passage", "index": 5}, "text": "cc"}
    ]
    assert result.structured_content["next_start"] is None


async def test_read_kma_extraction_cuts_a_passage_longer_than_max_chars(api: FakeApi):
    routes, _ = api
    routes["GET", KMA] = ok(kma_view([extraction_document(["a" * 10, "b"])]))

    result = await call_tool(
        "read_kma_extraction", agent_id="a1", document_id="d1", max_chars=4
    )

    assert result.structured_content is not None
    assert result.structured_content["passages"] == [
        {"location": {"kind": "passage", "index": 1}, "text": "aaaa"}
    ]
    assert result.structured_content["truncated"] is True
    assert result.structured_content["next_start"] == 2


async def test_read_kma_extraction_of_an_unknown_document(api: FakeApi):
    routes, _ = api
    routes["GET", KMA] = ok(kma_view([kma_document()]))

    result = await call_tool("read_kma_extraction", agent_id="a1", document_id="d9")

    assert "has no document d9" in error_text(result)


async def test_review_kma_document_sends_the_digest_and_the_attestation(api: FakeApi):
    routes, requests = api
    path = f"{KMA}/documents/d1/review"
    routes["POST", path] = ok(kma_view([kma_document(review="approved")]))

    result = await call_tool(
        "review_kma_document",
        agent_id="a1",
        document_id="d1",
        decision="approved",
        extraction_digest="abc123",
        full_document_checked=True,
        notes="Checked against the PDF.",
    )

    assert result.structured_content == {
        "document_id": "d1",
        "review": {"state": "approved", "id": None},
    }
    assert sent(requests, "POST", path) == {
        "decision": "approved",
        "notes": "Checked against the PDF.",
        "full_document_checked": True,
        "extraction_digest": "abc123",
    }


async def test_review_kma_document_does_not_attest_by_default(api: FakeApi):
    routes, requests = api
    path = f"{KMA}/documents/d1/review"
    routes["POST", path] = httpx2.Response(
        409,
        json={
            "detail": "Confirm that the full extraction was checked against the original"
        },
    )

    result = await call_tool(
        "review_kma_document",
        agent_id="a1",
        document_id="d1",
        decision="approved",
        extraction_digest="abc123",
    )

    assert "Confirm that the full extraction was checked" in error_text(result)
    assert sent(requests, "POST", path)["full_document_checked"] is False


@pytest.mark.parametrize(
    ("arguments", "body"),
    [
        (
            {"role": "domain", "published": "2026-11-09"},
            {"role": "domain", "published": "2026-11-09"},
        ),
        (
            {"role": "case", "published": "2026-09-02", "case_id": "c1"},
            {"role": "case", "published": "2026-09-02", "case_id": "c1"},
        ),
    ],
)
async def test_tag_kma_document(
    api: FakeApi, arguments: dict[str, str], body: dict[str, str]
):
    routes, requests = api
    path = f"{KMA}/v2/documents/d1/tag"
    # The tag states its date, and the reply is read afresh: the date now in force.
    routes["POST", path] = ok(
        {
            "role": body["role"],
            "case_id": body.get("case_id"),
            "published": body["published"],
            "by": USER_ID,
            "tagged": body["published"],
        }
    )

    result = await call_tool(
        "tag_kma_document", agent_id="a1", document_id="d1", **arguments
    )

    assert sent(requests, "POST", path) == body
    assert result.structured_content == {
        "document_id": "d1",
        "role": body["role"],
        "case_id": body.get("case_id"),
        "published": body["published"],
        "tagged": body["published"],
    }


async def test_tag_kma_document_says_why_its_date_is_not_in_force(api: FakeApi):
    routes, _ = api
    # The tag is recorded even when its date could not be written to the date table.
    routes["POST", f"{KMA}/v2/documents/d1/tag"] = ok(
        {
            "role": "case",
            "case_id": "c1",
            "published": None,
            "by": USER_ID,
            "tagged": "2026-11-09",
            "undated": "no publication date",
        }
    )

    result = await call_tool(
        "tag_kma_document",
        agent_id="a1",
        document_id="d1",
        role="case",
        published="2026-11-09",
        case_id="c1",
    )

    assert result.structured_content == {
        "document_id": "d1",
        "role": "case",
        "case_id": "c1",
        "published": None,
        "tagged": "2026-11-09",
        "undated": "no publication date",
    }


async def test_tag_kma_document_passes_on_the_refusal_of_an_archived_kma(
    api: FakeApi,
):
    routes, _ = api
    detail = "This KMA is archived: restore this KMA first"
    routes["POST", f"{KMA}/v2/documents/d1/tag"] = httpx2.Response(
        409, json={"detail": detail}
    )

    result = await call_tool(
        "tag_kma_document",
        agent_id="a1",
        document_id="d1",
        role="domain",
        published="2026-11-09",
    )

    assert error_text(result).endswith(f"409: {detail}")
