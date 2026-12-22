"""Tests for the server as a whole: its toolsets and tools, their safety hints, errors and startup."""

import json
import re
from pathlib import Path

import httpx2
import pytest
from mcp import Client
from mcp.types import Tool

from crowdsmart_mcp import server
from tests.helpers import FakeApi, call_tool, error_text

pytestmark = pytest.mark.anyio

# The tools of each toolset, in the order of the server's instructions.
TOOLS: dict[str, set[str]] = {
    "knowledge_agents": {
        "list_my_communities",
        "list_community_members",
        "list_knowledge_agents",
        "create_knowledge_agent",
        "update_knowledge_agent",
        "set_knowledge_agent_visibility",
        "ask_knowledge_agent",
        "list_documents",
        "read_document",
        "upload_document",
        "get_document_status",
        "add_text_document",
        "delete_document",
        "check_corpus_quality",
        "list_document_dates",
        "set_document_publication_date",
        "get_knowledge_agent_causal_map",
        "get_answer_claims",
        "get_agent_history",
    },
    "jams": {
        "list_jams",
        "get_jam",
        "create_jam",
        "launch_jam",
        "add_agents_to_jam",
        "get_jam_agents_waiting",
        "get_jam_results",
        "get_jam_responses",
        "get_jam_fault_line",
        "carry_on_jam_agents",
        "invite_to_jam",
        "submit_jam_response",
    },
    "kmas": {
        "list_kmas",
        "list_kma_domains",
        "get_kma_domain",
        "get_kma_model",
        "get_kma_forecast",
        "run_kma_model",
        "get_kma_run",
        "list_kma_case_jams",
        "get_kma_scoreboard",
        "get_kma_gain_report",
        "get_kma_ledger",
    },
    "kma_documents": {
        "list_kma_documents",
        "read_kma_extraction",
        "review_kma_document",
        "tag_kma_document",
    },
    "kma_build": {
        "create_kma_domain",
        "set_kma_domain_subject",
        "set_kma_domain_target",
        "set_kma_domain_criteria",
        "create_kma",
        "enable_kma",
        "attach_kma_to_domain",
        "archive_kma",
        "restore_kma",
        "check_kma_build_preflight",
        "start_kma_build",
        "get_kma_builds",
        "decide_kma_build",
        "get_kma_map_changes",
        "submit_kma_build_request",
        "list_kma_build_requests",
        "get_kma_build_request",
        "accept_kma_build_brief",
        "get_kma_switches",
        "set_kma_switch",
        "get_kma_stale_sources",
        "start_kma_source_repair",
        "get_kma_source_repair",
        "publish_kma_source_repair",
        "publish_kma_refit",
    },
    "kma_cases": {
        "add_kma_case",
        "set_kma_case_profile",
        "set_kma_case_as_of",
        "set_kma_case_freeze_date",
        "freeze_kma_forecast",
        "get_kma_case_freezes",
        "start_kma_case_jam",
        "get_kma_case_collective",
        "accept_kma_case_collective",
        "freeze_kma_case_collective",
        "get_kma_panel_record",
        "resolve_kma_case",
        "mark_kma_case_unscored",
        "correct_kma_case_outcome",
        "retract_kma_case_outcome",
        "get_kma_stale_outcomes",
        "get_kma_reading_corrections",
        "set_aside_kma_reading",
        "restore_kma_reading",
        "give_kma_reading",
        "retry_kma_failed_call",
    },
    "kma_learning": {
        "list_kma_needs",
        "ask_kma_need",
        "get_kma_cohort",
        "invite_to_kma_cohort",
        "remove_from_kma_cohort",
        "state_kma_row",
        "withdraw_kma_answer",
        "start_kma_revision",
        "publish_kma_revision",
        "list_kma_lessons",
        "state_kma_lesson",
        "withdraw_kma_lesson",
    },
    "kma_history": {
        "get_kma_history",
        "get_kma_published_version",
        "get_kma_build_record",
        "get_kma_frozen_forecast",
    },
    "models": {"run_model", "get_model_version", "get_model_run", "list_models"},
    "jam_claims": {
        "list_my_jam_contributions",
        "offer_jam_contribution",
        "list_jam_claims",
    },
}
ALL_TOOLS = {tool for tools in TOOLS.values() for tool in tools}
# The toolset of each tool.
OWNER = {tool: toolset for toolset, tools in TOOLS.items() for tool in tools}

