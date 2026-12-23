"""The people a KMA asks, and what it learns: the cohort, needs, questions and lessons.

A domain's cohort is the people invited to answer its KMAs' questions. A KMA raises a
need when it would like an answer, for example after a wrong call, and its owner asks
the need of cohort members. The tools that state a probability row, withdraw an answer
and revise a model with the answers are in kma_corrections.
"""

import asyncio
from typing import Any, Literal

from mcp.server.mcpserver.exceptions import ToolError

from crowdsmart_mcp import api
from crowdsmart_mcp.api import ADDS, CHANGES, DOMAINS, QUEUES, READS, Id, kma_v2
from crowdsmart_mcp.app import kma_learning


@kma_learning.tool(annotations=QUEUES)
async def list_kma_needs(agent_id: Id) -> dict[str, Any]:
    """List what a KMA would like people to answer ("needs"), and the questions asked so far.

    A need is raised by a published build or refit, a resolved case or a
    corrected outcome: for example a model row whose answers disagree, a link
    the passages split on, or a wrong call. A Jam raises none. Ask a need with
    ask_kma_need. Each question shows its wording (once CrowdSmart's worker
    has worded it), respondents, answer-by date, status and answers. Asking
    works out the KMA's needs afresh, so CrowdSmart refuses an archived KMA
    (error 409) until it is restored.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
    """
    needs, questions = await asyncio.gather(
        api.call("GET", f"{kma_v2(agent_id)}/needs"),
        api.call("GET", f"{kma_v2(agent_id)}/questions"),
    )
    return {**needs, "questions": questions["questions"]}


@kma_learning.tool(annotations=ADDS)
async def ask_kma_need(
    agent_id: Id,
    need_id: Id,
    addressed_to: list[str],
    context: str = "none",
    answer_by: str | None = None,
) -> dict[str, Any]:
    """Ask a KMA's need of members of its domain's cohort.

    The question is worded on CrowdSmart's worker, then sent in CrowdSmart and by
    email, but only while the KMA's "notify" switch is on (set_kma_switch,
    kma_build toolset) and the server sends messages ("sending" in
    get_kma_cohort). Otherwise each message is recorded as a dry run. Only
    the people named can answer. Ask only the people the user names: this can
    send them email.

    Args:
        agent_id: ID of a KMA you own. Not an archived one.
        need_id: An open need, from list_kma_needs.
        addressed_to: Account IDs of cohort members ("user_id" in get_kma_cohort).
        context: What context the question carries (default "none").
        answer_by: ISO date after today. Default: seven days from today.
    """
    body: dict[str, Any] = {"addressed_to": addressed_to, "context": context}
    if answer_by is not None:
        body["answer_by"] = answer_by
    return await api.call("POST", f"{kma_v2(agent_id)}/needs/{need_id}/ask", json=body)


@kma_learning.tool(annotations=READS)
async def get_kma_cohort(domain_id: Id) -> dict[str, Any]:
    """Show a domain's cohort: the people invited to answer its KMAs' questions.

    Each person has a state ("invited", "member", "declined" or "removed"), why
    they were invited and, once a member, their account ID. "sends" gives each
    invitation email's outcome. "sending" says whether the server sends email
    at all: when it is false, an invitation is recorded as a dry run and no
    email goes out.

    Args:
        domain_id: A domain you own, or one that a KMA of yours, archived or
            not, is attached to.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/cohort")


@kma_learning.tool(annotations=ADDS)
async def invite_to_kma_cohort(domain_id: Id, email: str, why: str) -> dict[str, Any]:
    """Invite a person to a domain's cohort. CrowdSmart emails them an invitation.

    They accept by signing in with that email address. The email says why they
    were chosen. Invite only people the user names. The email goes out only
    when the server sends messages ("sending" in get_kma_cohort): otherwise
    the reply's "outcomes" record a dry run, and the person is invited but not
    told.

    Args:
        domain_id: A domain you own, or one that a KMA of yours is attached to.
            When that KMA is archived, CrowdSmart refuses (error 409) until it
            is restored.
        email: The person's email address.
        why: Why this person is invited. It is shown in the invitation.
    """
    path = f"{DOMAINS}/{domain_id}/cohort/invite"
    return await api.call("POST", path, json={"email": email, "why": why})


@kma_learning.tool(annotations=CHANGES)
async def remove_from_kma_cohort(domain_id: Id, email: str) -> dict[str, Any]:
    """Remove a person from a domain's cohort, or withdraw their invitation.

    A member can also leave the cohort of any domain: they remove their own
    email address.

    Args:
        domain_id: A domain you own, or one that a KMA of yours is attached to.
            When that KMA is archived, CrowdSmart refuses (error 409) until it
            is restored.
        email: The person's email address, from get_kma_cohort.
    """
    path = f"{DOMAINS}/{domain_id}/cohort/remove"
    return await api.call("POST", path, json={"email": email})


@kma_learning.tool(annotations=READS)
async def list_kma_lessons(domain_id: Id) -> dict[str, Any]:
    """List a domain's lessons: the candidates that wrong calls opened, and what their owners stated of them.

    For the owner of the domain or of one of its KMAs, archived or not. When a
    case resolves against a KMA's call, and the KMA's "lessons" switch is on
    (set_kma_switch, kma_build toolset), CrowdSmart opens a candidate lesson.
    "switches" says, for each active KMA, whether that switch is on. Each
    lesson has its "id", its "status" ("hypothesis", "tested" or "withdrawn"),
    its "events", and its "record": the statement so far ("cause", "effect",
    "measure", "rule", "check"), its "kind", and "raised_from": the KMA, the
    case, its forecast, the outcome ("realised") and the surprise in bits.
    "case" gives the case's title and outcome.

    "raised_from"."explain" shows why the forecast missed: for each
    perspective, the readings that moved it most away from the outcome.
    "quotes" gives the words that the reader quoted for each such reading
    (keyed "passage|variable"), and "passages" the text or the document of
    each passage. Say where the explanation comes from: "from" is "freeze"
    when the readings are the frozen forecast's. With "freeze_not_replayed",
    the freeze could not be worked out again, and the readings are those of
    the model as it stands. If "matches_freeze" is then false, they are not
    the readings behind the frozen forecast.

    A lesson is the owner's hypothesis. No tool here tests a lesson, widens it
    to all domains, or writes one that no wrong call raised.

    Args:
        domain_id: The domain.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/lessons")


