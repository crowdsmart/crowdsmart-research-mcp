"""Claims from Jams: offer a Jam contribution to agents' causal maps, and decide the claims offered to yours.

A contribution to a Jam (a person's response, or the passages that a Knowledge Agent
cited) can be offered to the Knowledge Agents that took part. CrowdSmart reads an
offered contribution for causal claims, and each agent's owner accepts or rejects each
claim. An accepted claim is shown in that agent's causal map as its author's claim, not
a document's, and the agent's answers can cite it. Only the author offers, by agreeing
to CrowdSmart's consent wording, and the author can withdraw the offer at any time.
"""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import CHANGES, READS, Id
from crowdsmart_mcp.app import jam_claims


@jam_claims.tool(annotations=READS)
async def list_my_jam_contributions(jam_id: Id) -> dict[str, Any]:
    """List what you, and the Knowledge Agents you own, contributed to a Jam, and whether each contribution is offered.

    Each contribution has its "proposition_id", its "kind" ("person" for your
    own response, "agent" for a response of a Knowledge Agent you own), who it
    is "by", its "prompt" and "text", whether it is "offered", and
    "offered_to": the Knowledge Agents of the Jam that an offer goes to. Once
    offered, "state" says where its reading stands ("queued", "reading",
    "done" or "failed", with "error"), and "claims" how many claims were read
    in it.

    "consent" holds the wording that an author agrees to when they offer: the
    text under "person" for their own contribution, and under "agent" for an
    agent's. "consent_version" is the version of that wording, which
    offer_jam_contribution takes.

    Args:
        jam_id: A Jam that you take part in, or created.
    """
    return await api.call("GET", f"/api/kar/jams/{jam_id}/contributions")


@jam_claims.tool(annotations=CHANGES)
async def offer_jam_contribution(
    jam_id: Id,
    proposition_id: Id,
    offered: bool,
    consent_version: int | None = None,
) -> dict[str, Any]:
    """Offer a Jam contribution to the Knowledge Agents that took part in the Jam, or withdraw the offer.

    For the contribution's author only: you for your own response, and an
    agent's owner for the agent's. An offer sends the contribution's text to
    CrowdSmart's reader, which reads it for causal claims. The owner of each
    agent then accepts or rejects each claim. An accepted claim is shown under
    its author's name to everyone who can read that agent, and the agent's
    answers can cite it.

    Before an offer, show the user the consent wording for the contribution's
    kind ("consent" in list_my_jam_contributions), word for word. Offer only
    when the user agrees to that wording in the conversation, and pass the
    consent_version that came with it. Never agree for the user. To withdraw
    an offer, set offered to false: no consent is needed, and the
    contribution's claims then leave those agents' maps and answers. The Jam's
    own record of the contribution does not change.

    Args:
        jam_id: The Jam.
        proposition_id: The contribution, from list_my_jam_contributions.
        offered: true to offer the contribution, false to withdraw the offer.
        consent_version: For an offer: the "consent_version" from
            list_my_jam_contributions, once the user has agreed to the
            wording.
    """
    if offered and consent_version is None:
        raise ToolError(
            "An offer needs the author's consent: show the user the consent wording "
            + "from list_my_jam_contributions, and give its consent_version only when "
            + "they agree to it."
        )
    body: dict[str, Any] = {"offered": offered}
    if offered:
        body["consent_version"] = consent_version
    path = f"/api/kar/jams/{jam_id}/contributions/{proposition_id}"
    return await api.call("POST", path, json=body)


@jam_claims.tool(annotations=READS)
async def list_jam_claims(agent_id: Id) -> dict[str, Any]:
    """List the claims from Jams that were offered to a Knowledge Agent you own, with your decision on each.

    Each claim has its "claim_id", its "state" ("proposed", "accepted" or
    "rejected") and, once decided, the "decision" with its reason. It names
    its "author", its "origin" ("person": what a person said from their own
    knowledge; "agent": a passage that another Knowledge Agent cited), the
    "jam" it comes from, its "quote" and its "source". "waiting" counts the
    offers that are still being read, and those whose reading failed. "note"
    says how claims from Jams differ from document evidence: show it with the
    claims. A claim whose offer was withdrawn is not listed.

    Args:
        agent_id: ID of a Knowledge Agent you own.
    """
    return await api.call("GET", f"/api/knowledge-agents/{agent_id}/kar/jam-claims")


@jam_claims.tool(annotations=CHANGES)
async def decide_jam_claim(
    agent_id: Id,
    claim_id: Annotated[str, Field(min_length=1, max_length=200)],
    decision: Literal["accept", "reject"],
    reason: Annotated[str, Field(min_length=1, max_length=2000)],
) -> dict[str, Any]:
    """Accept or reject a claim from a Jam that was offered to a Knowledge Agent you own. It replaces an earlier decision.

    Decide only as the agent's owner decides in the conversation, with the
    owner's reason. An accepted claim joins the agent's causal map, apart from
    the documents' evidence, is shown with its author's name to everyone who
    can read the agent, and can be cited in the agent's answers. A rejected
    claim is not shown. CrowdSmart then builds the map again ("map" in the
    reply), so get_knowledge_agent_causal_map shows the change a little later.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        claim_id: The claim's "claim_id", from list_jam_claims.
        decision: "accept" or "reject".
        reason: Why. Recorded with the decision.
    """
    body = {"claim_id": claim_id, "decision": decision, "reason": reason}
    path = f"/api/knowledge-agents/{agent_id}/kar/jam-claims/decide"
    return await api.call("POST", path, json=body)
