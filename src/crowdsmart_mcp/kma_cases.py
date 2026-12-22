"""Work the cases of a KMA domain: add a case, freeze a forecast, record the outcome.

A case is one question of a domain, with an as-of date (the cutoff of its evidence) and
a resolution criterion. A KMA's forecast for a case stays open: a freeze is a sealed,
dated copy, and only frozen forecasts are scored. The panel's own forecast for a case is
the collective model of a Jam among its KMAs and the people invited. The tools that
correct an outcome or a reading are in kma_corrections.
"""

from typing import Annotated, Any, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, CHANGES, DOMAINS, QUEUES, READS, Day, Id
from crowdsmart_mcp.app import kma_cases
from crowdsmart_mcp.kmas import case_summary


@kma_cases.tool(annotations=ADDS)
async def add_kma_case(
    domain_id: Id,
    case_id: str,
    title: str,
    question: str,
    as_of: str,
    resolution_criterion: str,
    profile: dict[str, Any] | None = None,
    bindings: dict[str, str] | None = None,
    practice: bool = False,
) -> dict[str, Any]:
    """Add a case to a KMA domain: one question that resolves from a public record.

    A case cannot be removed once added. While it is open, its profile can
    change (set_kma_case_profile) and the domain's owner can move its as-of
    date (set_kma_case_as_of). Evidence for it is admitted only if it was
    published on or before the as-of date.

    Args:
        domain_id: A domain you own, or one that a KMA of yours is attached to.
            When that KMA is archived, CrowdSmart refuses (error 409) until it
            is restored.
        case_id: The case's ID: letters, digits, _ or - (at most 60).
        title: A short title.
        question: The question, for example "Will the FDA approve X by 30 October 2026?".
        as_of: ISO date (YYYY-MM-DD): the last publication date of admitted evidence.
        resolution_criterion: Exactly how the case resolves to each outcome state,
            with its source.
        profile: The case's values of the domain's profile fields. It must give
            the case's subject: a value for the domain's subject_field.
        bindings: The text bindings that the domain's template_fields name.
        practice: A rehearsal case: forecast, frozen and resolved, but never scored.
            Fixed when the case is added.
    """
    body = {
        "case_id": case_id,
        "title": title,
        "question": question,
        "as_of": as_of,
        "resolution_criterion": resolution_criterion,
        "profile": profile or {},
        "bindings": bindings or {},
        "practice": practice,
    }
    return await api.call("POST", f"{DOMAINS}/{domain_id}/cases", json=body)


@kma_cases.tool(annotations=CHANGES)
async def set_kma_case_profile(
    domain_id: Id, case_id: Id, field: str, value: Any
) -> dict[str, Any]:
    """Set one profile field of an open case, for example its subject. It replaces the field's earlier value.

    A forecast already frozen keeps the case as it was when it was frozen.

    Args:
        domain_id: A domain you own, or one that a KMA of yours is attached to.
            When that KMA is archived, CrowdSmart refuses (error 409) until it
            is restored.
        case_id: An open case of the domain.
        field: One of the domain's profile fields, from get_kma_domain.
        value: The field's new value, of the field's type.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/profile"
    result = await api.call("POST", path, json={"field": field, "value": value})
    return case_summary(result["case"])


@kma_cases.tool(annotations=CHANGES)
async def set_kma_case_as_of(domain_id: Id, case_id: Id, as_of: Day) -> dict[str, Any]:
    """Move an open case's as-of date: the cutoff of its evidence. For the domain's owner.

    A document published after the as-of date is left out of the case's
    evidence, so a later date lets each KMA's forecast read more: ask
    get_kma_forecast again, which queues the new readings. A freeze already
    made keeps the case as it was then. CrowdSmart refuses (error 409) a case
    that is resolved or not scored, and a date earlier than the evidence
    cutoff of a forecast already frozen for the case: a forecast is not made
    to forget what an earlier one read. Use this only with the date that the
    domain's owner gave in the conversation. The reply is the case, with each
    move of the date in "as_of_history".

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain.
        as_of: The new as-of date, as YYYY-MM-DD.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/as-of"
    result = await api.call("POST", path, json={"as_of": as_of})
    return case_summary(result["case"])


class EvidenceLink(TypedDict):
    """A document that CrowdSmart's worker collects as evidence for a case."""

    title: str
    url: str
    published: str


