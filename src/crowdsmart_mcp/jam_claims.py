"""Claims from Jams: offer a Jam contribution to agents' causal maps, and list the claims that an agent holds.

A contribution to a Jam (a person's response, or the passages that a Knowledge Agent
cited) can be offered to the Knowledge Agents chosen for the Jam. Each causal claim read
in it then joins those agents' maps as its author's claim, not a document's, and their
answers can state it. No agent's owner accepts or rejects a claim. Only the author
offers, by agreeing to CrowdSmart's consent wording and to the agents that the offer goes
to, and the author can withdraw the offer at any time.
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
    "available_to" lists the Knowledge Agents that an offer made now goes to.
    "offered_to" lists those that the offer in force went to, and is empty
    when there is none. "recipients_changed" is true when an offer is in force
    and the two lists differ: the claims stay with the agents in "offered_to"
    until the author offers again or withdraws the offer.

    Once offered, "state" says where its reading stands ("queued", "reading",
    "done" or "failed", with "error"), and "claims" how many claims were read
    in it. An agent's offer can be "done" with no claims: it gives only the
    claims that the agent's own map holds from the stored passages it cited.
    "error" is then a note, for example that a cited passage is not a stored
    one.

    "consent" holds the wording that an author agrees to when they offer: the
    text under "person" for their own contribution, and under "agent" for an
    agent's. The "consent_version" beside it is the version of that wording,
    which offer_jam_contribution takes. A contribution's own "consent_version"
    is the one that its offer was made under. "needs_consent" is true for an
    offer made under another wording than the present one: its claims are in
    no map and no answer until the author agrees to the present wording and
    offers again.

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
    expected_agents: list[str] | None = None,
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

    Before an offer, show the user two things from list_my_jam_contributions:
    the consent wording for the contribution's kind ("consent"), word for
    word, and the agents in the contribution's "available_to", each with its
    name and ID, because two agents can have the same name. Offer only when
    the user agrees to both in the conversation, and pass the consent_version
    and the agents' IDs that came with them. Never agree for the user. When
    the agents have changed since, CrowdSmart refuses the offer (error 409):
    list the contributions again, show which agents are new and which are
    gone, and ask again.

    Offering again, as the user decides, replaces the offer in force: agents
    added to the Jam since then get the claims, and agents no longer chosen
    for it lose them.

    To withdraw an offer, set offered to false: no consent is needed, and the
    contribution's claims then leave those agents' maps and answers. The Jam's
    own record of the contribution does not change.

    Args:
        jam_id: The Jam.
        proposition_id: The contribution, from list_my_jam_contributions.
        offered: true to offer the contribution, false to withdraw the offer.
        consent_version: For an offer: the "consent_version" that
            list_my_jam_contributions gives beside "consent", once the user
            has agreed to the wording.
        expected_agents: For an offer: the ID of each agent in the
            contribution's "available_to", once the user has agreed to them.
    """
    if offered and (consent_version is None or expected_agents is None):
        raise ToolError(
            "An offer needs the author's consent: show the user the consent wording "
            + "and the contribution's available_to from list_my_jam_contributions, and "
            + "give the consent_version and those agents' IDs as expected_agents only "
            + "when they agree to both."
        )
    body: dict[str, Any] = {"offered": offered}
    if offered:
        body |= {"consent_version": consent_version, "expected_agents": expected_agents}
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
