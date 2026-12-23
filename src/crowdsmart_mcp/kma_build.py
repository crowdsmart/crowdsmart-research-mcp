"""Make a KMA domain and its KMAs, and build their models.

A build makes one perspective model of a KMA from its domain sources, in stages that the
owner approves. Its model calls run on CrowdSmart's worker, so each stage's results
arrive later. A build request makes a whole panel at once: the domain, a KMA for each
perspective with its sources, and the cases. The tools that repair or refit a
published model are in kma_corrections.
"""

import uuid
from typing import Any, Literal, NotRequired, TypedDict

from mcp.server.mcpserver.exceptions import ToolError

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, CHANGES, DOMAINS, QUEUES, READS, Id, kma, kma_v2
from crowdsmart_mcp.app import kma_build


class DomainOutcome(TypedDict):
    """The outcome that the domain's cases forecast."""

    key: str
    definition: str
    states: list[str]
    target: NotRequired[str | None]


class ProfileField(TypedDict):
    """A field that describes each case of the domain."""

    type: Literal["enum", "enum_list", "bool", "int", "text", "date", "record_list"]
    description: str
    values: NotRequired[list[Any]]
    required: NotRequired[bool]
    nullable: NotRequired[bool]
    min: NotRequired[int]
    record: NotRequired[dict[str, Any]]