@kma_cases.tool(annotations=CHANGES)
async def set_kma_case_freeze_date(
    domain_id: Id,
    case_id: Id,
    freeze_at: str | None = None,
    freeze_by: str | None = None,
    max_chars: Annotated[int, Field(ge=1)] | None = None,
    evidence: list[EvidenceLink] | None = None,
) -> dict[str, Any]:
    """Set the freeze date of an open case, or remove it. For the domain's owner.

    A set freeze date closes the case's forecast for good. At the freeze time,
    CrowdSmart's worker freezes every active KMA of the case, and that freeze
    is each KMA's last for it. After the latest time, nothing is frozen. Once
    the freeze time has come, the date is fixed: CrowdSmart refuses any change
    (error 409). Without a freeze date, a forecast stays open until the case
    resolves. Set or remove a freeze date only with the times that the
    domain's owner gave in the conversation.

    The freeze date is part of the case's schedule, with the list of documents
    that the worker collects as the case's evidence and the most text kept
    from each. Setting or removing the date keeps both as they are. While a
    build request that gives the case a schedule is open, CrowdSmart puts the
    request's own freeze date back.

    For a case with no schedule yet, give both max_chars and evidence too, and
    only as the domain's owner gave them: the worker fetches each link in
    evidence and stores it as approved, tagged evidence of the case, with no
    review. Without them, CrowdSmart refuses (error 409, "this case has no
    schedule yet"). It answers the same for a case ID that the domain does not
    have: check the ID with get_kma_domain first. This tool does not replace
    the max_chars or evidence of a schedule that it finds.

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain.
        freeze_at: The freeze time, with its time zone, for example
            "2026-12-15T18:00:00-08:00". It must be still to come. Omit both
            times to remove the freeze date. A schedule with no date then
            stays as it is.
        freeze_by: The latest time at which a freeze still counts, with its
            time zone: at or after freeze_at. Give both times or neither.
        max_chars: Only for a case with no schedule, together with evidence:
            the most characters kept from each document that the worker
            collects.
        evidence: Only for a case with no schedule, together with max_chars:
            the documents that the worker collects as the case's evidence,
            each with title, url and published (YYYY-MM-DD). An empty list for
            none, which leaves the case's evidence to the document tools.
    """
    if (freeze_at is None) != (freeze_by is None):
        raise ToolError(
            "A freeze date is two times: give freeze_at and freeze_by, or neither to "
            + "remove the freeze date."
        )
    # CrowdSmart takes one of the two alone only for a case that has a schedule, whose
    # own max_chars or evidence it would then replace.
    if (max_chars is None) != (evidence is None):
        raise ToolError(
            "A case's first schedule needs both max_chars and evidence (an empty list "
            + "for none). For a case that has a schedule, leave both out."
        )
    body: dict[str, Any] = {}
    if freeze_at is not None:
        body = {"freeze_at": freeze_at, "freeze_by": freeze_by}
    if max_chars is not None:
        if freeze_at is None:
            raise ToolError(
                "max_chars and evidence make a case's first schedule, with a freeze "
                + "date: give freeze_at and freeze_by too, or leave both out."
            )
        # The worker stores each listed link as approved evidence, so this tool does
        # not replace the list of a schedule that is already there. One that someone
        # makes between this read and the write is still replaced: CrowdSmart has no
        # write that only makes a first schedule.
        listed = await api.call("GET", f"{DOMAINS}/{domain_id}/schedules")
        if listed["schedules"].get(case_id) is not None:
            raise ToolError(
                f"Case {case_id} has a schedule: this tool keeps its max_chars and "
                + "evidence as they are, so leave both out."
            )
        body |= {"max_chars": max_chars, "evidence": evidence}
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/schedule"
    result = await api.call("POST", path, json=body)
    return {"case_id": case_id, "schedule": result["schedule"]}


