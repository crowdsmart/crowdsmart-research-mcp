"""Jam tools: run a Jam of Knowledge Agents (and people) and read the results.

A Jam asks its participants to respond to prompts, then to review each other's responses.
These tools run a Jam the way the current app does: the Jam Builder's plan creates a
draft, and launch opens it. Knowledge Agents then take part in the background: they
answer the prompts in order, each prompt after every review of the one before. People
take part in the app, or the key's owner with submit_jam_response. These tools act as
the owner of the API key. Launching a Jam and adding agents to it are for its creator;
inviting people and carrying its agents on are for its creator or an administrator.
"""

import asyncio
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, READS, Day, Id
from crowdsmart_mcp.app import jams


@jams.tool(annotations=READS)
async def list_jams(community_id: str | None = None) -> dict[str, Any]:
    """List the active Jams you can see, and the draft Jams that you are invited to.

    "status" is "active", or "draft" for a Jam that is not launched yet.
    "relation" is "created" (you made it), "invited_pending" (a draft that you
    are invited to), "contributing" (an active Jam that you are registered
    in), "public" (open to you, and you are not registered in it) or
    "private". CrowdSmart registers an invited person who has an account when
    the draft is made, so "contributing" does not show that you have
    responded. A "public" Jam is open to anyone when its own "public" is true,
    and otherwise to you by invitation. A "private" Jam is listed because it
    belongs to a community of yours, or because you are an administrator. Only
    an administrator can read it: the other Jam tools refuse it to anyone else
    (error 403). Your own drafts are not listed until you launch them.

    An administrator's list has every active Jam, and none of the drafts that
    they are invited to.

    Args:
        community_id: Only the Jams of this community, from list_my_communities.
    """
    params = {} if community_id is None else {"community_id": community_id}
    result = await api.call("GET", "/api/collaborations/active", params=params)
    return {"jams": [_jam_summary(jam) for jam in result["collaborations"]]}


def _jam_summary(jam: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": jam["id"],
        "title": jam["title"],
        "description": jam.get("description"),
        "status": jam["status"],
        "relation": jam["type"],
        "creator_name": jam.get("creator_name"),
        "created_at": jam["created_at"],
        "public": jam.get("is_public"),
    }


@jams.tool(annotations=READS)
async def get_jam(jam_id: Id) -> dict[str, Any]:
    """Show a Jam: its description, status and prompts in order.

    Each prompt shows whether it asks for a probability, and the shortest reasoning
    it accepts. "as_of" is the day that the Jam's Knowledge Agents answer as of,
    or null: they then answer only from their documents published on or before
    it. The Jam's creator also sees its invitees and the agents chosen for the
    draft ("agent_ids").

    Args:
        jam_id: Jam ID, from list_jams or create_jam.
    """
    user, jam, questions = await asyncio.gather(
        api.me(),
        api.call("GET", f"/api/jams/{jam_id}"),
        api.call("GET", f"/api/jams/{jam_id}/questions"),
    )
    prompts = sorted(questions["questions"], key=lambda prompt: prompt["order_index"])
    result = {
        "id": jam_id,
        "title": jam["title"],
        "description": jam["description"],
        "status": jam["status"],
        "creator_name": jam.get("creator_name"),
        "as_of": jam.get("as_of"),
        "prompts": [
            {
                "order": prompt["order_index"],
                "type": prompt["prompt_type"],
                "text": prompt["text"],
                "description": prompt.get("description"),
                "requires_probability": prompt["require_probability"],
                "min_reasoning_length": prompt.get("min_reasoning_length") or 0,
            }
            for prompt in prompts
        ],
    }
    if jam["creator_id"] == user["user_id"]:
        result["invited_emails"] = jam["invited_emails"]
        result["agent_ids"] = jam["selected_agents"]
    return result


class JamPrompt(TypedDict):
    """One prompt of a Jam plan."""

    text: str
    type: NotRequired[Literal["prediction", "reasoning", "qualitative", "evaluation"]]
    seed_reasons: NotRequired[list[str]]


class JamMaterial(TypedDict):
    """Reading material that participants see with the prompts."""

    name: str
    content: str


