"""Knowledge Model Agent (KMA) tools that read: domains, models, forecasts and scores.

A KMA forecasts the cases of one domain. A domain is a kind of decision: an outcome with
its states, and the profile fields that describe a case. A case is one question in the
domain, with an as-of date and a resolution criterion. A KMA is a Knowledge Agent that
holds one or more perspective models: Bayesian belief networks built from its domain
sources in a staged build that the owner approves. A domain's panel is its KMAs. A
forecast reads the case's evidence through CrowdSmart's pinned reader. Its model calls
run on CrowdSmart's worker, so reading results arrive later.

These are the tools that any signed-in user, or any reader of the KMA, may call. The
tools that make, work and correct KMAs are in kma_documents, kma_build, kma_cases,
kma_learning and kma_corrections. run_kma_model and get_kma_run are in kma_history.
"""

import asyncio
from typing import Any

from crowdsmart_mcp import api
from crowdsmart_mcp.api import DOMAINS, QUEUES, READS, Id, kma_v2
from crowdsmart_mcp.app import kmas


@kmas.tool(annotations=READS)
async def list_kma_domains() -> dict[str, Any]:
    """List every KMA domain: its outcome, number of cases and the KMAs that work on it.

    "yours" marks the domains you own. Only a domain's owner, or the owner of a KMA
    attached to it, adds cases to it. "kma_ids" lists every attached KMA,
    archived ones included: get_kma_domain says which are archived.
    """
    user, result = await asyncio.gather(api.me(), api.call("GET", DOMAINS))
    return {
        "domains": [
            {
                "id": domain["id"],
                "name": domain["name"],
                "yours": domain["owner"] == user["user_id"],
                "outcome": domain["outcome"],
                "cases": domain["cases"],
                "kma_ids": domain["kmas"],
            }
            for domain in result["domains"]
        ]
    }


def _base_rate_summary(base_rate: dict[str, Any] | None) -> dict[str, Any] | None:
    if not base_rate:
        return None
    table: dict[str, Any] = base_rate.get("table") or {}
    rows: list[Any] = table.get("rows") or []
    return {
        "table_id": table.get("table_id"),
        "version": table.get("version"),
        "rows": len(rows),
        "rules": base_rate.get("rules"),
        "cell_fields": base_rate.get("cell_fields"),
    }


def case_summary(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "case_id": case["case_id"],
        "title": case["title"],
        "question": case["question"],
        "as_of": case["as_of"],
        "profile": case["profile"],
        "bindings": case.get("bindings") or {},
        "resolution_criterion": case["resolution_criterion"],
        "practice": case.get("practice", False),
        "resolution": case.get("resolution"),
        "not_scored": case.get("unscored"),
        "as_of_history": case.get("as_of_history") or [],
    }


@kmas.tool(annotations=READS)
async def get_kma_domain(domain_id: Id) -> dict[str, Any]:
    """Show a KMA domain: its outcome, profile fields, base-rate table, criteria, cases and KMAs.

    Each case shows its question, profile, as-of date, resolution criterion and,
    once decided, its resolution or why it is not scored. "as_of_history" lists
    each move of the case's as-of date, with who moved it and when. "practice"
    cases are forecast and resolved like the others but never scored. The
    base-rate table is summarized: its rules and number of rows.
    "subject_field" is the profile field that names each case's subject.
    "criteria" are the owner's questions that a Jam on a case asks beside the
    case's own question. A resolved case has "resolved_at": the position of its
    outcome in the domain's record, which a correction of the outcome names.
    "resolution_history" lists the outcomes that a correction or a retraction
    replaced, with who replaced them, why, and "replaced_at": the position in
    the domain's record of the record that replaced them.

    "kma_ids" lists every KMA attached to the domain. "active_kma_ids" are
    those that are not archived. "archived_kma_ids" are archived: such a KMA
    stays attached, its documents still count as evidence and its frozen
    forecasts are still scored, but it has no automatic forecasting until it
    is restored (restore_kma, kma_build toolset).

    Args:
        domain_id: Domain ID, from list_kma_domains.
    """
    user, state = await asyncio.gather(
        api.me(), api.call("GET", f"{DOMAINS}/{domain_id}")
    )
    domain = state["domain"]
    resolved_at: dict[str, int] = state["resolved_at"]
    return {
        "id": domain["id"],
        "name": domain["name"],
        "description": domain.get("description"),
        "yours": domain["owner"] == user["user_id"],
        "outcome": domain["outcome"],
        "profile_fields": domain["profile_fields"],
        "subject_field": domain.get("subject_field"),
        "template_fields": domain.get("template_fields") or [],
        "base_rate": _base_rate_summary(domain.get("base_rate")),
        "criteria": state.get("criteria") or [],
        "cases": [
            {
                **case_summary(case),
                "resolved_at": resolved_at.get(case_id),
                "resolution_history": case.get("resolution_history") or [],
            }
            for case_id, case in state["cases"].items()
        ],
        "kma_ids": state["kmas"],
        "active_kma_ids": state.get("active", state["kmas"]),
        "archived_kma_ids": state.get("archived") or [],
    }