# The toolsets that each choice turns on: the toolsets named, and the toolsets that
# their work cannot finish without.
TURNS_ON: dict[str, tuple[str, ...]] = {
    "knowledge_agents": ("knowledge_agents",),
    "jams": ("knowledge_agents", "jams"),
    "kmas": ("kmas",),
    "kma_documents": ("knowledge_agents", "kmas", "kma_documents"),
    "kma_build": ("knowledge_agents", "kmas", "kma_documents", "kma_build"),
    "kma_cases": ("knowledge_agents", "jams", "kmas", "kma_documents", "kma_cases"),
    "kma_learning": ("kmas", "kma_learning"),
    "kma_history": ("kmas", "kma_history"),
    "models": ("models",),
    "jam_claims": ("knowledge_agents", "jams", "jam_claims"),
}

READ_ONLY = {
    "list_my_communities",
    "list_community_members",
    "list_knowledge_agents",
    "list_documents",
    "read_document",
    "get_document_status",
    "check_corpus_quality",
    "list_document_dates",
    "list_jams",
    "get_jam",
    "get_jam_agents_waiting",
    "get_jam_results",
    "get_jam_responses",
    "get_jam_fault_line",
    "list_kma_domains",
    "get_kma_domain",
    "get_kma_scoreboard",
    "list_kma_case_jams",
    "get_kma_gain_report",
    "get_kma_ledger",
    "list_kmas",
    "list_kma_documents",
    "read_kma_extraction",
    "check_kma_build_preflight",
    "get_kma_model",
    "get_kma_switches",
    "get_kma_cohort",
    "get_kma_run",
    "get_kma_history",
    "get_kma_published_version",
    "get_kma_build_record",
    "get_kma_frozen_forecast",
    "get_kma_stale_outcomes",
    "get_kma_reading_corrections",
    "get_kma_stale_sources",
    "get_kma_source_repair",
    "get_model_version",
    "get_model_run",
    "get_kma_map_changes",
    "list_kma_build_requests",
    "get_kma_build_request",
    "get_kma_case_freezes",
    "get_kma_panel_record",
    "list_kma_lessons",
    "list_models",
    "get_knowledge_agent_causal_map",
    "get_answer_claims",
    "get_agent_history",
    "list_my_jam_contributions",
    "list_jam_claims",
}
DESTRUCTIVE = {
    "update_knowledge_agent",
    "set_knowledge_agent_visibility",
    "delete_document",
    "set_document_publication_date",
    "set_kma_case_profile",
    "review_kma_document",
    "enable_kma",
    "tag_kma_document",
    "decide_kma_build",
    "set_kma_switch",
    "remove_from_kma_cohort",
    "correct_kma_case_outcome",
    "retract_kma_case_outcome",
    "set_aside_kma_reading",
    "give_kma_reading",
    "restore_kma_reading",
    "retry_kma_failed_call",
    "withdraw_kma_answer",
    "publish_kma_revision",
    "start_kma_source_repair",
    "publish_kma_source_repair",
    "publish_kma_refit",
    "set_kma_domain_subject",
    "set_kma_domain_criteria",
    "archive_kma",
    "restore_kma",
    "submit_kma_build_request",
    "accept_kma_build_brief",
    "set_kma_case_as_of",
    "set_kma_case_freeze_date",
    "accept_kma_case_collective",
    "state_kma_lesson",
    "withdraw_kma_lesson",
    "offer_jam_contribution",
}
# Not read-only, because they can queue model calls on CrowdSmart's worker.
QUEUE_ONLY = {
    "get_kma_builds",
    "get_kma_forecast",
    "list_kma_needs",
    "get_kma_case_collective",
}


