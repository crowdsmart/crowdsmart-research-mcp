"""Claims from Jams: offer a Jam contribution to agents' causal maps, and list the claims that an agent holds.

A contribution to a Jam (a person's response, or the passages that a Knowledge Agent
cited) can be offered to the Knowledge Agents chosen for the Jam. Each causal claim read
in it then joins those agents' maps as its author's claim, not a document's, and their
answers can state it. No agent's owner accepts or rejects a claim. Only the author
offers, by agreeing to CrowdSmart's consent wording, and the author can withdraw the
offer at any time.
"""

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from crowdsmart_mcp import api
from crowdsmart_mcp.api import CHANGES, READS, Id
from crowdsmart_mcp.app import jam_claims


@jam_claims.tool(annotations=READS)
async def list_my_jam_contributions(jam_id: Id) -> dict[str, Any]:
    """List what you, and the Knowledge Agents you own, contributed to a Jam, and whether each contribution is offered.

    Each contribution has its "proposition_id", its "kind" ("person" for your
    own response, "agent" for a response of a Knowledge Agent you own), who it
    is "by", its "prompt" and "text", and whether it is "offered".
    "offered_to" lists the Knowledge Agents chosen for the Jam now, to which
    an offer made now goes. An offer that already stands went to those chosen
    when it was made.

    Once offered, "state" says where its reading stands ("queued", "reading",
    "done" or "failed", with "error"), and "claims" how many claims were read
    in it. An agent's offer can be "done" with no claims: it gives only the
    claims that the agent's own map holds from the stored passages it cited.
    "error" is then a note, for example that a cited passage is not a stored
    one.

    "consent" holds the wording that an author agrees to when they offer: the
    text under "person" for their own contribution, and under "agent" for an
    agent's. "consent_version" is the version of that wording, which
    offer_jam_contribution takes. An offer made under the earlier wording
    (until 8 December 2026), by which each agent's owner still decided on a
    claim, stands now without that decision.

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
    """Offer a Jam contribution to the Knowledge Agents chosen for the Jam, or withdraw the offer.

    For the contribution's author only: you for your own response, and an
    agent's owner for the agent's. CrowdSmart reads a person's text for causal
    claims. An agent's offer reuses the claims that the agent's own map holds
    from the stored passages it cited, and never its own reasoning.

    Each claim then joins the causal map of every Knowledge Agent chosen for
    the Jam when the offer is made, whether or not that agent answered, except
    the agent that made the contribution. No owner of those agents accepts or
    rejects it. A claim is shown under its author's name to everyone who can
    read such an agent, and the agent's answers may state it. It stays until
    the author withdraws the offer.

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
    """List the claims from Jams that the causal map of a Knowledge Agent you own holds.

    Each claim has its "claim_id", its "author", its "origin" ("person": what
    a person said from their own knowledge; "agent": a passage that another
    Knowledge Agent cited), the "jam" it comes from, its "cause", "effect" and
    "sign", its "quote" and its "source". "waiting" counts the offers to this
    agent that are still being read ("reading"), and those whose reading
    failed ("failed"). "note" says how claims from Jams differ from document
    evidence: show it with the claims.

    A claim joins the map when its author offers the contribution, and leaves
    it when the author withdraws the offer. As the agent's owner, you do not
    accept or reject it.

    Args:
        agent_id: ID of a Knowledge Agent you own.
    """
    return await api.call("GET", f"/api/knowledge-agents/{agent_id}/kar/jam-claims")