@kma_learning.tool(annotations=CHANGES)
async def state_kma_lesson(
    domain_id: Id,
    lesson_id: Id,
    reason: str,
    cause: str | None = None,
    effect: str | None = None,
    measure: str | None = None,
    rule: str | None = None,
    check: str | None = None,
    kind: Literal["process", "domain"] | None = None,
) -> dict[str, Any]:
    """State a lesson: name its cause, and any other part of it, with the reason. Each change is a new version.

    For the domain's owner, or the owner of the KMA whose wrong call raised
    the lesson. When that KMA is archived, CrowdSmart refuses its owner (error
    409) until it is restored. Use this only with the cause as the owner gave
    it in the conversation: do not state your own reading of the miss as the
    owner's.
    The parts left out keep their text, and the record of what raised the
    lesson never changes. CrowdSmart refuses a withdrawn lesson, and a lesson
    that belongs to all domains. The reply is the lesson as it now stands.

    Args:
        domain_id: The lesson's domain.
        lesson_id: The lesson's "id", from list_kma_lessons.
        reason: Why the lesson changes. Recorded with the change.
        cause: What caused the wrong call.
        effect: What the cause led to.
        measure: How the cause can be measured.
        rule: What to do differently.
        check: How to tell whether the rule works.
        kind: "process" (how the KMA is built or read) or "domain" (how the
            domain behaves).
    """
    parts = {
        "cause": cause,
        "effect": effect,
        "measure": measure,
        "rule": rule,
        "check": check,
        "kind": kind,
    }
    changes = {key: value for key, value in parts.items() if value is not None}
    if not changes:
        raise ToolError(
            "Give at least one part of the lesson to state: cause, effect, measure, "
            + "rule, check or kind."
        )
    path = f"{DOMAINS}/{domain_id}/lessons/{lesson_id}/revise"
    return await api.call("POST", path, json={"reason": reason, **changes})


@kma_learning.tool(annotations=CHANGES)
async def withdraw_kma_lesson(
    domain_id: Id, lesson_id: Id, reason: str
) -> dict[str, Any]:
    """Withdraw a lesson, with the reason. This cannot be undone.

    For the domain's owner, or the owner of the KMA whose wrong call raised
    the lesson. When that KMA is archived, CrowdSmart refuses its owner (error
    409) until it is restored. The lesson stays on record, marked "withdrawn",
    and can no longer be stated. Withdraw a lesson only when its owner decides
    it in the conversation. The reply is the lesson as it now stands.

    Args:
        domain_id: The lesson's domain.
        lesson_id: The lesson's "id", from list_kma_lessons.
        reason: Why the lesson is withdrawn. Recorded with the change.
    """
    path = f"{DOMAINS}/{domain_id}/lessons/{lesson_id}/withdraw"
    return await api.call("POST", path, json={"reason": reason})