@jams.tool(annotations=ADDS)
async def create_jam(
    title: str,
    prompts: list[JamPrompt],
    description: str = "",
    decision_goal: str = "",
    expected_output: str = "",
    audience: str = "",
    assumptions: list[str] | None = None,
    materials: list[JamMaterial] | None = None,
    invite_emails: list[str] | None = None,
    agent_ids: list[str] | None = None,
    public: bool = False,
    community_id: str | None = None,
    as_of: Day | None = None,
) -> dict[str, Any]:
    """Create a draft Jam from a plan. Nothing is sent until you launch it with launch_jam.

    Participants respond to each prompt in order, then review each other's
    responses. A "prediction" prompt (the default) asks for a probability and
    reasoning. A "reasoning", "qualitative" or "evaluation" prompt asks for
    reasoning only ("evaluation" is stored as "qualitative"). Seed reasons are
    example ideas that participants review from the start. The result has the
    draft's green_room_url, where you can review and edit it in the app. If
    the prompts cannot be stored, the call fails and leaves no draft. If the
    result has "warnings", show them: a warning can concern the participants,
    the materials, the Jam's own question, or seed reasons that no reviewer
    will be offered.

    A Jam can have Knowledge Agents only: give agent_ids and no invite_emails.
    Knowledge Agents answer every prompt in order: each prompt starts when
    every review of the one before is in, so each prompt adds model calls.
    With as_of, the Jam's Knowledge Agents answer only from their documents
    published on or before that day, and abstain when they have none:
    get_jam_responses then gives each response's notices.

    Args:
        title: The Jam's title.
        prompts: The prompts, in order: text, optional type and seed_reasons.
        description: What the Jam is about.
        decision_goal: The decision or learning the Jam serves.
        expected_output: The result that you want from the Jam.
        audience: Who takes part.
        assumptions: Assumptions that participants must know.
        materials: Reading material: each a name and its text.
        invite_emails: Email addresses of the people to invite at launch.
        agent_ids: Knowledge Agents that take part, from create_knowledge_agent
            or list_knowledge_agents. They start when the Jam launches.
        public: Whether anyone can find and join the Jam.
        community_id: The Jam's community, from list_my_communities.
        as_of: A day, as YYYY-MM-DD: the Jam's Knowledge Agents answer as of
            that day. Omit it for a Jam with no such limit.
    """
    user = await api.me()
    plan = {
        "title": title,
        "description": description,
        "decision_goal": decision_goal,
        "expected_output": expected_output,
        "audience_notes": audience,
        "assumptions": assumptions or [],
        "materials": materials or [],
        "prompts": [
            {
                "order": order,
                "prompt_type": prompt.get("type", "prediction"),
                "text": prompt["text"],
                "seed_reasons": prompt.get("seed_reasons", []),
            }
            for order, prompt in enumerate(prompts)
        ],
        "invited_emails": invite_emails or [],
        "selected_agent_ids": agent_ids or [],
        "is_public": public,
        "community_id": community_id,
    }
    if as_of is not None:
        plan["as_of"] = as_of
    body = {"plan": plan, "creator_id": user["user_id"]}
    return await api.call("POST", "/api/jams/build-from-plan", json=body)


async def _jam_you_created(jam_id: str, action: str) -> dict[str, Any]:
    """The Jam, if the key's account created it."""
    user = await api.me()
    jam = await api.call("GET", f"/api/jams/{jam_id}")
    if jam["creator_id"] != user["user_id"]:
        raise ToolError(f"Only the Jam's creator can {action}.")
    return jam


@jams.tool(annotations=ADDS)
async def launch_jam(jam_id: Id, send_invitations: bool = True) -> dict[str, Any]:
    """Launch a draft Jam you created. This cannot be undone.

    The Jam becomes active. Unless send_invitations is false, each invitee
    gets an invitation email, and so do you: the creator is always invited
    too. The Jam's Knowledge Agents start in the background: every agent
    responds to the first prompt, then reviews the other responses, and they
    go on to the next prompt when every review is in. An agent whose documents
    do not cover a prompt abstains, unless it allows general-knowledge
    backfill. A KMA in a Jam that was started on a case of its domain answers
    the case's question from its model, not from its documents. Follow the
    agents with get_jam_agents_waiting. Check the draft with get_jam first.
    Launch a Jam only when the user asks for it in the conversation. When Jams
    share agents, launch one and wait for its agents before you launch the
    next.

    Args:
        jam_id: ID of a draft Jam you created.
        send_invitations: Send the invitation emails, yours included (default true).
    """
    jam = await _jam_you_created(jam_id, "launch it")
    # A launch cannot be undone, so check the status before the launch request.
    if jam["status"] != "draft":
        raise ToolError(
            f"Jam {jam_id} is {jam['status']}: only a draft can be launched."
        )
    body = {
        "agent_ids": jam["selected_agents"],
        "participant_emails": jam["invited_emails"],
        "send_emails": send_invitations,
        "engage_agents": True,
    }
    return await api.call("POST", f"/api/jams/{jam_id}/launch", json=body)


