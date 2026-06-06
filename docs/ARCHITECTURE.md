# MatchDay - Architecture

![MatchDay architecture](images/architecture.png)

MatchDay is built around one idea: **separate authority from intelligence so the human
stays in control.** The agent is smart about *what to do*, but the machinery that *queries
the database and commits bookings* is deterministic, bounded, and gated on your approval.

---

## 1. Three layers, one loop

| Layer | File | Role | Trust |
|---|---|---|---|
| **Orchestrator** | `agent/core.py` | The control plane. Issues every MongoDB query, enforces feasibility + budget, assembles the itinerary, and is the **only** code that writes - and only after approval. | trusted |
| **Brain** | `agent/brain.py`, `agent/live_brain.py` | Judgment only: rank matches, choose a flight/hotel, pick a disruption-recovery action. Chooses *among options the orchestrator already proved feasible.* | untrusted (model) |
| **Tools** | `mcp_tools.py` | The data superpower: the MongoDB MCP tool surface (`find`/`aggregate`/`count`/`insert-many`/`update-many`). | trusted, read-mostly |

Because the brain only ever **chooses among pre-validated options**, a bad model decision
can pick a worse hotel - it can never book something infeasible, blow the budget silently,
or write to the database on its own.

---

## 2. The mission (multi-step, not a chat turn)

`Agent.plan()` runs a real sequence, recording a reasoning step and the MCP calls behind it:

1. **discover** - `find` matches where a followed team plays inside the fan's window.
2. **analyze** - `aggregate` the trip footprint (matches per city) - the pipeline *is* the analysis.
3. **deconflict** - at most one match per day; on a same-day clash, keep the higher-ranked team's match.
4. **route** - for each city change, `find` transit options and let the brain choose one; an
   unreachable city (e.g. after a cancellation) drops cleanly with a reason.
5. **lodge** - `find` available lodging (filtering sold-out dates) and choose within remaining budget.
6. **propose** - assemble the itinerary, total it, check the budget, write a rationale. **Status: proposed.**
7. **approve** - `Agent.approve()` is the *only* write path: it `insert`s the reservations. **Status: booked.**
8. **re-plan** - `Agent.replan()` reacts to a disruption, recomputes, and emits a **diff**. **Status: revised** (awaiting fresh approval).

## 3. The control invariant

> **`plan()` and `replan()` perform zero writes. Only `approve()` books.**

This is enforced in code (writes live solely in `approve()`) and asserted in `qa.py`
("plan() performs zero writes"). Re-plans are re-*proposed*, never auto-booked, so the human
approves again every time the plan changes.

## 4. Offline / live parity

The same orchestrator drives two interchangeable backends behind one interface:

| | Brain | Tools (data) |
|---|---|---|
| **Offline** (default, keyless) | `OfflineBrain` - deterministic policy | `StubGateway` -> `Store`: a real MongoDB query/aggregation engine, **persisted to on-disk SQLite** (bookings survive a restart) |
| **Live** (`MATCHDAY_MODE=live`) | `GeminiBrain` - Gemini via the ADK SDK, with offline fallback | `LiveGateway` -> **MongoDB MCP server** (stdio) -> Atlas |

The offline path makes the whole product runnable, **durable**, and testable with no network -
which is also why the QA gate can verify the agent (and its persistence) end to end. The live
path changes the *transport*, not the queries. Either way the agent issues the same MongoDB
operations through the same MCP tool surface.

## 5. MongoDB MCP tool surface

The gateway mirrors the official `mongodb-js/mongodb-mcp-server` tools so the swap is
config-only:

| MatchDay call | MongoDB MCP tool | Used for |
|---|---|---|
| `find(coll, filter, sort, limit)` | `find` | matches for your teams, transit, lodging |
| `aggregate(coll, pipeline)` | `aggregate` | trip footprint (`$match`/`$group`/`$sort`) |
| `count(coll, filter)` | `count` | dataset/health stats |
| `insert_many(coll, docs)` | `insert-many` | reservations (after approval) |
| `update_many(coll, filter, update)` | `update-many` | mark lodging sold-out / cancel transit |

Every call is appended to `gateway.trace` (tool, collection, args, result count, ms) - that
trace is what the UI shows as "the MongoDB queries the agent ran." The whole plan is auditable.

## 6. Agent Builder form

`agent/adk_agent.py` exposes a `root_agent` - an ADK `LlmAgent` (Gemini) with
`McpToolset(MongoDB MCP server)` - for `adk web`, `adk run`, or deployment to Vertex AI Agent
Engine. It imports lazily, so the offline package never depends on the live SDKs.

## 7. Data model (collections)

`cities`, `venues`, `matches` (group + knockout), `transit` (route per city-pair × mode),
`lodging` (4 tiers/city with availability), `fans` (profiles), `reservations` (written on
approval). All deterministically seeded in `seed.py`.
