# MatchDay - Devpost project description

> Partner track: **MongoDB** · Stack: **Gemini + Agent Development Kit + MongoDB MCP server**

**Tagline:** Tell it which teams you follow; it plans, books, and re-plans your whole 2026
World Cup - and you approve every step.

## Inspiration
The 2026 World Cup is the biggest ever: 48 teams, 104 matches, **16 host cities across the
USA, Canada, and Mexico.** Following even two teams means chasing six matches through six
cities in seventeen days - overlapping kickoffs, intercity flights, hotels that sell out.
That's not a question you ask a chatbot; it's a **multi-step mission**. We wanted an agent
that actually runs that mission end-to-end, while never taking an irreversible action without
the fan's say-so.

## What it does
MatchDay turns a fan profile (teams, home city, travel window, budget) into a complete,
budget-aware tournament itinerary:
- **Discovers** every match your teams play in your window, and **aggregates** the trip footprint.
- **Deconflicts** same-day clashes, **sequences** city-to-city travel so each leg is feasible, and **chooses** flights and hotels within budget.
- **Proposes** the full plan with costs and a rationale - and **books nothing until you approve.**
- **Re-plans** when the world changes - a hotel sells out, a flight is cancelled, a kickoff moves - and shows you the diff, then waits for approval again.

Every database query the agent runs is shown on screen, so the whole plan is auditable.

## How we built it
- **Gemini** makes the judgment calls (ranking matches, choosing flights/hotels, recovering
  from disruptions) through the **Agent Development Kit** (`LlmAgent` + `McpToolset`).
- **MongoDB** is the data superpower, reached through the **MongoDB MCP server**
  (`find`, `aggregate`, `count`, `insert-many`, `update-many`) over an Atlas cluster.
- An **orchestrator** owns authority: it issues every query, enforces feasibility + budget,
  and is the only path that writes - and only after human approval.
- A **dependency-free web mission-control** (and a deterministic offline mode) make it run
  with no keys, so the demo never breaks and the logic is fully testable.
- The offline world is **persisted to a real on-disk SQLite database**, so approved bookings
  survive a restart - a genuine three-tier app (frontend -> REST backend -> persistent DB)
  even with no cloud, while the same operations run against MongoDB Atlas in live mode.

**Data sources:** a realistic 2026 World Cup dataset - 48 teams in 12 groups, the 16 real host
cities and venues (host opener at Estadio Azteca; final at MetLife), 104 matches, 264
intercity transit routes, lodging, and fan profiles - deterministically generated and
importable into Atlas via `mongoimport`.

## Challenges we ran into
- **Keeping the human in control.** We split *intelligence* (the model) from *authority* (the
  orchestrator) so a model decision can never book something infeasible or write on its own.
- **Determinism vs. a live model.** We built a deterministic offline brain that doubles as the
  live brain's fallback, so the product degrades gracefully and is reproducible under test.
- **Real scheduling.** One match per day, time-feasible travel between cities, budget headroom,
  and clean re-planning when an option disappears - all grounded in MongoDB aggregations.

## Accomplishments we're proud of
A genuinely agentic, **auditable**, human-in-the-loop product with a 67-check test gate that
proves the core invariant: *planning writes nothing; only approval books.*

## What we learned
MCP makes the partner integration clean - the same tool calls run against an in-process store
offline and the real MongoDB MCP server live, so we could build and verify the whole agent
without standing up cloud infra first.

## What's next
Real ticketing/airline APIs behind the same approval gate, multi-fan group trips, live FIFA
schedule sync, and a "watch party near me" mode.

## Built with
`gemini` · `google-agent-development-kit` · `model-context-protocol` · `mongodb` ·
`mongodb-mcp-server` · `python` · `google-cloud-run`

## Try it out
- **Repo:** `https://github.com/sueun-dev/matchday`
- **Hosted:** `<HOSTED_URL>`
- **Video:** `<VIDEO_URL>`
- Local in 60s: `./run.sh` -> http://localhost:8042 (no keys needed)