@jams.tool(annotations=ADDS)
async def add_agents_to_jam(jam_id: Id, agent_ids: list[str]) -> dict[str, Any]:
    """Have Knowledge Agents take part in an active Jam you created.

    The agents start in the background, as at a launch: every agent responds to
    the first prompt, then reviews the other responses, and they go on through
    the prompts in order. Follow them with get_jam_agents_waiting.

    Add only agents that have not answered in this Jam (get_jam_responses
    shows who has). One that has answers every prompt again, and the results
    count all its answers.

    From then on, get_jam_agents_waiting and carry_on_jam_agents cover only
    the agents added last. Earlier agents that have stopped are no longer
    shown, and cannot be carried on. So let the earlier agents finish first,
    unless the Jam stands at a prompt that none of them answered: add at least
    two agents then, because one alone has no other response to review there.

    Args:
        jam_id: ID of an active Jam you created.
        agent_ids: Knowledge Agent IDs, from list_knowledge_agents.
    """
    _ = await _jam_you_created(jam_id, "add agents")
    path = f"/api/jams/{jam_id}/activate-agents"
    return await api.call("POST", path, json={"agent_ids": agent_ids})


@jams.tool(annotations=READS)
async def get_jam_agents_waiting(jam_id: Id) -> dict[str, Any]:
    """Show what a Jam's agents have still to do: the step they stand at, and the agents that the Jam waits for.

    "step" is "answer" or "review", and "agents" lists the agents that have
    not yet answered or reviewed the current prompt. "last_activity" is when
    they were last heard of. "working" true means that CrowdSmart's service is
    at work on the Jam now. False does not mean that the agents have stopped:
    look at "last_activity" too. "may_carry_on" says only that you are the
    Jam's creator or an administrator, who can use carry_on_jam_agents.
    CrowdSmart refuses to carry on while "working" is true. Only those two see
    "why", the recorded reason that the Jam waits for an agent.

    After add_agents_to_jam, this shows only the agents added last, not those
    from before.

    A step with no "agents" means that nobody is outstanding there and the Jam
    has not gone on yet. When "working" is false too, the work can have
    stopped, and carry_on_jam_agents takes it on, unless no agent answered the
    prompt.

    "step" is null when these agents' part is over, and also before it starts:
    just after a launch, or in a Jam with no agents. get_jam_results tells
    these apart. There is then nothing to carry on.

    Args:
        jam_id: Jam ID.
    """
    return await api.call("GET", f"/api/jams/{jam_id}/agents-waiting")


@jams.tool(annotations=READS)
async def get_jam_results(jam_id: Id) -> dict[str, Any]:
    """Show a Jam's results: participation, mean probabilities and top ideas.

    "funnel" counts what has happened so far, not whether the Jam is done: the
    participants (people and agents), the participants who responded, the
    responses, the reviewers and the reviews. An agent that fails or abstains
    adds nothing. get_jam_agents_waiting shows what the agents have still to
    do. "prompts" gives each prompt's number of responses and, for a
    prediction prompt, the mean probability. "top_ideas" are the five most
    relevant responses.

    Args:
        jam_id: Jam ID.
    """
    return await api.call("GET", f"/api/jams/{jam_id}/summary")


def _response(proposition: dict[str, Any]) -> dict[str, Any]:
    metadata: dict[str, Any] = proposition.get("metadata") or {}
    generation: dict[str, Any] = metadata.get("generation_metadata") or {}
    # CrowdSmart stores every seed with the placeholder 0.5, which nobody stated.
    seed = proposition.get("is_seed") or proposition.get("participant_type") == "seed"
    cited: list[dict[str, Any]] = metadata.get("citations") or []
    response = {
        "id": proposition["proposition_id"],
        "prompt_order": proposition["prompt_order"],
        "author": proposition["contributor_name"],
        "author_id": proposition.get("contributor_id"),
        "author_type": proposition.get("participant_type"),
        "probability": None if seed else proposition.get("contributor_rating"),
        "text": proposition["text"],
        # The agent that holds the document: a KMA can cite another KMA's.
        "citations": [
            {**item, "agent_id": citation.get("agent_id")}
            for item, citation in zip(api.citations(cited), cited, strict=True)
        ],
    }
    if generation.get("notices"):
        response["notices"] = generation["notices"]
    if generation.get("as_of"):
        response["as_of"] = generation["as_of"]
    return response