@kmas.tool(annotations=READS)
async def list_kmas(archived: bool = False) -> dict[str, Any]:
    """List the KMAs you own, in every community, with their domains.

    A KMA is also a Knowledge Agent: ask_knowledge_agent (knowledge_agents
    toolset) answers from its documents, and that toolset's document tools
    manage them. "documents" counts its documents, those still being processed
    included. A KMA that its owner has offered to someone else has
    "transfer_offer".

    An archived KMA is not in this list. CrowdSmart reads no new case evidence
    for it by itself and freezes none of its forecasts, but work that was
    already under way goes on (see archive_kma, kma_build toolset). CrowdSmart
    refuses new work on it (error 409), and the reads of its builds, needs and
    switches, until it is restored (restore_kma, kma_build toolset). Its owner
    can still read its documents, models, forecasts and history.
    get_kma_forecast then works a forecast out from the readings already
    recorded.

    Args:
        archived: List your archived KMAs instead. "archived" says who
            archived each one, when and why. A KMA has no "archived" when
            CrowdSmart has no record of that.
    """
    listed, domains = await asyncio.gather(
        api.call(
            "GET",
            "/api/knowledge-model-agents",
            params={"archived": "true"} if archived else {},
        ),
        api.call("GET", DOMAINS),
    )
    domain_of = {
        agent_id: domain["id"]
        for domain in domains["domains"]
        for agent_id in domain["kmas"]
    }
    kmas: list[dict[str, Any]] = []
    for agent in listed["agents"]:
        kma = {
            "id": agent["id"],
            "name": agent["name"],
            "community_id": agent["community_id"],
            "domain_id": domain_of.get(agent["id"]),
            "documents": agent["document_count"],
            "created_at": agent.get("created_at"),
        }
        for key in ("archived", "transfer_offer"):
            if key in agent:
                kma[key] = agent[key]
        kmas.append(kma)
    return {"kmas": kmas}


@kmas.tool(annotations=READS)
async def get_kma_model(agent_id: Id, version: int | None = None) -> dict[str, Any]:
    """Show a KMA's published models: each perspective's network.

    For each perspective: its variables ("nodes") with their states, definitions
    and parents, the outcome's prior, and each variable's "relevance": how far
    that variable alone can move the outcome. The top-level "version" is the
    number of the published definition shown. Each publication (a build, a
    refit, a revision, a rollback or a copy from another KMA) adds a version,
    from 1 up, and no version changes later.

    Args:
        agent_id: ID of a KMA you can read.
        version: A published version number, to see the models as published
            then. Omit for the latest.
    """
    params = {} if version is None else {"version": version}
    return await api.call("GET", f"{kma_v2(agent_id)}/model", params=params)