def tools_of(*toolsets: str) -> set[str]:
    return {tool for toolset in toolsets for tool in TOOLS[toolset]}


async def offered(toolsets: str | None) -> dict[str, Tool]:
    """The tools that a server started with this choice of toolsets offers."""
    async with Client(server.build(server.resolve(toolsets))) as client:
        return {tool.name: tool for tool in (await client.list_tools()).tools}


def test_each_toolset_has_exactly_its_own_tools():
    assert list(server.TOOLSETS) == list(TOOLS)
    registered = {
        name: [fn.__name__ for fn, _ in toolset.tools]
        for name, toolset in server.TOOLSETS.items()
    }
    assert {name: set(tools) for name, tools in registered.items()} == TOOLS
    # No tool is in two toolsets, or twice in one.
    assert sum(len(tools) for tools in registered.values()) == len(ALL_TOOLS)


async def test_server_offers_the_default_toolsets_without_a_choice():
    assert server.DEFAULT == ("knowledge_agents", "jams", "kmas")
    assert set(await offered(None)) == tools_of(*server.DEFAULT)


@pytest.mark.parametrize("toolset", list(TOOLS))
async def test_a_toolset_offers_its_tools_and_those_of_the_toolsets_it_turns_on(
    toolset: str,
):
    assert set(await offered(toolset)) == tools_of(*TURNS_ON[toolset])


@pytest.mark.parametrize(
    ("toolsets", "turned_on"),
    [
        ("default,models", ("knowledge_agents", "jams", "kmas", "models")),
        ("kma_learning,kma_history", ("kmas", "kma_learning", "kma_history")),
        ("all", tuple(TOOLS)),
    ],
)
async def test_server_offers_only_the_chosen_toolsets(
    toolsets: str, turned_on: tuple[str, ...]
):
    assert set(await offered(toolsets)) == tools_of(*turned_on)


async def test_every_tool_has_its_safety_hints():
    tools = await offered("all")

    hints = {
        name: tool.annotations
        for name, tool in tools.items()
        if tool.annotations is not None
    }
    assert set(hints) == set(tools)
    assert {name for name, hint in hints.items() if hint.read_only_hint} == READ_ONLY
    destructive = {name for name, hint in hints.items() if hint.destructive_hint}
    assert destructive == DESTRUCTIVE
    idempotent = {name for name, hint in hints.items() if hint.idempotent_hint}
    assert idempotent == QUEUE_ONLY


def in_order(*names: str) -> tuple[str, ...]:
    return tuple(name for name in server.TOOLSETS if name in names)


@pytest.mark.parametrize(
    ("toolsets", "names"),
    [
        (None, server.DEFAULT),
        ("", server.DEFAULT),
        (" , ", server.DEFAULT),
        ("default", server.DEFAULT),
        ("all", tuple(server.TOOLSETS)),
        ("models, default", in_order(*server.DEFAULT, "models")),
        ("models,kmas,models", in_order("kmas", "models")),
        ("default,all", tuple(server.TOOLSETS)),
        *((toolset, in_order(*turned_on)) for toolset, turned_on in TURNS_ON.items()),
        # A toolset that another turned on is not turned on twice.
        (
            "kma_cases,jams,kma_build",
            in_order(*TURNS_ON["kma_cases"], *TURNS_ON["kma_build"]),
        ),
    ],
)
def test_a_choice_turns_on_its_toolsets_and_what_they_require_in_order(
    toolsets: str | None, names: tuple[str, ...]
):
    assert server.resolve(toolsets) == names


def test_the_requirements_of_the_toolsets_have_no_cycle():
    def requires(name: str, path: tuple[str, ...]) -> None:
        assert name not in path, f"{' -> '.join(path)} -> {name}"
        for required in server.TOOLSETS[name].requires:
            assert required in server.TOOLSETS
            requires(required, (*path, name))

    for name in server.TOOLSETS:
        requires(name, ())