@kma_cases.tool(annotations=ADDS)
async def freeze_kma_forecast(
    domain_id: Id, case_id: Id, agent_id: str
) -> dict[str, Any]:
    """Freeze a KMA's forecast for a case, before the case resolves. A freeze cannot be undone.

    Freeze only when the KMA's owner decides it in the conversation. A freeze
    is a sealed, dated copy of the forecast, and it closes nothing: the KMA
    can freeze the case again, for example after new evidence, until the case
    resolves or a freeze date that the domain's owner set closes it. Only
    frozen forecasts are scored, and a case frozen more than once is scored
    over the days each freeze stood. Freezing fails while readings are still
    waiting: check get_kma_forecast first. Failed or rejected readings count as
    no evidence and are recorded with the freeze.

    "evidence_cutoff" is the freeze's cutoff: the earlier of the case's as-of
    date and the day of the freeze. "after_cutoff" counts the inputs received
    after it: the owner's reading "corrections" and people's "answers" about
    the case. "closing" appears on a freeze made at the case's set freeze
    date: it is the KMA's last for the case. "seq" is the freeze's position in
    the domain's record. "withdrawn_sources" names the perspectives that were
    built from a source since withdrawn or changed, as the freeze recorded
    them, or is null. A later repair does not change a frozen forecast.

    Args:
        domain_id: The KMA's domain.
        case_id: An open case of the domain.
        agent_id: ID of a KMA you own, attached to the domain. Not an archived
            one.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/freeze"
    frozen = await api.call("POST", path, json={"agent": agent_id})
    keys = (
        "seq",
        "case_id",
        "agent",
        "distribution",
        "predicted",
        "before_reading",
        "before_predicted",
        "base_rate",
        "perspectives",
        "evidence",
        "facts",
        "failed_calls",
        "readings_rejected",
        "evidence_cutoff",
        "after_cutoff",
        "closing",
        "definition_version",
        "method_version",
    )
    # The mark is sealed with the recorded inputs, which this receipt leaves out.
    inputs: dict[str, Any] = frozen.get("inputs_snapshot") or {}
    return {
        **{key: frozen.get(key) for key in keys},
        "withdrawn_sources": inputs.get("withdrawn_sources"),
    }


@kma_cases.tool(annotations=READS)
async def get_kma_case_freezes(domain_id: Id, case_id: Id) -> dict[str, Any]:
    """Show where a case's forecast stands: whether it is open, its dates, and every freeze of each KMA.

    For the owner of the domain or of one of its KMAs, archived or not. "open"
    is false once the case is resolved or not scored, or once its set freeze
    date has passed.
    "as_of_history" lists each move of the as-of date. "freeze_date" is the set
    freeze date, or null: its two times, whether it is "fixed" (the freeze
    time has come) and whether it has "passed". "schedule" has the case's
    max_chars and evidence list. "kmas" gives, for each KMA, "closed" (why its
    forecast is closed, or null while it is open) and its "freezes", oldest
    first. Each freeze has its "seq", when and by whom it was made, the
    distribution, the state "predicted", its "evidence_cutoff", the inputs
    received "after_cutoff", whether it is the "closing" freeze, and
    "since_last": against the freeze before it, whether the cutoff advanced
    (new evidence) and how many passages came or went, and whether the model
    was published again. A freeze with the same cutoff as the one before shows
    learning only: corrections, answers or a newer model. "names" gives each
    KMA's name. "assumptions" lists the forecasting settings that CrowdSmart
    marks as not yet settled: the forecasts rest on them, so say so with them.

    Args:
        domain_id: The domain.
        case_id: A case of the domain.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/cases/{case_id}/freezes")


