"""MCP server for CrowdSmart: Knowledge Agents, Jams, Knowledge Model Agents and models.

The server offers a small set of tools for the Knowledge Agent, Jam, Knowledge
Model Agent and model workflows of the CrowdSmart platform, in toolsets. It starts
with the default toolsets unless CROWDSMART_TOOLSETS or --toolsets names others. A
toolset turns on the toolsets that it requires. See README.md for its scope.
"""

import argparse
import os
import sys
from collections.abc import Iterable, Sequence
from typing import Any

from mcp.server import MCPServer

from crowdsmart_mcp import app
from crowdsmart_mcp.api import MISSING_KEY
from crowdsmart_mcp.app import OPENING, Toolset

# isort: off
from crowdsmart_mcp import (
    knowledge_agents,
    jams,
    kmas,
    kma_history,
    kma_documents,
    kma_build,
    kma_cases,
    kma_learning,
    kma_corrections,
    models,
    jam_claims,
)
# isort: on

# The tool modules. Importing one registers its tools with their toolsets, so the
# order of the imports above is the order of the tools within a toolset.
MODULES = (
    knowledge_agents,
    jams,
    kmas,
    kma_history,
    kma_documents,
    kma_build,
    kma_cases,
    kma_learning,
    kma_corrections,
    models,
    jam_claims,
)

# Every toolset by name, in the order of the server's instructions.
TOOLSETS: dict[str, Toolset] = {toolset.name: toolset for toolset in app.TOOLSETS}
# The toolsets of a server that is started with no choice.
DEFAULT = ("knowledge_agents", "jams", "kmas")

__all__ = ["DEFAULT", "TOOLSETS", "build", "main", "resolve"]


def resolve(spec: str | None) -> tuple[str, ...]:
    """The toolsets that a choice turns on, in the order of TOOLSETS.

    A choice is a list of toolset names with commas between them. "default" stands
    for the default toolsets and "all" for every toolset. No choice is "default".
    Each toolset named turns on the toolsets that it requires, and those turn on
    theirs. Raise ValueError for a name that is not a toolset.
    """
    names = [name.strip() for name in (spec or "").split(",")]
    waiting: list[str] = []
    for name in [name for name in names if name] or ["default"]:
        if name == "all":
            waiting.extend(TOOLSETS)
        elif name == "default":
            waiting.extend(DEFAULT)
        elif name in TOOLSETS:
            waiting.append(name)
        else:
            raise ValueError(
                f'Unknown toolset "{name}" in CROWDSMART_TOOLSETS or --toolsets. '
                + f"The toolsets are {', '.join(TOOLSETS)}. "
                + f'"default" is {", ".join(DEFAULT)}, and "all" is every toolset.'
            )
    chosen: set[str] = set()
    while waiting:
        name = waiting.pop()
        if name not in chosen:
            chosen.add(name)
            waiting.extend(TOOLSETS[name].requires)
    return tuple(name for name in TOOLSETS if name in chosen)


def build(names: Iterable[str]) -> MCPServer[Any]:
    """A server with the tools and the instructions of these toolsets, and no others.

    Give it the names that resolve returns: it does not add the toolsets that a
    toolset requires.
    """
    toolsets = [TOOLSETS[name] for name in names]
    instructions = "\n\n".join(
        [OPENING, *(toolset.instructions for toolset in toolsets)]
    )
    server: MCPServer[Any] = MCPServer("crowdsmart", instructions=instructions)
    for toolset in toolsets:
        for fn, annotations in toolset.tools:
            server.add_tool(fn, annotations=annotations)
    return server


def main(argv: Sequence[str] | None = None) -> None:
    """Run the server over stdio, with the toolsets that the environment or argv names."""
    parser = argparse.ArgumentParser(
        prog="crowdsmart-mcp", description="MCP server for CrowdSmart."
    )
    _ = parser.add_argument(
        "--toolsets",
        default=os.environ.get("CROWDSMART_TOOLSETS"),
        help=(
            f"toolset names with commas between them: {', '.join(TOOLSETS)}, "
            + '"default" or "all". Without it, CROWDSMART_TOOLSETS, then "default"'
        ),
    )
    args = parser.parse_args(argv)
    if not os.environ.get("CROWDSMART_API_KEY"):
        sys.exit(MISSING_KEY)
    try:
        names = resolve(args.toolsets)
    except ValueError as error:
        sys.exit(str(error))
    build(names).run(transport="stdio")