def test_an_unknown_toolset_is_refused_with_the_names():
    with pytest.raises(ValueError, match='Unknown toolset "modls"') as error:
        _ = server.resolve("default,modls")

    assert all(name in str(error.value) for name in server.TOOLSETS)


def test_instructions_cover_only_the_chosen_toolsets():
    default = server.build(server.DEFAULT).instructions
    everything = server.build(server.TOOLSETS).instructions
    assert default is not None
    assert everything is not None

    for tool in ("ask_knowledge_agent", "launch_jam", "get_kma_forecast"):
        assert tool in default
    for tool in ("get_kma_history", "publish_kma_source_repair", "run_model"):
        assert tool not in default
        assert tool in everything


# Words of the instructions that look like tool names and are not: the toolsets,
# three arguments and three reply fields.
NOT_TOOLS = {
    *TOOLS,
    "agent_ids",
    "as_of",
    "send_invitations",
    "author_id",
    "jam_claim",
    "run_id",
}


def test_the_instructions_name_only_tools_that_exist():
    everything = server.build(server.TOOLSETS).instructions
    assert everything is not None

    words = set(re.findall(r"[a-z]+(?:_[a-z]+)+", everything))

    assert words - ALL_TOOLS - NOT_TOOLS == set()


@pytest.mark.parametrize(
    ("toolsets", "count"),
    [
        (None, 42),
        ("all", 115),
        ("kma_build,kma_cases", 92),
        ("kma_build,kma_cases,kma_learning", 104),
        ("models", 4),
    ],
)
async def test_the_server_offers_the_number_of_tools_that_the_readme_gives(
    toolsets: str | None, count: int
):
    assert len(await offered(toolsets)) == count


def test_the_readme_has_one_row_for_each_tool():
    readme = (Path(__file__).parent.parent / "README.md").read_text()

    rows = re.findall(r"^\| `([a-z_]+)` \| .* \|$", readme, flags=re.MULTILINE)

    # The Toolsets tables have rows for the toolsets and for the choice "all".
    tools = [row for row in rows if row not in (*TOOLS, "all")]
    assert sorted(tools) == sorted(ALL_TOOLS)
    assert set(TOOLS) <= set(rows)


def named_tools(text: str) -> list[tuple[str, str]]:
    """Each tool that a text names, with the 120 characters that follow the name."""
    text = " ".join(text.split())
    return [
        (match.group(), text[match.end() : match.end() + 120])
        for match in re.finditer(r"[a-z]+(?:_[a-z]+)+", text)
        if match.group() in ALL_TOOLS
    ]


@pytest.mark.parametrize("toolset", list(TOOLS))
async def test_a_text_names_a_tool_that_is_not_offered_only_with_its_toolset(
    toolset: str,
):
    """A user who turns on one toolset is not sent to a tool that the server lacks.

    The instructions and descriptions of a server may name a tool of a toolset that
    is not on, for a separate job, when the toolset's name follows.
    """
    names = server.resolve(toolset)
    instructions = server.build(names).instructions
    assert instructions is not None
    tools = await offered(toolset)
    texts = {"the instructions": instructions}
    for name, tool in tools.items():
        texts[name] = f"{tool.description} {json.dumps(tool.input_schema)}"

    unmarked = [
        f"{where} names {tool} without ({OWNER[tool]} toolset)"
        for where, text in texts.items()
        for tool, after in named_tools(text)
        if tool not in tools and f"{OWNER[tool]} toolset" not in after
    ]

    assert unmarked == []


async def test_every_request_sends_the_api_key(api: FakeApi):
    routes, requests = api
    routes["GET", "/api/collaborations/active"] = httpx2.Response(
        200, json={"collaborations": []}
    )

    _ = await call_tool("list_jams")

    assert {request.headers["Authorization"] for request in requests} == {
        "Bearer crc_test"
    }