@kmas.tool(annotations=QUEUES)
async def get_kma_forecast(agent_id: Id, case_id: Id) -> dict[str, Any]:
    """Show a KMA's current forecast for a case of its domain, and why.

    "base_rate" is the starting probability (or "elicited" when the domain has
    no matching base-rate row). For each perspective model: "prior" (before
    reading), "forecast" (after reading) and "evidence": each reading of an
    admitted passage, with the variable, the state likelihoods, the source
    document, the quote and the recorded "call" that made it ("read_by":
    "person" marks the owner's own reading). "support" counts the documents
    and readings behind each variable, by the state that the readings favour.
    It leaves out the readings that favour no state, and the variables that
    have none.

    "average" is the KMA's forecast: the equal mean of its models. When the
    KMA's "pool" switch is on and the pool has passed its check
    ("pool"."used" is true), "average" is the pool's number instead, and
    "pool" gives its "confidence_bits". "admission" shows which documents were
    admitted or set aside, and why. "readings_waiting" counts passages not yet
    read: asking queues their readings on CrowdSmart's worker, so ask again
    later. For an archived KMA, asking queues nothing. A forecast is scored
    only once it is frozen (freeze_kma_forecast, kma_cases toolset).

    Show "read_coverage" with the forecast: of the reading calls, how many
    stated a state and entered ("accepted"), stated none ("not_stated"), found
    the document about another subject ("off_subject"), were refused by the
    checks ("rejected"), "failed", or are "waiting". A reading that is
    rejected, failed or waiting gives no evidence, which leaves the forecast
    nearer its base rate. "assumptions" lists the forecasting settings that
    CrowdSmart marks as not yet settled, each with its file, version, status
    and note: the forecast rests on them, so say so with it.

    "definition_warnings" is the reader's own check of how the variables are
    defined. "variables" names those with a state that two readers of one
    sentence could disagree on, because it is a matter of degree ("degree") or
    of someone's opinion ("opinion"), and says "why". It is only a warning: it
    changes no forecast, it misses some definitions and it can mark a sound
    one. "reader" false means that nothing was asked, and "waiting" and
    "failed" count the definitions for which the answer is not known.

    "definition_version" is the published version that made the forecast.
    "counted_once" (with the "count_once" switch, on by default) lists the
    readings left out because an earlier document makes the same statement
    ("dropped"), and the matches that are kept: those that lean the other way
    ("opposite") and near matches ("near"). "duplicate_passages" maps each
    passage left out as a copy to the passage kept. "reliability" appears with
    the "reliability" or the "confidence" switch: the weight of each person's
    facts.

    "failed_calls" lists the calls that failed, which retry_kma_failed_call
    (kma_cases toolset) can ask for again. "reading_corrections" shows the
    reading corrections that apply to this case, and "withdrawn_sources" the
    perspectives built from a source document since withdrawn or changed (see
    get_kma_stale_sources, kma_build toolset). Each of these two is null when
    there is none.

    Args:
        agent_id: KMA ID, from list_kmas or a domain's kma_ids.
        case_id: A case of the KMA's domain, from get_kma_domain.
    """
    belief = await api.call("GET", f"{kma_v2(agent_id)}/cases/{case_id}/belief")
    if not belief["published"]:
        return {"published": False}
    forecast: dict[str, Any] = {
        "published": True,
        "domain_id": belief["domain"],
        "case_id": case_id,
        "definition_version": belief.get("definition_version"),
        "average": belief["average"],
        "base_rate": belief["base_rate"],
        "perspectives": belief["perspectives"],
        "facts": belief["facts"],
        "admission": belief["admission"],
        "readings_waiting": belief["readings_waiting"],
        "readings_failed": belief["readings_failed"],
        "readings_rejected": belief["readings_rejected"],
        "read_coverage": belief.get("read_coverage"),
        "duplicate_passages": belief.get("duplicate_passages"),
        "complete": belief["complete"],
        "failed_calls": belief["failed_calls"],
        "reading_corrections": belief.get("reading_corrections"),
        "withdrawn_sources": belief.get("withdrawn_sources"),
        "definition_warnings": belief.get("definition_warnings"),
        "assumptions": belief.get("assumptions") or [],
    }
    # Present only when the KMA's switch for each is on.
    for key in ("pool", "counted_once", "reliability"):
        if key in belief:
            forecast[key] = belief[key]
    return forecast


