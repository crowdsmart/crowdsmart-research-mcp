"""What the KMA test files share: the routes, and the shapes that the API returns."""

DOMAINS = "/api/kma/v2/domains"


KMA = "/api/knowledge-agents/a1/kma"


KMAS = "/api/knowledge-model-agents"


OUTCOME = {
    "key": "rate_decision",
    "definition": "What the bank does to its policy rate.",
    "states": ["hike", "hold", "cut"],
    "target": None,
}


def domain_summary(did: str, owner: str, kmas: list[str]) -> dict[str, object]:
    """A domain as GET /api/kma/v2/domains lists it."""
    return {
        "id": did,
        "name": did.title(),
        "owner": owner,
        "outcome": OUTCOME,
        "cases": 1,
        "kmas": kmas,
    }


def kma_view(documents: list[dict[str, object]]) -> dict[str, object]:
    """A KMA as GET .../kma (and the review route) returns it."""
    return {
        "id": "a1",
        "name": "Rates KMA",
        "created_at": "2026-11-09T00:00:00",
        "documents": documents,
        "learning_enabled": False,
    }


def kma_summary(agent_id: str = "a1", **fields: object) -> dict[str, object]:
    """A KMA as GET /api/knowledge-model-agents lists it (KmaService.summary_view)."""
    return {
        "id": agent_id,
        "name": "Rates KMA",
        "created_at": "2026-11-09T00:00:00",
        "community_id": "c1",
        "document_count": 1,
        "learning_enabled": False,
        **fields,
    }


def kma_document(review: str = "unreviewed") -> dict[str, object]:
    return {
        "id": "d1",
        "filename": "Policy explainer",
        "byte_count": 0,
        "created_at": "2026-11-09T00:00:00",
        "extraction_digest": "abc123",
        "review": {"state": review, "id": None},
        "extraction": {
            "status": "review_required",
            "issues": [],
            "blocks": [
                {"location": {"kind": "passage", "index": 1}, "text": "One."},
                {"location": {"kind": "passage", "index": 2}, "text": "Two."},
            ],
        },
    }


# A settings file that calls itself unsettled, as with_assumptions lists it.
ASSUMPTION = {
    "file": "adaptive.v1.json",
    "version": "v1",
    "status": "proposed",
    "assumption_id": "V2-A11",
    "note": "Constants for adaptive learning. They are fixed before any result...",
    "sha256": "f" * 64,
}