async def test_api_errors_reach_the_client(api: FakeApi):
    routes, _ = api
    routes["GET", "/api/knowledge-agents/a1/documents"] = httpx2.Response(
        403, json={"detail": "Not authorized to access this knowledge agent"}
    )

    result = await call_tool("list_documents", agent_id="a1")

    assert error_text(result).endswith(
        "CrowdSmart API error 403: Not authorized to access this knowledge agent"
    )


async def test_validation_errors_name_the_field(api: FakeApi):
    routes, _ = api
    routes["POST", "/api/knowledge-agents/a1/text"] = httpx2.Response(
        422,
        json={
            "detail": [
                {"loc": ["body", "title"], "msg": "Field required"},
                {"loc": ["body", "text"], "msg": "Input should be a string"},
            ]
        },
    )

    result = await call_tool("add_text_document", agent_id="a1", title="t", text="x")

    assert error_text(result).endswith(
        "CrowdSmart API error 422: body.title: Field required; body.text: Input should be a string"
    )


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (
            httpx2.Response(200, text="<html>login</html>"),
            "not JSON: <html>login</html>",
        ),
        (
            httpx2.Response(307, headers={"location": "/elsewhere"}),
            "CrowdSmart API error 307",
        ),
        (httpx2.Response(422, json={"detail": ["bad input"]}), "bad input"),
    ],
)
async def test_unexpected_responses_are_reported(
    api: FakeApi, reply: httpx2.Response, message: str
):
    routes, requests = api
    routes["GET", "/api/knowledge-agents/a1/documents"] = reply

    result = await call_tool("list_documents", agent_id="a1")

    assert message in error_text(result)
    assert len(requests) == 1  # a redirect is not followed


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        (
            "ask_knowledge_agent",
            {"agent_id": "../human-auth/api-key#", "question": "q"},
        ),
        ("ask_knowledge_agent", {"agent_id": "a1", "question": "q", "as_of": ""}),
        (
            "ask_knowledge_agent",
            {"agent_id": "a1", "question": "q", "as_of": "2026-06-30T00:00:00"},
        ),
        ("list_document_dates", {"agent_id": "a1/../../human-auth"}),
        (
            "set_document_publication_date",
            {"agent_id": "a1", "document_id": "d1#", "published": None, "reason": "r"},
        ),
        (
            "set_document_publication_date",
            {
                "agent_id": "a1",
                "document_id": "d1",
                "published": "14 March",
                "reason": "r",
            },
        ),
        (
            "delete_document",
            {"agent_id": "a1", "document_id": "../../a1?force_delete=true"},
        ),
        ("delete_document", {"agent_id": "a1?force_delete=true#", "document_id": "d1"}),
        ("list_documents", {"agent_id": "a1%2F..%2F"}),
        ("launch_jam", {"jam_id": "j1/../../human-auth/api-key"}),
        ("get_jam_agents_waiting", {"jam_id": "j1/../j2"}),
        ("get_jam_fault_line", {"jam_id": "j1?x=1#"}),
        ("get_agent_history", {"agent_id": "a1/../../human-auth/api-key"}),
        ("get_agent_history", {"agent_id": "a1", "limit": 0}),
        ("get_agent_history", {"agent_id": "a1", "limit": 501}),
        # CrowdSmart answers a kind that it does not know with an empty page.
        ("get_agent_history", {"agent_id": "a1", "kinds": ["answered"]}),
        ("read_document", {"agent_id": "a1", "document_id": "d1", "max_chars": -1}),
        ("get_kma_domain", {"domain_id": "d1/../../human-auth/api-key"}),
        ("get_kma_forecast", {"agent_id": "a1", "case_id": "c1?agent=x#"}),
        (
            "decide_kma_build",
            {"agent_id": "a1", "build_id": "b1/../../b2", "action": "publish"},
        ),
        (
            "freeze_kma_forecast",
            {"domain_id": "d.1", "case_id": "c1", "agent_id": "a1"},
        ),
        ("get_model_version", {"version_id": "v1/../../models"}),
        ("get_model_run", {"run_id": "r1?caller=x#"}),
        ("get_kma_run", {"agent_id": "a1", "run_id": "../history"}),
        ("get_kma_history", {"agent_id": "a1/../../a2"}),
        (
            "get_kma_build_record",
            {"agent_id": "a1", "kind": "build", "record_id": "b1/../../published/1"},
        ),
        (
            "get_kma_build_record",
            {"agent_id": "a1", "kind": "plan", "record_id": "b1"},
        ),
        (
            "get_kma_frozen_forecast",
            {"domain_id": "d1", "case_id": "c1/../c2", "agent_id": "a1"},
        ),
        (
            "correct_kma_case_outcome",
            {
                "domain_id": "d1",
                "case_id": "c1/../../c2/resolve#",
                "state": "s",
                "source": "s",
                "date": "2026-10-28",
                "reason": "r",
                "replaces": 1,
            },
        ),
        (
            "set_aside_kma_reading",
            {"agent_id": "a1", "case_id": "c1?x=1", "call": "k", "reason": "r"},
        ),
        (
            "publish_kma_revision",
            {"agent_id": "a1", "revision_id": "a1/../../refit/r1", "model_sha256": "m"},
        ),
        ("get_kma_source_repair", {"agent_id": "a1", "repair_id": "../stale"}),
        ("publish_kma_refit", {"agent_id": "a1", "refit_id": "r1/../../revise"}),
    ],
)
async def test_invalid_arguments_send_no_request(
    api: FakeApi, tool: str, arguments: dict[str, object]
):
    _, requests = api

    result = await call_tool(tool, **arguments)

    assert result.is_error
    assert requests == []


