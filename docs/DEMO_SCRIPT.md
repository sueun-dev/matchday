# Demo video script - MatchDay (≤ 3:00)

Hackathon requires a **≤ 3-minute** video (YouTube/Vimeo, public, English or subtitled). Show
the live product; let the agent's transparency do the talking. Record at 1340×940 so the
two-column UI fits.

Run first: `./run.sh` (offline mode is perfect for recording - deterministic and keyless).

---

### 0:00-0:20 - Hook
> "The 2026 World Cup is 48 teams across 16 cities in three countries. If you follow two
> teams, that's six matches, six cities, seventeen days - flights, hotels, kickoffs that
> overlap. **MatchDay** is an agent that plans the whole thing, and keeps you in control."

Show the landing screen: the fan (Sam, follows Mexico + Argentina, $5,000 budget). Point to
the **OFFLINE DEMO** badge and the **104 matches · 16 cities** chip.

### 0:20-1:05 - It plans (move beyond chat + the MongoDB superpower)
Click **Plan my World Cup**. As the itinerary fills in:
> "It didn't answer a question - it ran a mission. Watch the right side."

Point at **Agent reasoning** (discover -> analyze -> route -> lodging) and **MongoDB MCP calls**.
> "Every step is grounded in MongoDB through the MongoDB MCP server - it `find`s the matches
> for my teams, `aggregate`s the trip footprint, prices the flights and hotels. Six matches,
> six cities, **$3,947 of my $5,000 budget**, and the opener is Mexico at the Azteca."

### 1:05-1:35 - You stay in control
> "Notice it hasn't booked anything. Planning is read-only."

Click **Approve & book**.
> "*Now* it writes the reservations - and only now. Approval is the only thing that commits."

(The confirmation appears: booked N reservations.)

### 1:35-2:30 - It re-plans when the world changes (the agentic payoff)
Click **Inject disruption -> Hotel sells out**.
> "Reality hits - my Mexico City hotel just sold out."

Click **Re-plan**. Point to the amber diff banner + the highlighted segment.
> "The agent detects it, re-queries MongoDB, and re-plans - same trip, a new hotel, and it
> shows me exactly what changed and the new total. It does **not** auto-book the change. It
> proposes, and I approve again. The human is always in the loop."

(Optional: also show **Flight cancelled** -> it swaps the flight for a train.)

### 2:30-3:00 - The stack + close
> "Under the hood: the judgment is **Gemini**, via the **Agent Development Kit**. The data
> superpower is the **MongoDB MCP server** over Atlas. And the orchestrator guarantees the
> human stays in control - nothing is booked until you say so. That's MatchDay."

Show `python3 qa.py` -> **67 passed, 0 failed**, then the architecture diagram for the last beat.

---

**Checklist:** public video ≤ 3:00 · shows a working hosted/local app · demonstrates the
multi-step plan, the MCP calls, the approval gate, and a re-plan · names Gemini + ADK +
MongoDB MCP.