@kma_build.tool(annotations=ADDS)
async def create_kma_domain(
    name: str,
    outcome: DomainOutcome,
    profile_fields: dict[str, ProfileField],
    subject_field: str,
    description: str = "",
    template_fields: list[str] | None = None,
    base_rate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a KMA domain that you own: a kind of decision, with its outcome and case profile.

    Attach KMAs to it with create_kma, and add its cases with add_kma_case
    (kma_cases toolset). A domain cannot be renamed or deleted here.

    Args:
        name: The domain's name. It must be new among your domains.
        outcome: key (lower case, for example "approved_by_goal_date"), definition
            (exactly what each state means, edge cases included), states (two to
            four lower-case keys) and target (the state of interest; required for
            a base-rate table, and for a Jam on a case, whose probability is the
            target's).
        profile_fields: The fields that describe a case, by key. Each has a type,
            a description, "values" for enum and enum_list, and "required"
            (default true).
        subject_field: The key of one of the profile_fields, of type "text",
            that names each case's subject, for example the drug or the
            company. The domain's KMAs read each case's evidence a whole
            document at a time, about that subject, so every case needs a
            value for it.
        description: What the domain covers.
        template_fields: Keys of the text bindings that each case must give.
        base_rate: A reviewed base-rate table section (kma.reference_table.v1:
            table, rules, cell_fields, theta_grid, population), for a two-state
            outcome. Without one, each forecast starts from the model's elicited
            prior and says so.
    """
    body: dict[str, Any] = {
        "name": name,
        "description": description,
        "outcome": outcome,
        "profile_fields": profile_fields,
        "template_fields": template_fields or [],
        "subject_field": subject_field,
    }
    if base_rate is not None:
        body["base_rate"] = base_rate
    result = await api.call("POST", DOMAINS, json=body)
    return {"id": result["id"], "name": result["domain"]["name"]}


@kma_build.tool(annotations=CHANGES)
async def set_kma_domain_subject(
    domain_id: Id, field: str, subjects: dict[str, str], description: str = ""
) -> dict[str, Any]:
    """Name the subject field of a domain that has none, with each case's subject. For the domain's owner.

    A domain made before subjects were required has no subject field. Once it
    has one, each of its KMAs reads a case's evidence a whole document at a
    time, about the case's subject, from its next publication on. A published
    model and a frozen forecast stay as they were. The subject field cannot be
    named again or changed, so use this only with the field and the subjects
    that the domain's owner gave in the conversation.

    Args:
        domain_id: A domain you own whose "subject_field" is null in
            get_kma_domain.
        field: The key of the subject field: one of the domain's profile fields
            of type "text", or a new key (lower-case letters, digits and
            underscores), which CrowdSmart adds as a text field.
        subjects: The subject of each case, by case ID, for example
            {"c1": "orforglipron"}. Give every open case, and every resolved
            case that is not a practice case, unless its profile has the field
            already.
        description: What the field names. Required when the field is new.
    """
    body = {"field": field, "description": description, "subjects": subjects}
    result = await api.call("POST", f"{DOMAINS}/{domain_id}/subject", json=body)
    return {
        "domain_id": domain_id,
        "subject_field": result["domain"].get("subject_field"),
        "subjects": result["cases"],
    }


@kma_build.tool(annotations=ADDS)
async def set_kma_domain_target(domain_id: Id, target: str) -> dict[str, Any]:
    """Name the target state of a domain's outcome, where it names none. For the domain's owner.

    The target is the state of interest. A Jam on a case asks for one
    probability, the target's, so CrowdSmart refuses to start one on a domain
    with no target. Naming it changes no forecast. A target cannot be changed
    once named: the domain's Jams and collective forecasts are about it. So
    use this only with the state that the domain's owner named in the
    conversation. CrowdSmart refuses (error 409) another target, a state that
    the outcome does not have, and anyone but the owner.

    Args:
        domain_id: A domain you own whose outcome has no "target" in
            get_kma_domain.
        target: One of the outcome's states.
    """
    path = f"{DOMAINS}/{domain_id}/outcome/target"
    result = await api.call("POST", path, json={"target": target})
    return {"domain_id": domain_id, "outcome": result["domain"]["outcome"]}


@kma_build.tool(annotations=CHANGES)
async def set_kma_domain_criteria(domain_id: Id, criteria: list[str]) -> dict[str, Any]:
    """Write the criteria of a domain's decision. The list replaces the one in force. For the domain's owner.

    A criterion is a question that a Jam on one of the domain's cases asks
    beside the case's own question: each is a prompt that asks for a
    probability and a reason. A Jam already made keeps its prompts. Write only
    the criteria that the domain's owner gave in the conversation.

    Args:
        domain_id: A domain you own.
        criteria: The questions, in order, each written once. An empty list
            leaves the domain with none.
    """
    path = f"{DOMAINS}/{domain_id}/criteria"
    result = await api.call("POST", path, json={"criteria": criteria})
    return {"domain_id": domain_id, "criteria": result["criteria"]}


@kma_build.tool(annotations=ADDS)
async def create_kma(
    name: str,
    perspective: str,
    domain_id: str | None = None,
    community_id: str | None = None,
    request_key: str | None = None,
) -> dict[str, Any]:
    """Create a KMA that you own, as the app's New KMA does, and optionally attach it to a domain.

    The KMA is a private Knowledge Agent with no documents. A KMA works on one
    domain: the domain's jobs act on every KMA attached to it, and the
    attachment cannot be undone here. To build its model:

    1. Add its domain sources with add_text_document or upload_document.
    2. Approve each extraction with review_kma_document.
    3. Tag each one with tag_kma_document.
    4. Start the build with start_kma_build.

    A new KMA learns from outcomes from the start: its "counts", "lessons" and
    "reliability" switches are on. Once it has a model, it refits its tables
    from the domain's resolved cases and publishes a refit that passes its
    check, without asking. Tell the user: the owner can turn each of the three
    off (set_kma_switch), also before the KMA has a model.

    The reply gives the "request_key" of this creation, and so does the error
    when the call fails. If you call again for the same KMA, for example after
    a timeout or once the cause of a refusal is put right, give that key:
    CrowdSmart then finishes a creation that it began, and makes no second
    agent. A call without the key can make another agent. To make a whole
    panel of KMAs with their sources and cases at once, use
    submit_kma_build_request.

    Args:
        name: The KMA's name; by convention it ends in "KMA".
        perspective: One sentence: what this KMA reads for.
        domain_id: The domain to attach it to, from list_kma_domains. Omit to
            attach later with attach_kma_to_domain.
        community_id: The workspace (community) the KMA belongs to, from
            list_my_communities: one that you belong to. Default: your default
            community.
        request_key: The "request_key" of an earlier call of this creation, to
            finish it. Omit it for a new KMA.
    """
    user = await api.me()
    community = community_id or await api.default_community(user["user_id"])
    if community is None:
        raise ToolError(
            "You have no default community, so give community_id: the community that "
            + "the KMA belongs to, from list_my_communities."
        )
    key = request_key or uuid.uuid4().hex
    body: dict[str, Any] = {
        "name": name,
        "perspective": perspective,
        "community_id": community,
        "request_key": key,
    }
    if domain_id is not None:
        body["domain_id"] = domain_id
    try:
        view = await api.call("POST", "/api/knowledge-model-agents", json=body)
    except ToolError as error:
        raise ToolError(
            f'{error}. The request_key of this creation is "{key}". If you call '
            + "create_kma again for this KMA, give that key: CrowdSmart then finishes "
            + "a creation that it began, and makes no second agent."
        ) from error
    return {
        "agent_id": view["id"],
        "name": view["name"],
        "community_id": community,
        "domain_id": domain_id,
        "request_key": key,
    }


async def _enable(agent_id: str, community_id: str | None) -> dict[str, Any]:
    return await api.call(
        "POST", f"{kma(agent_id)}/enable", json={"community_id": community_id}
    )


@kma_build.tool(annotations=CHANGES)
async def enable_kma(agent_id: Id, community_id: str | None = None) -> dict[str, Any]:
    """Make a Knowledge Agent you own a KMA. Its documents stay as they are.

    Use it for an existing Knowledge Agent: create_kma makes a new KMA in one
    step. Then attach it to a domain with attach_kma_to_domain. Unlike
    create_kma, it does not turn on the switches with which a KMA learns from
    outcomes (get_kma_switches). Calling it on a KMA changes nothing but its
    community, when community_id is given.

    Args:
        agent_id: ID of a Knowledge Agent you own.
        community_id: The workspace (community) the KMA belongs to, from
            list_my_communities. Default: the agent's own community.
    """
    view = await _enable(agent_id, community_id)
    return {
        "agent_id": view["id"],
        "name": view["name"],
        "documents": len(view["documents"]),
    }


@kma_build.tool(annotations=ADDS)
async def attach_kma_to_domain(agent_id: Id, domain_id: str) -> dict[str, Any]:
    """Attach a KMA you own to a domain. This cannot be undone here.

    A KMA works on one domain, and the domain's jobs act on every KMA attached to
    it. Check the domain's name first. Only a KMA can be attached: make a
    Knowledge Agent a KMA with enable_kma first. Attaching again to the same
    domain is safe.

    Args:
        agent_id: ID of a KMA you own, from list_kmas or create_kma. Not an
            archived one.
        domain_id: Domain ID, from list_kma_domains.
    """
    return await api.call(
        "POST", f"{kma_v2(agent_id)}/domain", json={"domain": domain_id}
    )


async def _set_archived(agent_id: str, step: str, reason: str) -> dict[str, Any]:
    view = await api.call("POST", f"{kma(agent_id)}/{step}", json={"reason": reason})
    return {
        "agent_id": view["id"],
        "name": view["name"],
        "archived": view.get("archived"),
        "documents": len(view["documents"]),
    }


@kma_build.tool(annotations=CHANGES)
async def archive_kma(agent_id: Id, reason: str = "") -> dict[str, Any]:
    """Archive a KMA you own, to end its automatic forecasting. restore_kma brings it back, and nothing it holds is deleted.

    An archived KMA leaves list_kmas. By itself, CrowdSmart then reads no new
    case evidence for it, freezes none of its forecasts, learns nothing from a
    case that resolves and sends none of its questions to people. A build
    request that is still open starts no build for it and decides nothing in
    its build. The request goes on with the other KMAs of its panel, and with
    this one once it is restored.

    Work already under way goes on: queued model calls, a Jam, and an open
    build, refit or revision up to the owner's next decision. An automatic
    refit that passes its check is published while the KMA's "counts" switch
    is on. So before you archive the KMA, end what should not go on:
    - An automatic refit: turn "counts" off with set_kma_switch, and the refit
      waits for the owner.
    - An open build: stop it with decide_kma_build. If a build request that is
      still open made it, first end that request, which otherwise starts a new
      build in its place: send it again with submit_kma_build_request, with
      the request and request_key that get_kma_build_request shows, but
      check_only true. This ends it for its whole panel. CrowdSmart's worker
      can still start a build until it has read this: wait until the request's
      stage is no longer "sent again: waiting for the worker", then stop every
      open build that get_kma_builds shows.
    CrowdSmart refuses both decisions while the KMA is archived (error 409).

    The KMA stays attached to its domain: its documents still count as
    evidence for the domain's other KMAs, and its frozen forecasts are still
    scored. CrowdSmart refuses new work on it, such as a build or a freeze
    (error 409), and the reads of its builds, needs and switches, until it is
    restored. Its owner can still read its documents, models, forecasts and
    history, and the records of its domain's cases, cohort and lessons as the
    owner of a KMA. get_kma_forecast works out its forecast for a case from
    the readings already recorded. While it is archived, the tools that change
    the domain's cases, cohort and lessons refuse its owner, unless they own
    the domain or another of its KMAs that is not archived.
    Archive a KMA only when its owner decides it in the conversation. The
    reply's "archived" says who archived it, when and why.

    Args:
        agent_id: ID of a KMA you own, from list_kmas.
        reason: Why it is archived, at most 1000 characters. Recorded with the
            change.
    """
    return await _set_archived(agent_id, "archive", reason)


@kma_build.tool(annotations=CHANGES)
async def restore_kma(agent_id: Id, reason: str = "") -> dict[str, Any]:
    """Restore an archived KMA you own: it is in list_kmas again, and it forecasts again.

    The KMA has its documents, models and domain, with what the work under way
    changed meanwhile (see archive_kma). A build request that is still open
    goes on with the KMA. The case evidence that CrowdSmart left unread can
    stay unread until someone asks for that case's forecast with
    get_kma_forecast. CrowdSmart does not make up for a set freeze date whose
    latest time has passed, and it starts no refit for a case that resolved
    meanwhile: the next refit counts that case. Restore a KMA only when its
    owner decides it in the conversation. The reply's "archived" is then null.

    Args:
        agent_id: ID of an archived KMA you own, from list_kmas with archived
            true.
        reason: Why it is restored, at most 1000 characters. Recorded with the
            change.
    """
    return await _set_archived(agent_id, "restore", reason)


@kma_build.tool(annotations=READS)
async def check_kma_build_preflight(agent_id: Id) -> dict[str, Any]:
    """Check whether a KMA is ready for a build, before start_kma_build.

    The checks cover the reader, the worker, the queue, the domain and the domain
    sources, with each source's share of the passages (a source above 40% can
    dominate the proposals). "ok" is false while any check is an error. It also
    gives the build settings and the estimated number of proposal calls.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
    """
    return await api.call("GET", f"{kma_v2(agent_id)}/build/preflight")


@kma_build.tool(annotations=ADDS)
async def start_kma_build(
    agent_id: Id,
    perspective: str,
    brief: str | None = None,
    copy_from: str | None = None,
    source: Literal["reader", "map"] = "reader",
    tables: Literal["arrows", "elicitation"] | None = None,
) -> dict[str, Any]:
    """Start building one perspective model of a KMA from its tagged, approved domain sources.

    Run check_kma_build_preflight first. The build then moves through stages:

    1. The reader proposes variables.
    2. You choose them.
    3. Their definitions are written.
    4. A structure is proposed, and you check it.
    5. The parameters are elicited.
    6. You publish the perspective.

    The model calls run on CrowdSmart's worker, so follow the build with
    get_kma_builds and act with decide_kma_build when it waits for you. One
    build per perspective can be open at a time. The build keeps the sources it
    started with.

    A build with source "map" starts from the KMA's causal map of its domain
    sources, not from the reader's proposals: the variables offered are the
    map's concepts and the structure its arrows. CrowdSmart refuses it while
    the map is empty: it reads a document into the map once the document is
    approved.

    Args:
        agent_id: ID of a KMA you own, attached to a domain.
        perspective: The perspective's name: lower-case letters, digits and
            underscores, for example "clinical_trialist".
        brief: What the perspective reads for, at most 600 characters: what the
            target state means, what moves toward it and what moves against it.
            It is sent with every proposal. End it with: "Propose variables that
            a single press release, filing or report about one case could state."
        copy_from: An earlier build ID whose chosen variables and wording are
            shown ticked again (you still accept them).
        source: "reader" (the default) or "map".
        tables: For source "map", where the probability tables come from:
            "arrows" (worked out from the map's arrows) or "elicitation" (the
            reader is asked, as in a reader build). Required with "map".
    """
    if source == "map" and tables is None:
        raise ToolError(
            'A build from the map names its tables: give tables as "arrows" or '
            + '"elicitation".'
        )
    body: dict[str, Any] = {"perspective": perspective}
    if brief is not None:
        body["brief"] = brief
    if copy_from is not None:
        body["copy_from"] = copy_from
    if source != "reader":
        body["source"] = source
    if tables is not None:
        body["tables"] = tables
    return _build(await api.call("POST", f"{kma_v2(agent_id)}/build", json=body))


def _build(state: dict[str, Any]) -> dict[str, Any]:
    """A build's state. Once the variables are chosen, the proposals are only listed."""
    stages: dict[str, Any] = state.get("stages") or {}
    s1: dict[str, Any] | None = stages.get("S1")
    if s1 is None or state.get("stage") == "S1_variables":
        return state
    proposals: list[dict[str, Any]] = s1.get("proposals") or []
    summary = {"proposed": [p["key"] for p in proposals], "calls": s1.get("calls")}
    return {**state, "stages": {**stages, "S1": summary}}


@kma_build.tool(annotations=QUEUES)
async def get_kma_builds(agent_id: Id) -> dict[str, Any]:
    """Show a KMA's builds: each one's stage, what it waits for, and what you decide from.

    "next_actions" lists what decide_kma_build can do to a build now: the
    decision it waits for, when there is one, then revise and stop. A published
    or stopped build can only be revised. "awaiting" names the screen that a
    build is on:
    - "accept_variables": choose four to six of stages.S1.proposals, rewording
      each definition to refer to one case before the decision.
    - "accept_definitions": accept stages.S2.definitions. Show the build's
      "definition_warnings" with them: the reader's own check of their
      wording, as get_kma_forecast describes it. It is only a warning, and the
      build does not wait for it.
    - "accept_structure": check stages.S3 (parents, polarity and link votes).
    - "publish": publish the perspective (stages.S4 shows the elicited answers
      and incoherent rows).
    - "take_published": another perspective of the KMA was published since
      this build started, and "clashes" lists the variables that it defines
      with other states. This build cannot be published: revise it (it starts
      again at the variables with the published definitions) or stop it, as
      the user decides.
    - "stop_or_restart": the structure failed its checks; stop the build or
      revise it from the variables.
    - "too_large": the chosen variables, counted with the states that other
      perspectives publish, give more combinations than exact inference allows
      (stages.S1.combinations). Revise the build and choose fewer, or stop it.
    "awaiting" is null while "waiting" calls are with CrowdSmart's worker. Asking
    works out each build's state, which queues any model calls it now needs.

    A build's "source" is "reader" or "map", and "tables_from" says where its
    tables come from. A build from the map has "map" (what the map rests on,
    and how many concepts and arrows the build started from), and a proposal
    with "map" is one of the map's concepts: when its "choose_states" is true,
    decide_kma_build needs its states. In such a build, stages.S3 has the
    map's "arrows", "outcome_links" and "problems", and stages.S4 the "rule"
    and "links" of tables worked out from the arrows.

    In a build that a build request started, the request's screening rule
    makes each of the first three decisions that it can. It leaves a decision
    to you when it cannot make it: for example when too few variables pass,
    when a concept needs its states, when a link is undecided, and always for
    the structure of a build with tables from the arrows. Publishing always
    waits for you.

    "refits" and "revisions" show each refit and revision with its "stage". A
    refit is "waiting" while its readings are with the worker (asking queues
    them too), then "review" when publish_kma_refit can publish it.
    "published" shows the KMA's published perspectives, and "worker" the
    worker's last report.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
    """
    status = await api.call("GET", f"{kma_v2(agent_id)}/build")
    return {
        "domain": status["domain"],
        "reader": status["reader"],
        "worker": status["worker"],
        "domain_sources": status["domain_sources"],
        "published": status["published"],
        "builds": [_build(build) for build in status["builds"]],
        "refits": status["refits"],
        "revisions": status["revisions"],
    }


BuildAction = Literal[
    "accept_variables",
    "accept_definitions",
    "accept_structure",
    "publish",
    "stop",
    "revise",
]


@kma_build.tool(annotations=CHANGES)
async def decide_kma_build(
    agent_id: Id,
    build_id: Id,
    action: BuildAction,
    accept: list[str] | bool | None = None,
    edits: dict[str, str] | None = None,
    parents: dict[str, list[str]] | None = None,
    polarity: dict[str, Literal["positive", "negative", "unknown"]] | None = None,
    states: dict[str, Literal["up_down", "present_absent"]] | None = None,
    favours: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Make the owner's decision at a stage of a KMA build. Decide only as the user decides.

    Use only an action that get_kma_builds lists in the build's "next_actions":
    - "accept_variables": accept is the list of chosen proposal keys (four to
      six); edits rewords their definitions (10 to 400 characters each). In a
      build from the map, states gives the pair of states of each accepted
      concept whose "choose_states" is true.
    - "accept_definitions": accept is the list of definition keys to keep; edits
      as above.
    - "accept_structure": accept is true. parents, optional, replaces the
      structure: each variable and the outcome with their parents, at most
      three each, and every variable must reach the outcome. In a reader
      build, polarity sets link signs, keyed "parent->child". A build from the
      map refuses polarity: an arrow's sign is its documents'. When the
      build's "tables_from" is "arrows", favours is required: for each parent
      of the outcome, the outcome state that the parent's first state favours.
      To reject the structure, stop or revise the build.
    - "publish": the perspective joins the KMA's published model. CrowdSmart
      then queues the readings of the KMA's open cases, in the background.
    - "stop": end the build. This cannot be undone.
    - "revise": start a new build at the variables, with this build's
      perspective, brief, choices and wording carried over, and stop this one
      if it is open. The result is the new build. Use it when the build awaits
      "take_published", "too_large" or "stop_or_restart", or to rebuild a
      published perspective.
    A build that a source repair started belongs to the repair. Publish it with
    publish_kma_source_repair, not here: "publish" here skips the repair's
    preview check and its refit. "stop" or "revise" ends the repair for the
    perspective.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
        build_id: Build ID, from get_kma_builds (for example "b1").
        action: The decision.
        accept: The accepted keys for accept_variables and accept_definitions;
            true for accept_structure.
        edits: New definitions, by variable key.
        parents: The structure that you set, for accept_structure.
        polarity: Link signs, for accept_structure in a reader build.
        states: For accept_variables in a build from the map: "up_down" or
            "present_absent", by concept key.
        favours: For accept_structure when the tables come from the arrows: an
            outcome state, by the key of each parent of the outcome.
    """
    path = f"{kma_v2(agent_id)}/build/{build_id}"
    if action == "revise":
        return _build(await api.call("POST", f"{path}/revise", json={}))
    body: dict[str, Any] = {}
    if accept is not None:
        body["accept"] = accept
    if edits:
        body["edits"] = edits
    if parents is not None:
        body["parents"] = parents
    if polarity:
        body["polarity"] = polarity
    if states:
        body["states"] = states
    if favours:
        body["favours"] = favours
    return _build(await api.call("POST", f"{path}/{action}", json=body))


@kma_build.tool(annotations=READS)
async def get_kma_map_changes(agent_id: Id, build_id: Id) -> dict[str, Any]:
    """Show how a KMA's causal map has changed since a published build was made from it.

    For a published build whose "source" is "map" (get_kma_builds). The report
    compares the map of the build's domain sources as it is now with the
    model: "added" lists the arrows between the model's concepts that the model
    lacks, each with its sign, evidence and quotes; "gone" the model's arrows
    that the map no longer has; "turned" the arrows whose sign changed ("then"
    and "now"); and "concepts_gone" the model's variables that are no longer on
    the map. "read" is false when there is no map now. This reports only:
    nothing is rebuilt. To take the changes in, revise the build with
    decide_kma_build, as the owner decides.

    Args:
        agent_id: ID of a KMA you can read.
        build_id: A published build from the map, from get_kma_builds.
    """
    path = f"{kma_v2(agent_id)}/build/{build_id}/map-changes"
    return await api.call("GET", path)


BUILD_REQUESTS = "/api/kma/v2/build-requests"


@kma_build.tool(annotations=CHANGES)
async def submit_kma_build_request(
    request: dict[str, Any], request_key: str | None = None
) -> dict[str, Any]:
    """Ask CrowdSmart to make a panel of KMAs from one build request: the domain, a KMA for each perspective with its sources, and the cases.

    CrowdSmart's worker reads and checks each document, and sets aside one
    that is undated, dated after its cutoff, too short, a duplicate,
    unreadable or about a market price. It makes the domain and one KMA for
    each perspective, stores the accepted documents as reviewed and tagged
    domain sources, starts each build, and makes the build's first three
    decisions by its screening rule. Publishing each perspective stays the
    owner's decision (decide_kma_build). The reply gives the "request_id" and
    "request_key" at once: follow the request with get_kma_build_request.

    Send a request first with check_only true: CrowdSmart reads and reports
    everything, and stores nothing. Show the user the report, with the
    documents set aside. While a request has only been a check, any field can
    change when it is sent again under its request_key, for example to correct
    a document's "title" or "published".

    Send it again with the same request_key and check_only false only when the
    user decides it in the conversation: it then makes the domain and the
    KMAs, which cannot be deleted here, and queues model calls up to the
    limit. From then on its workspace, domain, perspectives and cases are
    fixed, and a new panel is a new request. Other fields, for example the
    limit, can still change, but a domain, a stored document and a started
    build stay as they are. The new KMAs learn from outcomes from the start
    (see create_kma).

    A request on an existing domain ("domain_id") can replace what the domain
    has. "criteria" replaces the domain's criteria. A "schedule" for a case
    already there keeps its evidence links, but replaces its max_chars and its
    freeze date (none given removes the date). Leave both out unless the user
    decides to replace them.

    On any domain, CrowdSmart writes a request's schedules and criteria once,
    and leaves alone what someone changes after the request was sent. But a
    request sent again with a change, for example a higher limit, writes them
    again, over what was changed meanwhile.

    The request's fields (CrowdSmart refuses a field that it does not know):
    - "workspace": the community that the KMAs belong to, from
      list_my_communities. You must belong to it.
    - "domain": a new domain, with name, description, outcome (key,
      definition, states, target), profile_fields and subject_field, as for
      create_kma_domain. Or "domain_id", a domain you own: one of the two.
    - "base_rate": optional, with a new domain only.
    - "sources_rule": "text", the rule under which a document is accepted for
      the owner, recorded with each document, and "min_chars", the smallest
      document kept.
    - "perspectives": one or more, each with "name" (the KMA's name),
      "build_name" (the perspective's key in the model: lower-case letters,
      digits and underscores), "perspective" (one sentence: what it reads
      for) and "sources". "brief" is optional, at most 600 characters:
      without one, CrowdSmart drafts it, and the perspective waits for
      accept_kma_build_brief.
    - "cases": optional, each with case_id, title, question,
      resolution_criterion and as_of (YYYY-MM-DD), and optionally profile
      (with the case's subject), practice, evidence and schedule (max_chars,
      and freeze_at with freeze_by for a set freeze date).
    - A document in "sources" or "evidence" is a link ({"url", "title"}) or
      one of a Knowledge Agent that you own ({"agent_id", "document_id"}).
      "published" (YYYY-MM-DD) is optional: it replaces the date that
      CrowdSmart reads in the document.
    - "limit": the most model calls that the request may queue. Required.
    - "check_only": true or false. This tool requires it.
    - Optional: "generation_mode" ("foundation_assisted" or "strict_corpus"),
      "build_source" ("reader", or "map" with "tables": "arrows" or
      "elicitation"), and "criteria" (as for set_kma_domain_criteria).

    Args:
        request: The request, with the fields above.
        request_key: The "request_key" of an earlier send of this request, to
            send it again: letters, digits and _ . : - (at most 80). Omit it
            for a new request: CrowdSmart makes one.
    """
    if not isinstance(request.get("check_only"), bool):
        raise ToolError(
            'Say whether this request is a check: give "check_only" in the request, '
            + "true to read and report without storing anything, or false to make the "
            + "panel, as the user decides."
        )
    body: dict[str, Any] = {"request": request}
    if request_key is not None:
        body["request_key"] = request_key
    return await api.call("POST", BUILD_REQUESTS, json=body)


@kma_build.tool(annotations=READS)
async def list_kma_build_requests() -> dict[str, Any]:
    """List the KMA build requests that you sent, each with its stage.

    Each request has its "request_id", the "name" of its domain, whether it is
    "check_only", its "stage" and when the stage was written ("at"). Read one
    with get_kma_build_request.
    """
    return await api.call("GET", BUILD_REQUESTS)


@kma_build.tool(annotations=READS)
async def get_kma_build_request(request_id: Id) -> dict[str, Any]:
    """Show a KMA build request and where it stands. For the person who sent it.

    "status"."stage" says where the request is: "waiting for the worker",
    "checking (check only)", "checked: nothing stored (check only)", "waiting:
    documents checked so far", "building", "waiting for the owner" or
    "published: every perspective". "sent again: waiting for the worker" means
    that the rest of "status" is still the report on the earlier send, whose
    stage is "earlier_stage". "stopped: " with a reason means that a pass
    failed: the request stays open, and CrowdSmart tries it again. "status"
    also has:
    - "documents": each document with its role, its publication date and
      where the date was read ("date_from"), and the later dates that its text
      gives ("later_dates"). It is "accepted" (the rule's text), "set_aside"
      (the reasons) or still "waiting" (for what). "stored" true means that its
      KMA holds it; for a case's evidence, "holder" names that KMA.
      "date_mismatch" true means that it is stored with another publication
      date ("stored_published") than this report's "published": show the user
      both. A stored document that could not be read this time has "not_read"
      with the reason, and is not set aside. "next_try" says from when
      CrowdSmart asks again for a document that it could not read.
    - "perspectives": by name, each one's KMA ("agent_id"), its "brief" (a
      "draft" waits for accept_kma_build_brief) and its "build": its ID,
      stage, what it awaits and the screening rule's decisions. Carry a build
      on with get_kma_builds and decide_kma_build.
    - "owner": what waits on the owner. For an archived KMA it says that the
      KMA "was not created": the KMA exists, and the request goes on with it
      once restore_kma restores it.
    - "cases" and "notes": what was done with each case and with the criteria.
      A schedule or criteria "left alone" because they "changed since
      submission" can be the request's own: CrowdSmart says so also after the
      request wrote them. get_kma_case_freezes (kma_cases toolset) and
      get_kma_domain show what is in force.
    - "limit": the limit and the model calls "counted" against it. A request
      stopped at its limit goes on when it is sent again with a higher one.
    "queue" says how many model calls wait, the request's own and others'.
    "request" is the request as last sent.

    Args:
        request_id: The "request_id" from submit_kma_build_request or
            list_kma_build_requests.
    """
    return await api.call("GET", f"{BUILD_REQUESTS}/{request_id}")


@kma_build.tool(annotations=CHANGES)
async def accept_kma_build_brief(
    request_id: Id, perspective: str, brief: str
) -> dict[str, Any]:
    """Give the brief of a perspective for which a build request gave none. For the person who sent the request.

    CrowdSmart drafts a brief for such a perspective and waits: its build
    starts, and queues model calls, once a brief is accepted. Show the user the
    draft ("status"."perspectives" in get_kma_build_request), and use this only
    with the brief that the user accepted or worded in the conversation.

    Args:
        request_id: The build request.
        perspective: The perspective's "name" in the request.
        brief: The brief: the draft as shown, or the user's own wording, at
            most 600 characters.
    """
    path = f"{BUILD_REQUESTS}/{request_id}/brief"
    body = {"perspective": perspective, "brief": brief}
    return await api.call("POST", path, json=body)


Switch = Literal[
    "counts",
    "predict",
    "lessons",
    "notify",
    "count_once",
    "reliability",
    "confidence",
    "learned_base_rate",
    "pool",
    "jam_claims",
]


@kma_build.tool(annotations=READS)
async def get_kma_switches(agent_id: Id) -> dict[str, Any]:
    """Show a KMA's switches, and every change with who made it and why.

    "count_once" is on by default. A KMA made with create_kma or a build
    request since 8 December 2026 also starts with "counts", "lessons" and
    "reliability" on. Every other switch is off until the owner turns it on:
    - "counts": learn from each resolved case (a refit of each perspective).
      A refit that passes its check is published without asking.
    - "predict": record a prediction before every reading.
    - "lessons": open a candidate lesson from each wrong call.
    - "notify": send its questions to people.
    - "count_once": a statement that several documents repeat counts once in
      the forecast.
    - "reliability": people's case facts enter at each person's reliability,
      learned from the domain's resolved cases.
    - "confidence": a person's stated confidence sets the starting point of
      their claim's reliability.
    - "learned_base_rate": the domain's resolved cases add to the base-rate
      row's counts.
    - "pool": the KMA's forecast is its perspectives' pooled number, not their
      equal mean, once the pool has passed its check.
    - "jam_claims": a build from the causal map also counts the claims from
      Jams that the map holds.
    "history" starts with each default, marked "by": "default", and can hold
    switches that no longer exist ("kar", "jam"). "sending" says whether the
    server sends messages at all.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
    """
    return await api.call("GET", f"{kma_v2(agent_id)}/adaptive")


@kma_build.tool(annotations=CHANGES)
async def set_kma_switch(
    agent_id: Id, switch: Switch, on: bool, reason: str
) -> dict[str, Any]:
    """Turn one of a KMA's switches on or off, with the reason.

    Set the switches that an experiment calls for before its first freeze, the
    same for every KMA of one arm. See get_kma_switches for what each switch
    does. A switch changes how the KMA forecasts or learns from then on: set
    one only as the KMA's owner decides.

    Before the KMA has a published model, CrowdSmart takes one change only: to
    turn off "counts", "lessons" or "reliability" on a KMA that started with
    it on. It refuses any other (error 409).

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
        switch: The switch, as get_kma_switches names it.
        on: The new setting.
        reason: Why it changes. Recorded with the change.
    """
    body = {"switch": switch, "on": on, "reason": reason}
    return await api.call("POST", f"{kma_v2(agent_id)}/adaptive", json=body)