async def test_unreachable_api_is_reported(api: FakeApi):
    routes, _ = api
    routes["GET", "/api/knowledge-agents/a1/documents"] = httpx2.ConnectError(
        "Connection refused"
    )

    result = await call_tool("list_documents", agent_id="a1")

    assert "Could not reach CrowdSmart" in error_text(result)


def test_main_exits_without_an_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CROWDSMART_API_KEY", raising=False)

    with pytest.raises(SystemExit) as exit_info:
        server.main([])

    assert "CROWDSMART_API_KEY" in str(exit_info.value.code)


@pytest.mark.parametrize("source", ["environment", "argument"])
def test_main_exits_for_an_unknown_toolset(
    monkeypatch: pytest.MonkeyPatch, source: str
):
    monkeypatch.setenv("CROWDSMART_API_KEY", "crc_test")
    monkeypatch.delenv("CROWDSMART_TOOLSETS", raising=False)
    if source == "environment":
        monkeypatch.setenv("CROWDSMART_TOOLSETS", "modls")

    with pytest.raises(SystemExit) as exit_info:
        server.main(["--toolsets", "modls"] if source == "argument" else [])

    assert 'Unknown toolset "modls"' in str(exit_info.value.code)


class StubServer:
    def run(self, transport: str) -> None:
        assert transport == "stdio"


@pytest.mark.parametrize(
    ("environment", "argv", "names"),
    [
        (None, [], server.DEFAULT),
        ("models", [], ("models",)),
        # The argument takes the place of the environment variable.
        ("modls", ["--toolsets", "models"], ("models",)),
    ],
)
def test_main_starts_the_chosen_toolsets(
    monkeypatch: pytest.MonkeyPatch,
    environment: str | None,
    argv: list[str],
    names: tuple[str, ...],
):
    monkeypatch.setenv("CROWDSMART_API_KEY", "crc_test")
    monkeypatch.delenv("CROWDSMART_TOOLSETS", raising=False)
    if environment is not None:
        monkeypatch.setenv("CROWDSMART_TOOLSETS", environment)
    built: list[tuple[str, ...]] = []

    def build(chosen: tuple[str, ...]) -> StubServer:
        built.append(chosen)
        return StubServer()

    monkeypatch.setattr(server, "build", build)

    server.main(argv)

    assert built == [names]
