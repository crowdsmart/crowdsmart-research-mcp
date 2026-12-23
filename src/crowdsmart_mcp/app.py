"""Toolsets: the named groups of tools that the server is built from.

A toolset is the work on one kind of thing: a domain and its KMAs, a case, the people a
KMA asks. The tool modules are by topic, and each registers its tools with the toolset
they belong to, so one module can serve several toolsets. A toolset turns on the
toolsets that its work cannot finish without ("requires"), and those turn on theirs.
"""

from collections.abc import Callable
from typing import Any

from mcp.types import ToolAnnotations

# The start of the server's instructions, before the part of each toolset.
OPENING = """\
CrowdSmart research tools. They act as the owner of the API key. The server offers its \
tools in toolsets. When a description names a tool with its toolset, for example \
"(kma_build toolset)", the server offers that tool only if it was started with that \
toolset: the user names the toolsets in CROWDSMART_TOOLSETS."""


class Toolset:
    """A named group of tools, with the part of the server's instructions about them.

    A tool module registers its tools with a toolset. The server then offers the tools
    and the instructions of the toolsets that it was started with, and of the toolsets
    that those require.
    """

    def __init__(
        self, name: str, instructions: str, requires: tuple[str, ...] = ()
    ) -> None:
        self.name: str = name
        self.instructions: str = instructions
        # The toolsets that the server turns on with this one.
        self.requires: tuple[str, ...] = requires
        self.tools: list[tuple[Callable[..., Any], ToolAnnotations]] = []

    def tool[F: Callable[..., Any]](
        self, annotations: ToolAnnotations
    ) -> Callable[[F], F]:
        """Decorator to add a tool to this toolset, with its safety hints."""

        def register(fn: F) -> F:
            self.tools.append((fn, annotations))
            return fn

        return register


knowledge_agents = Toolset(
    "knowledge_agents",
    """\
Knowledge Agents (KAs) answer questions from their own documents. Find them with \
list_knowledge_agents and ask with ask_knowledge_agent. In an answer, a sentence that \
ends with a citation such as [1] is evidence, checked against that passage. A sentence \
without a citation is the agent's reasoning, which is not checked. Use read_document to \
check a cited source. A citation with "jam_claim" is a person's or an agent's claim \
from a Jam, offered by its author: it has no document to read. \
ask_knowledge_agent with verbose shows the evidence checks, passage counts and \
settings. ask_knowledge_agent with as_of answers only from the documents published on \
or before that day (list_document_dates shows the dates): show its notices with the \
answer. get_knowledge_agent_causal_map shows the causal claims that CrowdSmart read in \
an agent's documents, and get_answer_claims the claims behind one answer. \
get_agent_history shows what an agent of yours, or you, did and was asked. Deleting a \
document cannot be undone.""",
)

jams = Toolset(
    "jams",
    """\
Jams ask Knowledge Agents (and people) to respond to prompts, then to review each \
other's responses. To have agents discuss a topic, create a few agents with \
create_knowledge_agent, each with its own perspective and documents. Then create a Jam \
with its prompts and their agent_ids (create_jam), and launch it (launch_jam). The \
agents work in the background: they answer the prompts in order, and each prompt waits \
for every review of the one before. get_jam_agents_waiting shows the agents that the \
Jam waits for, and get_jam_results the results so far; get_jam_responses shows what \
each agent wrote, with its author_id and citations. If the agents stop before every \
prompt is answered and reviewed, carry_on_jam_agents takes them on from where they \
stand. get_jam_fault_line shows the two sides that the reviews divide the participants \
into. Launch one Jam at a time when Jams share agents, and wait for its agents before \
the next. People take part in the CrowdSmart app: invite_to_jam invites them, and \
submit_jam_response gives your own response, in the user's words only. Launching a Jam \
cannot be undone, and it sends invitation emails unless send_invitations is false: \
launch a Jam, and invite people, only when the user asks for it.""",
    requires=("knowledge_agents",),
)

kmas = Toolset(
    "kmas",
    """\
Knowledge Model Agents (KMAs) forecast the cases of one domain (a kind of decision, \
with an outcome) through perspective models that their owner approves. A domain's \
panel is its KMAs, one for each perspective. list_kma_domains and get_kma_domain show \
domains and their cases; list_kmas shows your KMAs. get_kma_model shows a KMA's \
published models, and run_kma_model runs one with chosen variables fixed, without \
case evidence. get_kma_forecast gives a KMA's forecast for a case and why. \
list_kma_case_jams lists the Jams held on a case. get_kma_scoreboard scores a \
domain's frozen forecasts, get_kma_gain_report measures their gain and get_kma_ledger \
gives each forecaster's cost in bits. A forecast, a score and a gain figure each come \
with "assumptions": the forecasting settings that CrowdSmart marks as not yet \
settled. Say with any such number that it rests on them. These tools change nothing \
of a KMA. To build KMAs, to work or correct their cases, or to read their records, \
the user turns on the kma_build, kma_cases, kma_learning or kma_history toolset. \
An archived KMA can be read, but CrowdSmart refuses new work on it (error 409) until \
it is restored.""",
)

kma_documents = Toolset(
    "kma_documents",
    """\
A KMA reads only the documents that are approved and tagged. Add a document with \
add_text_document or upload_document. list_kma_documents shows each document's review \
and tag. Read each extraction as the KMA reads it (read_kma_extraction), compare it \
with the original, and approve it with review_kma_document only when the user has \
checked it. tag_kma_document tags a document as a domain source, which builds the \
KMA's models, or as evidence for one case, and states its publication date. A KMA \
admits case evidence by that date. set_document_publication_date corrects or \
withdraws it later, and list_kma_documents shows the date in force, or why a \
document has none ("undated").""",
    requires=("kmas", "knowledge_agents"),
)

