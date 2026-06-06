# Submission - Google Cloud Rapid Agent Hackathon

- **Project:** MatchDay - autonomous, human-in-the-loop concierge for the 2026 World Cup
- **Partner track:** **MongoDB** (integrates the MongoDB MCP server)
- **Stack:** Gemini · Agent Development Kit (Agent Builder) · MongoDB MCP server · Cloud Run
- **Deadline:** 2026-06-11, 2:00 PM PT · **Newly created** for this contest
- **Eligibility:** entrant is a US-based (UMD) student - not in any excluded region

## Required deliverables (4)

| # | Requirement | Status |
|---|---|---|
| 1 | **Hosted project URL** | Deploy via [`Dockerfile`](Dockerfile) to Cloud Run (demo mode works keyless). -> fill `<HOSTED_URL>` |
| 2 | **Text description** (features, tech, data sources, learnings) | Ready: [docs/DEVPOST.md](docs/DEVPOST.md) - paste into the Devpost story |
| 3 | **Public repo + open-source license** | This repo + [LICENSE](LICENSE) (MIT). -> push, fill `https://github.com/sueun-dev/matchday` |
| 4 | **Demo video ≤ 3 min** (public, English/subtitled) | Script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). -> record, fill `<VIDEO_URL>` |

## How it maps to judging (equal weight)

- **Technological Implementation** - Gemini brain via ADK + MongoDB MCP server; a real
  query/aggregation engine; 67-check QA gate; offline/live parity.
- **Design** - a polished mission-control UI: itinerary timeline, live reasoning + MCP-call
  panels, budget gauge, re-plan diff; responsive.
- **Potential Impact** - the 2026 World Cup draws millions of traveling fans across 16 cities;
  MatchDay turns an overwhelming logistics problem into an approved plan.
- **Quality of the Idea** - an agent that *acts* (plans, books, re-plans) under human control,
  not a chatbot; timely and on-theme (the hackathon's first example challenge).

## What's done vs. what's left for you

**Done (in this repo):** full agent + orchestrator, MongoDB query/aggregation engine, MongoDB
MCP gateway (offline stub + live wiring), ADK `root_agent`, deterministic 2026 dataset,
dependency-free web UI, 67-check QA gate (all green), Dockerfile, and all written deliverables.

**Your steps (need your accounts):**
1. `git push` to a public GitHub repo -> set `https://github.com/sueun-dev/matchday`.
2. `gcloud run deploy matchday --source . --allow-unauthenticated` -> set `<HOSTED_URL>`
   (demo mode; for live Gemini+Atlas see [docs/DEPLOY.md](docs/DEPLOY.md)).
3. Record the ≤3-min video ([docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)) -> set `<VIDEO_URL>`.
4. (Optional, by **June 4**) apply for the **$100 Google Cloud credits** via the Devpost form.
5. Submit on Devpost; paste [docs/DEVPOST.md](docs/DEVPOST.md) as the description; add screenshots
   from the running UI; confirm the project appears under *My hackathon projects*.

## Verify before submitting

```bash
python3 qa.py                      # 67 passed, 0 failed
python3 -m matchday.cli demo       # full narrated scenario
./run.sh                           # the UI judges will see
```