@jams.tool(annotations=READS)
async def get_jam_responses(
    jam_id: Id, prompt_order: int | None = None
) -> dict[str, Any]:
    """Read the responses in a Jam: who wrote each one, its probability, text and citations.

    Use it to see what each Knowledge Agent said. "author_id" is the agent's ID.
    The seed ideas of the Jam's plan have the author_type "seed" and no
    probability. "probability" is the author's estimate, for a prediction
    prompt. A response that an agent wrote as of a day has "notices", for
    example how many documents it left out, and "as_of": the day, the counts
    and the digests of the documents it could read. Show each notice with the
    response.

    A citation such as [1] in the text is citation 1 of the response: read its
    document with read_document(agent_id, document_id). The citation's
    "agent_id" is the agent that holds the document. That is the author, or
    another KMA of the domain when a KMA answers a case's question from its
    model. When it is null, use the author_id. In a response from before 22
    December 2026, a KMA's citation can name the KMA itself for a document
    that another one holds: read_document then does not find it. A citation
    with no document_id is a claim from a Jam, not a document.

    Args:
        jam_id: Jam ID.
        prompt_order: Only the responses to this prompt (the first is 0), from get_jam.
    """
    params: dict[str, int] = (
        {} if prompt_order is None else {"prompt_order": prompt_order}
    )
    result = await api.call("GET", f"/api/jams/{jam_id}/propositions", params=params)
    return {"responses": [_response(p) for p in result["propositions"]]}


@jams.tool(annotations=READS)
async def get_jam_fault_line(jam_id: Id) -> dict[str, Any]:
    """Show a Jam's fault line: the two sides that its reviews divide its participants into.

    In a Jam's review step a participant ranks the reasons of others. Here
    each ranking counts as one citation of the reason's author; it is not a
    citation of a document. The fault line is where these citations split the
    participants most clearly. Each of the two "sides" has its "members", those
    farthest from the line first, and its "reasons", the most cited first,
    with how often each was cited from its own side and from the other.
    "on_the_line" lists the participants on neither side. Seed reasons, and
    citations of one's own reasons, are left out. The reply has no
    probability.

    "sides" is often null. "why_not" is then an ordinary answer, not a
    failure: fewer than three participants, nobody cited another's reason, no
    single split, or separate groups. Only separate groups are listed in
    "pieces".

    Tell the user what this is: a description of how the citations split. It
    is not tested as a measure of the disagreement that matters, and it does
    not say who is right.

    Args:
        jam_id: Jam ID.
    """
    return await api.call("GET", f"/api/jams/{jam_id}/fault-line")


@jams.tool(annotations=ADDS)
async def carry_on_jam_agents(jam_id: Id) -> dict[str, Any]:
    """Take a Jam's agents on from where they stopped. For the Jam's creator or an administrator.

    The agents' work on a Jam can stop before it is finished. A review that
    failed twice holds every agent at that review step, since the next prompt
    waits for every review. A restart of CrowdSmart's service ends their work
    wherever it was. A KMA's second answer in a Jam on a case can also wait
    for readings on CrowdSmart's worker longer than the Jam waits for it. This
    does, in the background, what is left: the answers not given or the
    reviews not made on the prompt the agents stand at, then the prompts after
    it. That makes model calls. No agent is asked twice.

    Look at get_jam_agents_waiting first: it gives the step, names the agents
    that the Jam waits for, and says whether CrowdSmart is at work on it now.
    A Jam that stands at a step with nobody outstanding can be carried on too.
    When its "step" is null, there is nothing to carry on. After
    add_agents_to_jam, this carries on only the agents added last.

    In two cases a Jam stays at a prompt's review step, and its later prompts
    are not asked. CrowdSmart still accepts this call then, and changes
    nothing. get_jam_responses shows who answered the prompt:
    - Only one agent did, and the prompt has no person's response and no seed
      idea: the agent has nothing to review. Once a person responds to the
      prompt, in the app or with submit_jam_response, this call takes the Jam
      on.
    - No agent did, because each one failed or abstained. A person's response
      does not help then. The Jam's creator can add at least two agents that
      have not answered in the Jam (see add_agents_to_jam): they start at the
      first prompt, and only they answer the later prompts.

    The reply's "step" is "answer" or "review", and "waiting" lists the agents
    that it waits for, each with the reason where one is recorded ("why" or
    "error"). An agent whose reason says that readings are still waiting for
    the worker has not failed: carry the Jam on again a little later. Follow
    the agents with get_jam_agents_waiting. CrowdSmart refuses a Jam in which
    no agent took part (error 404), a Jam whose agents have nothing left to
    do, and a Jam whose agents are working now (both error 409).

    Args:
        jam_id: ID of a Jam whose agents have stopped.
    """
    return await api.call("POST", f"/api/jams/{jam_id}/carry-on-agents")


