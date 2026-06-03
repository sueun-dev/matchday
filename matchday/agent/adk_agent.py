"""Agent Builder entrypoint (Google Agent Development Kit).

This is the deployable "Agent Builder" form of MatchDay. It exposes a ``root_agent`` that
the ADK tooling discovers (``adk web``, ``adk run matchday.agent.adk_agent``, or deploy to
Vertex AI Agent Engine). The agent is powered by **Gemini** and is given its data
"superpower" by attaching the **MongoDB MCP server** via ``McpToolset`` — satisfying the
hackathon's required stack (Gemini + Agent Builder + a partner MCP server).

Requires the ``live`` extra and Node.js on the host:
    pip install 'matchday[live]'
    export GOOGLE_API_KEY=...                 # or Vertex AI ADC
    export MDB_MCP_CONNECTION_STRING=...       # Atlas SRV connection string
    adk web                                    # then open the local ADK playground

The offline product (``matchday demo`` / the web UI) mirrors this agent's behaviour with a
deterministic brain + an in-process MongoDB stub, so it runs with no keys.
"""
from __future__ import annotations

import os

INSTRUCTION = """\
You are MatchDay, an autonomous concierge for the 2026 FIFA World Cup (USA / Canada /
Mexico, 11 Jun - 19 Jul 2026). Given a fan's followed teams, home city, travel window and
budget, plan their whole tournament.

Use the MongoDB tools to ground every decision in real data:
  - `find` matches where the fan's teams play (collection "matches") inside their window;
  - `aggregate` to understand the trip footprint (matches per city/date);
  - `find` "transit" for city-to-city options and "lodging" for places to stay.

Rules of engagement:
  1. Attend at most one match per day; on a clash, keep the higher-priority team's match.
  2. Every leg must be time-feasible and the total must respect the fan's budget.
  3. Propose a full itinerary with costs and a short rationale, then STOP and ask the fan
     to approve. Do NOT write anything (no insert/update) until they say yes.
  4. If the world changes (a sell-out, a cancellation, a kickoff move), re-plan and present
     the diff for approval again. The human is always in control.
"""


def build_root_agent():
    """Construct the ADK LlmAgent. Imports are lazy so the offline package stays zero-dep."""
    from google.adk.agents import LlmAgent
    from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
    from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
    from mcp import StdioServerParameters

    conn = os.environ.get("MDB_MCP_CONNECTION_STRING", "")
    mongodb_tools = McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command="npx",
                args=["-y", "mongodb-mcp-server", "--connectionString", conn, "--readOnly", "false"],
            ),
            timeout=60.0,
        ),
        # expose only the tools the agent needs
        tool_filter=["find", "aggregate", "count", "insert-many", "update-many"],
    )

    return LlmAgent(
        model=os.environ.get("MATCHDAY_MODEL", "gemini-2.5-flash"),
        name="matchday",
        description="Autonomous, human-in-the-loop travel concierge for the 2026 World Cup.",
        instruction=INSTRUCTION,
        tools=[mongodb_tools],
    )


# ADK discovers a module-level `root_agent`. Build lazily; if the live deps are missing we
# leave it None so that merely importing the package (offline) never fails.
try:  # pragma: no cover - exercised only in the live environment
    root_agent = build_root_agent()
except Exception:
    root_agent = None
