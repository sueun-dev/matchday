"""MatchDay — an autonomous, human-in-the-loop concierge for the 2026 World Cup.

The agent plans a fan's whole tournament across the 16 host cities (USA / Canada /
Mexico): which matches to chase, how to get city-to-city in time, where to stay, and
what it costs — then it asks for approval before it books anything, and re-plans when
the world changes (a match time moves, a venue swaps, a hotel sells out).

Two interchangeable layers, one orchestration loop:
  * Brain   — decides *what to do*.  Live: Gemini (via the Agent Development Kit).
              Offline: a deterministic policy, so the whole loop runs with no API key.
  * Tools   — the data "superpower".  Live: the MongoDB MCP server over Atlas.
              Offline: a faithful in-process stub exposing the same tool surface.

The core engine and web UI depend only on the Python standard library.
"""

__version__ = "0.1.0"
