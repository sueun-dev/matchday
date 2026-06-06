# MatchDay

**An autonomous, human-in-the-loop concierge for the 2026 FIFA World Cup.**
Tell it which teams you follow; it plans your whole tournament across the 16 host cities -
which matches to chase, how to get city-to-city in time, where to stay, and what it costs -
then asks for your approval before it books anything, and **re-plans when the world changes.**

> Built for the **Google Cloud Rapid Agent Hackathon** · **MongoDB** partner track.
> **Gemini** brain (via the **Agent Development Kit**) · **MongoDB MCP** server as the data superpower.

![MatchDay architecture](docs/images/architecture.png)

---

## Why MatchDay is an *agent*, not a chatbot

The hackathon asks for an agent that *moves beyond chat* - one that plans a multi-step
mission, uses tools to accomplish it, and **keeps you in control**. MatchDay does exactly that:

| The ask | How MatchDay answers it |
|---|---|
| **Move beyond chat** | It runs a real mission: *discover -> analyze -> route -> lodge -> propose -> book -> re-plan.* No "here's some advice" - it produces a booked, costed itinerary. |
| **Multi-step mission** | Following two teams means 6 matches in 6 cities in 17 days. It deconflicts same-day clashes, sequences travel so every leg is time-feasible, and respects your budget. |
| **Partner superpower (MCP)** | Every decision is grounded in **MongoDB** via the **MongoDB MCP server** - `find`, `aggregate`, `count`, `insert`, `update`. The aggregation pipeline *is* the trip-footprint analysis. |
| **Keep the human in control** | Planning is **read-only**. The agent **writes nothing until you approve.** Re-plans are re-proposed, never auto-booked. Every database call is on screen. |
| **Powered by Gemini** | In live mode the judgment calls (rank matches, choose flights/hotels, recover from disruptions) are made by **Gemini** through the **Agent Development Kit**. |

---

## Try it in 60 seconds (no keys, no cloud)

```bash
git clone https://github.com/sueun-dev/matchday && cd matchday
./run.sh                       # -> http://localhost:8042
```

Python 3.9+, **zero dependencies** for the demo - the engine and web UI run on the standard
library alone. Then in the browser:

1. **Plan my World Cup** - the agent queries MongoDB and builds a budget-aware, 6-city plan.
2. Watch the **Agent reasoning** and the **MongoDB MCP calls** panels fill in - every query is auditable.
3. **Approve & book** - *now* it writes the reservations (nothing was written before this).
4. **Inject disruption** -> *Hotel sells out* / *Flight cancelled* -> **Re-plan** - it recovers and
   shows you the diff, then waits for your approval again.

Prefer the terminal? `python3 -m matchday.cli demo` runs the whole narrated scenario.

---

## See it work

```
$ python3 -m matchday.cli plan
=== MatchDay plan for Sam Rivera - follows Mexico, Argentina (home Los Angeles, budget $5,000) ===
  travel Los Angeles -> Mexico City  flight  262min, $344
  stay   Mexico City: 1n Mexico City Inn ($156/n) = $156
  MATCH 2026-06-11 18:00CT  Mexico v Croatia  @ Estadio Azteca, Mexico City  ($150) <- Mexico
  ...
  TOTAL tickets $900 + transit $2,312 + lodging $735 = $3,947 / $5,000  within budget

agent reasoning (15 steps, 14 MongoDB MCP calls):
   1. discover: Searched matches for ['Mexico','Argentina'] ...: 6 candidate matches. [mcp 1]
   2. analyze:  Mapped the trip footprint: Mexico City x1, Seattle x1, ...           [mcp 2]
   ...
```

The web UI shows the same run as a timeline, with the agent's reasoning and the live MongoDB
MCP trace side by side, and a re-plan diff when the world changes.

---

## Architecture in one breath

The design separates **authority** from **intelligence** so the human stays in control:

- **Orchestrator** (`agent/core.py`) - the control plane. Issues every MongoDB query, enforces
  feasibility + budget, and is the **only** path that writes - and only after approval.
- **Brain** (`agent/brain.py`, `agent/live_brain.py`) - the judgment. `OfflineBrain` is a
  deterministic policy (powers the keyless demo + tests); `GeminiBrain` makes the same calls
  with **Gemini**, falling back to the offline policy on any error.
- **Tools** (`mcp_tools.py`) - the data superpower. `StubGateway` runs a real MongoDB
  query/aggregation subset over a **SQLite-persisted store** (bookings survive a restart);
  `LiveGateway` speaks **MCP over stdio to the MongoDB MCP server** against Atlas. **Same tool
  names, same arguments** - swapping is config-only.
- **Agent Builder entrypoint** (`agent/adk_agent.py`) - a deployable ADK `LlmAgent` +
  `McpToolset(MongoDB MCP)` for `adk web` / Agent Engine.

Full write-up with trust boundaries: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

---

## Live mode (Gemini + ADK + MongoDB MCP on your cloud)

The offline demo proves the orchestration; live mode swaps in the real brain and database.

```bash
pip install -e '.[live]'                 # google-adk, google-genai, mcp, pymongo
export GOOGLE_API_KEY=...                 # or Vertex AI ADC
export MDB_MCP_CONNECTION_STRING=...      # your Atlas SRV string
export MATCHDAY_MODE=live
./run.sh                                  # same UI, real Gemini + MongoDB MCP
```

Step-by-step (Atlas, seed import, Cloud Run): **[docs/DEPLOY.md](docs/DEPLOY.md)**.

---

## The dataset (real 2026 World Cup)

48 teams · 12 groups · **16 host cities** (USA / Canada / Mexico) · 104 matches (the host
opener is **Mexico at Estadio Azteca on 11 June**; the final is at **MetLife, NY/NJ**) ·
264 intercity transit routes (flight/train/drive, distance-derived) · 64 lodging options ·
fan profiles. Deterministically generated in [`matchday/seed.py`](matchday/seed.py) -
`python3 -m matchday.cli seed-dump out/` exports JSON for `mongoimport`.

> **Honest note on the data:** the host cities, venues, the opening match (Mexico at the
> Azteca, 11 Jun) and the final venue (MetLife) are real; the group draw, exact kickoff
> schedule, and ticket/transit/lodging *prices* are realistic but **synthetic seed data**
> (transit times are computed from real great-circle distances). It's demo data you load into
> MongoDB - swap in a live FIFA feed and real inventory and the agent logic is unchanged.

## Quality gate

```bash
python3 qa.py            # 67 checks, all green
```

Covers dataset integrity + determinism, the MongoDB query/aggregation engine, the MCP tool
gateway, the full plan/approve/re-plan loop, and the headline invariant -
**`plan()` performs zero writes; only `approve()` books.**

## Project layout

```
matchday/
  matchday/
    seed.py            deterministic 2026 World Cup dataset
    store.py           MongoDB query + aggregation engine (offline) + SQLite persistence
    mcp_tools.py       MongoDB MCP tool gateway: StubGateway (offline) / LiveGateway (Atlas)
    agent/
      core.py          orchestrator: plan -> approve -> book -> re-plan (the control plane)
      brain.py         OfflineBrain (deterministic judgment)
      live_brain.py    GeminiBrain (Gemini decisions, offline fallback)
      adk_agent.py     Agent Builder entrypoint (ADK LlmAgent + McpToolset)
    web/               dependency-free mission-control UI (stdlib http.server + vanilla ESM)
    cli.py             demo / plan / serve / seed-dump
  qa.py                67-check QA gate
  run.sh               launch the UI
```

## License

MIT - see [LICENSE](LICENSE).