kma_build = Toolset(
    "kma_build",
    """\
To make a domain and its KMAs, there are two ways. By hand: create_kma_domain, then \
create_kma on the domain, add, approve and tag its domain sources, \
check_kma_build_preflight and start_kma_build. A build's model calls run on \
CrowdSmart's worker: follow it with get_kma_builds and make each decision it waits \
for with decide_kma_build, only as the user decides. From one request: \
submit_kma_build_request names the domain, each perspective with its sources, and the \
cases, and CrowdSmart makes the panel of KMAs. Follow it with get_kma_build_request, \
accept a drafted brief with accept_kma_build_brief, and publish each build with \
decide_kma_build. set_kma_domain_subject, set_kma_domain_target and \
set_kma_domain_criteria set what an existing domain lacks. get_kma_switches and \
set_kma_switch show and set how a KMA forecasts and learns. archive_kma archives a \
KMA, and restore_kma brings it back. To repair a model that was built from a \
source since withdrawn or changed: get_kma_stale_sources, start_kma_source_repair and \
get_kma_source_repair, then publish with publish_kma_source_repair, never with \
decide_kma_build. publish_kma_refit publishes a refit. Attaching a KMA to a domain \
cannot be undone.""",
    requires=("kma_documents",),
)

kma_cases = Toolset(
    "kma_cases",
    """\
To work a domain's cases. add_kma_case adds a case; set_kma_case_profile, \
set_kma_case_as_of and set_kma_case_freeze_date change an open one. Add each case's \
evidence as documents, then approve and tag them. get_kma_forecast gives a KMA's \
forecast, freeze_kma_forecast freezes it, and get_kma_case_freezes shows every freeze \
of a case. A freeze is a sealed copy that cannot be undone, and it closes nothing: a \
forecast can be frozen again until the case resolves or a set freeze date closes it. \
The panel's forecast for a case is the collective model of a Jam among its KMAs and \
the people invited: start_kma_case_jam makes the draft, launch_jam launches it, \
get_kma_case_collective shows the model, accept_kma_case_collective accepts it and \
freeze_kma_case_collective freezes it. get_kma_panel_record scores the panel. \
resolve_kma_case records the outcome, and mark_kma_case_unscored takes a case out of \
scoring. To correct an outcome: correct_kma_case_outcome or \
retract_kma_case_outcome. To correct a reading: set_aside_kma_reading, \
give_kma_reading, restore_kma_reading or retry_kma_failed_call. A correction tool \
with preview returns its report and writes nothing: show the report, and set preview \
to false only when the user accepts it. If CrowdSmart refuses a correction because \
the fact changed, read the fact again. No correction changes a frozen forecast. \
Freeze, accept, resolve and correct only as the user decides.""",
    requires=("kma_documents", "jams"),
)

kma_learning = Toolset(
    "kma_learning",
    """\
The people a KMA asks, and what it learns from them and from outcomes. get_kma_cohort \
shows a domain's cohort; invite_to_kma_cohort and remove_from_kma_cohort change it. \
list_kma_needs lists what a KMA would like people to answer, and ask_kma_need asks a \
need of cohort members. state_kma_row states the owner's value for a probability row, \
and withdraw_kma_answer withdraws an answer or a statement. start_kma_revision fits a \
perspective again with the answers in force and shows the rows that move; \
publish_kma_revision publishes it exactly as previewed, only when the owner accepts \
it. list_kma_lessons lists the candidate lessons that wrong calls open; \
state_kma_lesson states a lesson's cause as the owner gives it, and \
withdraw_kma_lesson withdraws one. Questions go out, and lessons open, only while the \
KMA's "notify" and "lessons" switches are on (set_kma_switch, kma_build toolset). \
Invite and ask only the people the user names.""",
    requires=("kmas",),
)

kma_history = Toolset(
    "kma_history",
    """\
A KMA's owner can read its sealed records. get_kma_history lists the published \
versions, builds, refits, revisions and frozen forecasts; get_kma_published_version, \
get_kma_build_record and get_kma_frozen_forecast return one record whole, which can be \
large. An archived KMA's records stay readable.""",
    requires=("kmas",),
)

models = Toolset(
    "models",
    """\
Models: list_models lists the models that came from one Jam; run_model runs a model \
version on evidence and returns every variable's probabilities with a run_id; \
get_model_version returns the exact version; get_model_run returns the receipt of a \
past run of yours. A KMA's perspective models are not model versions: get_kma_model \
(kmas toolset) shows them.""",
)

jam_claims = Toolset(
    "jam_claims",
    """\
A contribution to a Jam can be offered to the Knowledge Agents chosen for the Jam. Its \
claims then join their causal maps (get_knowledge_agent_causal_map) under its author's \
name, and their answers may state them. No agent's owner accepts or rejects a claim: \
it stays until the author withdraws the offer. list_my_jam_contributions lists your \
contributions to a Jam, and those of your agents, with the consent wording and the \
agents that an offer goes to. offer_jam_contribution offers one, or withdraws the offer: \
show the person the consent wording word for word, with those agents' names, and offer \
only when they agree to both in the conversation. list_jam_claims lists the claims from \
Jams that an agent of yours holds.""",
    requires=("jams",),
)

# Every toolset, in the order of the server's instructions.
TOOLSETS = (
    knowledge_agents,
    jams,
    kmas,
    kma_documents,
    kma_build,
    kma_cases,
    kma_learning,
    kma_history,
    models,
    jam_claims,
)