@kma_cases.tool(annotations=ADDS)
async def start_kma_case_jam(
    domain_id: Id,
    case_id: Id,
    kma_ids: list[str],
    invite_emails: list[str] | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Start the panel's Jam on a case: a draft Jam among KMAs of the domain and the people invited.

    For the owner of the domain or of one of its KMAs. When that KMA is
    archived, CrowdSmart refuses (error 409) until it is restored. The Jam's
    first prompt is the case's question, asking for the probability of the
    domain's target state. Its second asks the question again of those who
    have read the others' reasons, and its score is the panel's collective
    forecast. The domain's criteria follow, each a prompt. Each KMA answers
    the case's question, both times, from its model, and the criteria from its
    documents. Only a Jam started here does that: in a Jam made with
    create_jam, a KMA answers from its documents. A KMA whose forecast has
    readings waiting gives no answer: check get_kma_forecast for each KMA
    first.

    The reply is a draft, and nothing is sent. You are its creator. Check it
    with get_jam ("url" is its page and "edit_url" its editor), then launch it
    with launch_jam, which sends the invitations, only when the user asks.
    Follow its agents with get_jam_agents_waiting, then read its model with
    get_kma_case_collective. A KMA's second answer reads its readings again
    against the others' reasons, on CrowdSmart's worker: when that takes
    longer than the Jam waits, the KMA has not failed, and carry_on_jam_agents
    asks it again.

    CrowdSmart refuses (error 409) a domain whose outcome names no target
    state (set_kma_domain_target, kma_build toolset), a KMA that is not active
    on the domain, and KMAs of different communities.

    Args:
        domain_id: The domain.
        case_id: A case of the domain.
        kma_ids: The KMAs that take part, from "active_kma_ids" in
            get_kma_domain. The Jam belongs to their community.
        invite_emails: The email addresses of the people to invite at launch,
            for example members of the domain's cohort (get_kma_cohort,
            kma_learning toolset). Invite only people the user names.
        title: The Jam's title. Default: the case's title and ID.
    """
    body: dict[str, Any] = {"kmas": kma_ids, "invite_emails": invite_emails or []}
    if title is not None:
        body["title"] = title
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/jams"
    return await api.call("POST", path, json=body)


@kma_cases.tool(annotations=QUEUES)
async def get_kma_case_collective(
    domain_id: Id, case_id: Id, jam_id: Id | None = None
) -> dict[str, Any]:
    """Show a case's collective model: the panel's forecast from its Jam, and what the forecast is measured against.

    For the owner of the domain or of one of its KMAs, archived or not.
    "forecast" is the panel's number: the probability of the "target" state,
    which is the score of the Jam's last pass, each answer weighted by its
    relevance. It is null, with "forecast_why_not", while there is none.
    "comparators" are what the forecast is measured against, and none of them
    is the panel's number: each member KMA's own forecast, the members' equal
    average, the Jam's answers averaged equally and, in a Jam of two passes,
    the first pass. A member's own forecast is worked out as it stands now, so
    asking queues the readings that it still lacks on CrowdSmart's worker, for
    every active KMA of the domain.

    "jams" lists the Jams started on the case, "accepted" names the one whose
    model the owner accepted, and "shown" the one that this reply shows: the
    one named, else the accepted one, else the latest. "model" is that Jam's
    belief network: its "prompts" with their scores, its "reasons" by
    relevance with their authors, citations and who ranked them, its "themes",
    and the agents that gave no answer ("silent"). "waiting" says what the
    Jam's agents have still to do, or is null when their part is over: the
    "step" ("answer" or "review"), the prompt, the "agents" waited for, "why"
    where a reason is recorded (for example, a KMA's readings are still with
    the worker) and when one of them was last heard of. It says what is not
    done, not whether the agents are at work on it. get_jam_agents_waiting
    says whether CrowdSmart is at work on the Jam now, and
    carry_on_jam_agents takes stopped agents on, as the user decides.
    "failed_reviews" lists the agents whose review failed.

    "disagreement" in the model shows where the member KMAs differ on the
    case's question, or is null when no answer has the record for it.
    "members" gives each KMA's factors, the strongest first, with the "effect"
    of each on that KMA's own estimate and its "direction". "both_ways" lists
    quoted words that one member reads for a factor that moves its estimate up
    and another for one that moves its estimate down: each reads them for its
    own factor, so both can be right. Many effects are real but very small: do
    not present such a factor as a push.

    A citation in "reasons" has the wrong "agent_id" and "download_url" when a
    KMA cites a document that another KMA of the domain holds: they name the
    KMA that cites it, not the one that holds it.

    "movement" gives each participant's first and second answer. "freezes"
    lists every freeze of the collective forecast, "frozen" is the one in
    force, and "score" its score once the case resolves: a mean over the days
    each freeze stood. "assumptions" lists the forecasting settings that
    CrowdSmart marks as not yet settled: the forecast and the score rest on
    them, so say so with them. The reply can be large.

    A member of the domain's cohort who owns none of its KMAs gets the model
    with "blind": true and no probability, relevance, score or "disagreement".
    Give such a person no number from elsewhere either.

    Args:
        domain_id: The domain.
        case_id: A case of the domain.
        jam_id: The Jam to show, from "jams" here or list_kma_case_jams. Omit
            it for the accepted Jam, or else the latest.
    """
    params = {} if jam_id is None else {"jam_id": jam_id}
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/collective"
    return await api.call("GET", path, params=params)


@kma_cases.tool(annotations=CHANGES)
async def accept_kma_case_collective(
    domain_id: Id, case_id: Id, jam_id: str
) -> dict[str, Any]:
    """Accept one Jam's model as a case's collective model. It replaces the Jam accepted before. For the domain's owner.

    The accepted Jam's forecast is the panel's forecast for the case, and the
    one that freeze_kma_case_collective freezes. Use this only when the
    domain's owner has read the model (get_kma_case_collective) and accepted
    it in the conversation. The owner can accept another Jam while the case is
    open, after a freeze too: a freeze names the Jam that was accepted when it
    was made, and stays as made.

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain.
        jam_id: A Jam started on the case, from get_kma_case_collective
            ("jams").
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/collective/accept"
    return await api.call("POST", path, json={"jam_id": jam_id})