@kmas.tool(annotations=READS)
async def get_kma_scoreboard(domain_id: Id) -> dict[str, Any]:
    """Score a domain's frozen forecasts against the resolved cases, by KMA.

    For each KMA: hits, Brier score and log loss, the same scores for its forecast
    before reading (base rate and fixed facts only), and the cases missed or not
    scored. A KMA can freeze a case more than once. Its Brier score and log
    loss for the case are then means over the days each freeze was in force, up
    to the outcome's date ("in_force"), and its hit is judged on the freeze in
    force on that date. A forecast frozen after the outcome's date is scored
    too, and counted again apart in "made_after_outcome": a hit there is not
    evidence of skill. "days_ahead" says how long before the outcome's date a
    forecast was frozen. Report both beside the hit counts.

    "assumptions" lists the forecasting settings that CrowdSmart marks as not
    yet settled, each with its file, version, status and note. Every score here
    rests on them: say so with the scores.

    The mean of a panel's members always gains over disagreeing members, so
    that gain alone is not evidence of skill. The panel's own forecast is the
    collective model of a Jam on the case, not the members' mean
    (get_kma_panel_record, kma_cases toolset).

    Args:
        domain_id: Domain ID, from list_kma_domains.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/scoreboard")


@kmas.tool(annotations=READS)
async def list_kma_case_jams(domain_id: Id, case_id: Id) -> dict[str, Any]:
    """List the Jams that were started on a case of a KMA domain.

    A Jam started on a case is the panel's Jam: the domain's KMAs answer the
    case's question from their models, with the people invited, and its score
    is the panel's collective forecast for the case (get_kma_case_collective,
    kma_cases toolset). Each Jam has its "jam_id", title, who created it, the
    "url" of its page and "passes": 2 when it asks the case's question a second
    time, after the participants have read each other's reasons. A Jam is read
    like any other, by those who may read it: get_jam, get_jam_results and
    get_jam_responses (jams toolset).

    Args:
        domain_id: Domain ID, from list_kma_domains.
        case_id: A case of the domain, from get_kma_domain.
    """
    return await api.call("GET", f"{DOMAINS}/{domain_id}/cases/{case_id}/jams")


@kmas.tool(annotations=READS)
async def get_kma_gain_report(domain_id: Id, strengths: bool = True) -> dict[str, Any]:
    """Measure the gain of a domain's frozen forecasts: how far the evidence moved each forecast, and how far it should have.

    Gain is the evidence that a step admits over the resistance it meets. The
    report reads the sealed freezes: it replays nothing and writes nothing.
    - "freezes": for each case and KMA, the freeze in force (the latest, or
      for a resolved case the one in force on the outcome's date), with how
      many freezes there were ("freezes") and its "days_ahead" of the outcome.
      Each perspective shows its move from the base rate to the forecast, the
      evidence it read, its gain and the resistance it met.
    - "calibration": for each perspective, each KMA and the domain's panel,
      the calibrated gain "k" on the resolved cases it froze. 1 is calibrated;
      above 1, the evidence should have moved the forecast further; below 1,
      less; below 0, the evidence pointed away from what happened. "k" is null
      while every case so far moved the same way, and "leave_one_out" scores
      each case with k fitted on the others.
    - "group_test": whether a panel's k is above the mean of its members'.
    - "domain_cases" and "panel_pool": the domain's panel case by case, with
      its confidence, and the pooled forecast once the pool passes its check.
    - "sources": how often each person and reader was right, from the
      domain's resolved cases.
    - "not_measured": the freezes made before gain inputs were recorded.
    - "assumptions": the forecasting settings that CrowdSmart marks as not yet
      settled, each with its file, version, status and note. Every figure here
      rests on them: say so with the figures.
    With few resolved cases, a k is weakly determined: give its interval and
    the number of cases with it. The reply can be large.

    Args:
        domain_id: Domain ID, from list_kma_domains.
        strengths: Also read the strength of each perspective's outcome table,
            which works out its build again and is slower (default true).
    """
    return await api.call(
        "GET", f"{DOMAINS}/{domain_id}/gain", params={"strengths": strengths}
    )


@kmas.tool(annotations=READS)
async def get_kma_ledger(
    domain_id: Id, replay: bool = False, learning_off: bool = False
) -> dict[str, Any]:
    """Show the cost ledger of a domain: the surprise, in bits, of each forecaster at each scored case.

    The cost of a forecast is the surprise of the outcome under it: fewer bits
    is better. "config"."unit" names the unit. "cases" gives, for each scored
    case in order, the bits of each forecaster: each KMA's frozen forecast
    ("kma:<id>"), its forecast before reading ("before:<id>"), the equal mean
    of the KMAs when all of them froze the case ("panel"), and two baselines:
    equal odds ("uniform") and the frequency of the earlier outcomes
    ("running_frequency"). For a case frozen more than once, the bits are the
    mean over the days each freeze stood. "forecasters" totals each one, with
    its mean and its learning curve, and "comparisons" compares each KMA and
    the panel with the baselines, case by case. "panel" here is the members'
    equal mean, a comparator: the panel's own forecast is its collective model
    (get_kma_panel_record, kma_cases toolset).

    "assumptions" lists the forecasting settings that CrowdSmart marks as not
    yet settled, each with its file, version, status and note. Every figure
    here rests on them: say so with the figures.

    Args:
        domain_id: Domain ID, from list_kma_domains.
        replay: Also work out every frozen forecast again from its record, and
            report in "replay" how many match. Slower.
        learning_off: Also add each KMA replayed with its perspectives' first
            builds, as "learning_off:<id>": what its learning changed. Slower.
    """
    params = {"replay": replay, "learning_off": learning_off}
    return await api.call("GET", f"{DOMAINS}/{domain_id}/ledger", params=params)