@jams.tool(annotations=ADDS)
async def invite_to_jam(jam_id: Id, emails: list[str]) -> dict[str, Any]:
    """Invite people to a Jam, by email, after it was made. For the Jam's creator or an administrator.

    For a draft, the people join its invitees and get their email at launch.
    For a launched Jam, CrowdSmart enrols them and emails them at once, and it
    emails again anyone named here who was invited before. Invite only the
    people the user names: this sends them email. CrowdSmart refuses a closed
    Jam (error 409).

    Args:
        jam_id: Jam ID.
        emails: The email addresses of the people to invite.
    """
    return await api.call("POST", f"/api/jams/{jam_id}/invite", json={"emails": emails})


@jams.tool(annotations=ADDS)
async def submit_jam_response(
    jam_id: Id,
    prompt_order: int,
    text: str,
    probability: Annotated[float, Field(ge=0, le=1)] | None = None,
) -> dict[str, Any]:
    """Give your own response to one prompt of a Jam: your reasoning and, for a prediction prompt, your probability.

    The response is recorded under the name of the API key's owner, and the
    other participants review it. Submit only the reasoning and the
    probability that the user gave in the conversation, in the user's words:
    never an answer of your own. Each call adds a response, and a response
    cannot be changed or withdrawn here, so do not send one twice. You must be
    able to take part in the Jam: its creator, an invitee, or anyone for a
    public Jam. CrowdSmart refuses a response to a draft or a closed Jam
    (error 409).

    Args:
        jam_id: Jam ID.
        prompt_order: The prompt's "order" in get_jam (the first is 0).
        text: The reasoning, at least as long as the prompt's
            "min_reasoning_length".
        probability: The probability, from 0 to 1, for a prompt that requires
            one ("requires_probability" in get_jam). Omit it for the others.
    """
    user, questions = await asyncio.gather(
        api.me(), api.call("GET", f"/api/jams/{jam_id}/questions")
    )
    prompt = next(
        (q for q in questions["questions"] if q["order_index"] == prompt_order), None
    )
    if prompt is None:
        raise ToolError(
            f"Jam {jam_id} has no prompt {prompt_order}. Find its prompts with get_jam."
        )
    asks_probability: bool = prompt["require_probability"]
    if asks_probability and probability is None:
        raise ToolError(
            f"Prompt {prompt_order} asks for a probability: give the user's, from 0 to 1."
        )
    if not asks_probability and probability is not None:
        raise ToolError(
            f"Prompt {prompt_order} asks for reasoning only: leave the probability out."
        )
    # A response cannot be withdrawn, so an empty one is refused whatever the prompt allows.
    shortest: int = max(prompt.get("min_reasoning_length") or 0, 1)
    if len(text.strip()) < shortest:
        raise ToolError(
            f"Prompt {prompt_order} needs reasoning of at least {shortest} characters."
        )
    # The body that the app's response form sends.
    body: dict[str, Any] = {
        "jam_id": jam_id,
        "template_id": jam_id,
        "user_id": user["user_id"],
        "user_name": user["name"],
        "user_email": user["email"],
        "reasoning_text": text,
        "question_order": prompt["order_index"],
        "question_id": prompt["id"],
        "question_text": prompt["text"],
        "is_qualitative_only": not asks_probability,
    }
    if asks_probability:
        body["probability_estimate"] = probability
    result = await api.call("POST", "/api/user-responses/submit", json=body)
    return {
        "id": result["proposition_id"],
        "prompt_order": prompt_order,
        "probability": probability,
        "author": user["name"],
    }