@kma_cases.tool(annotations=ADDS)
async def freeze_kma_case_collective(domain_id: Id, case_id: Id) -> dict[str, Any]:
    """Freeze the collective forecast of a case's accepted Jam, before the case resolves. A freeze cannot be undone. For the domain's owner.

    Freeze only when the domain's owner decides it in the conversation. A
    freeze is a sealed, dated copy, and it closes nothing: the owner can accept
    another Jam's model and freeze again, and a case frozen more than once is
    scored over the days each freeze stood. A freeze date set on the case
    closes this forecast as it does a KMA's. CrowdSmart refuses a case with no
    accepted Jam, and a Jam with no forecast yet.

    The reply is the sealed record: the "probability" of the "target" state,
    the Jam, each prompt's score, each answer with its relevance and the hash
    of its text, and the "comparators" as they stood. "evidence_cutoff" is the
    earlier of the case's as-of date and the day of the freeze, and
    "after_cutoff" counts the Jam's answers received after it: such an answer
    could have used later news. "closing" appears on a freeze made at the
    case's set freeze date. "seq" is the freeze's position in the domain's
    record.

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain, with an accepted Jam.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/collective/freeze"
    return await api.call("POST", path)


@kma_cases.tool(annotations=READS)
async def get_kma_panel_record(domain_id: Id) -> dict[str, Any]:
    """Show a panel's record: each case's collective forecast, and its score against each comparator.

    For the owner of the domain or of one of its KMAs, archived or not.
    "cases" gives, for each case, the number of Jams started on it, the Jam
    "accepted", the forecast "frozen" (its probability, when, of which Jam,
    and how many freezes there were) and, once the case resolves, its "score":
    the Brier score and the bits of the collective forecast and of each
    comparator, as means over the days each freeze stood. "collective" and
    "comparators" give the means over the "scored" cases, each with its number
    of "cases". A comparator's "gain_bits" is its bits less the collective's:
    positive when the collective forecast did better. The comparators are each
    member KMA's own forecast ("member:<id>", named in "names"), the members'
    equal average, the Jam's answers averaged equally and, for a Jam of two
    passes, the first pass by relevance and averaged equally. The record
    claims no trend and no difference: give each mean with its number of
    cases, and claim nothing that a few cases cannot show. "assumptions" lists
    the forecasting settings that CrowdSmart marks as not yet settled: every
    score rests on them, so say so with the scores.

    Args:
        domain_id: The domain.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/collective")


@kma_cases.tool(annotations=ADDS)
async def resolve_kma_case(
    domain_id: Id, case_id: Id, state: str, source: str, date: str
) -> dict[str, Any]:
    """Record a case's outcome. For the domain's owner.

    Record an outcome only when the domain's owner gives it in the
    conversation, with its source. Frozen forecasts of the case are then scored
    (get_kma_scoreboard).
    "needs_raised" reports on each active KMA of the domain: its "status", the
    state it "called", and what it was judged "against": its frozen forecast
    in force on the outcome's date or, if it froze none, its forecast now. A
    KMA whose call was wrong raises a need ("status": "raised"), which
    list_kma_needs (kma_learning toolset) shows. With its "lessons" switch on,
    it also opens a candidate lesson ("lesson"). A KMA with its "counts" switch
    on learns from the outcome at once: CrowdSmart refits each of its
    perspectives and publishes a refit that is ready and passes its check,
    reported under "learning". An entry with no agent
    ("reliability scored") appears when a KMA's "reliability" switch is on. An
    outcome recorded wrongly is not edited: correct_kma_case_outcome or
    retract_kma_case_outcome replaces it with a new record.

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain.
        state: The outcome: one of the domain's outcome states.
        source: Where the outcome was announced, for example a URL.
        date: ISO date (YYYY-MM-DD) of the decision.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/resolve"
    result = await api.call(
        "POST", path, json={"state": state, "source": source, "date": date}
    )
    return {
        "resolution": result["case"]["resolution"],
        "needs_raised": result["surprise"],
    }


@kma_cases.tool(annotations=ADDS)
async def mark_kma_case_unscored(
    domain_id: Id, case_id: Id, reason: str
) -> dict[str, Any]:
    """Mark a case as not scored, with the reason. This cannot be undone. For the domain's owner.

    Mark a case only when the domain's owner decides it in the conversation.
    Use it for a case that cannot be scored, for example one that was settled
    or withdrawn with no decision. Do not use it because a forecast was frozen
    after the outcome's date: CrowdSmart scores such a forecast and counts it
    apart (get_kma_scoreboard, "made_after_outcome").

    Args:
        domain_id: A domain you own.
        case_id: An open case of the domain.
        reason: Why the case is not scored.
    """
    path = f"{DOMAINS}/{domain_id}/cases/{case_id}/unscored"
    result = await api.call("POST", path, json={"reason": reason})
    return {"case_id": case_id, "not_scored": result["case"]["unscored"]}
