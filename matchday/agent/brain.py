"""The Brain: where the judgment calls live.

The orchestrator (``agent/core.py``) does the deterministic work - it runs the MongoDB
queries, enforces feasibility, computes costs, and performs writes *only after* the human
approves. The Brain is narrower: given a set of options the orchestrator has already
proven feasible, it makes the *choices* a smart concierge would make.

  * ``OfflineBrain`` - deterministic heuristics. No API key; powers the demo + QA.
  * ``GeminiBrain``  - the same interface, decided by Gemini via the Agent Development
                       Kit (see ``live_brain.py``). Falls back to OfflineBrain on error.

Keeping intelligence (ranking/choosing) separate from authority (querying/booking) is
what lets the whole loop stay auditable and keeps the human in control.
"""
from __future__ import annotations

from typing import Dict, List, Optional


class Brain:
    name = "base"

    def rank_matches(self, candidates: List[dict], profile: dict) -> List[str]:
        """Return match ids in priority order (most important first)."""
        raise NotImplementedError

    def choose_transit(self, options: List[dict], ctx: dict, profile: dict) -> Optional[str]:
        raise NotImplementedError

    def choose_lodging(self, options: List[dict], ctx: dict, profile: dict) -> Optional[str]:
        raise NotImplementedError

    def resolve_disruption(self, disruption: dict, ctx: dict, profile: dict) -> dict:
        raise NotImplementedError

    def summarize(self, plan: dict, profile: dict) -> str:
        raise NotImplementedError


class OfflineBrain(Brain):
    """Deterministic policy - explainable, reproducible, no network."""

    name = "offline-policy"

    def rank_matches(self, candidates: List[dict], profile: dict) -> List[str]:
        follows = profile.get("follows", [])

        def team_rank(m):
            teams = [m.get("home"), m.get("away")]
            ranks = [follows.index(t) for t in teams if t in follows]
            return min(ranks) if ranks else len(follows)

        ordered = sorted(candidates, key=lambda m: (team_rank(m), m["date"], m["local_time"]))
        return [m["_id"] for m in ordered]

    def choose_transit(self, options: List[dict], ctx: dict, profile: dict) -> Optional[str]:
        if not options:
            return None
        low_co2 = profile.get("prefer_low_co2", False)

        def score(t):
            base = t["price_usd"] + t["duration_min"] * 1.5
            if low_co2:
                base += t.get("co2_kg", 0) * 3.0
            return base

        return min(options, key=score)["_id"]

    def choose_lodging(self, options: List[dict], ctx: dict, profile: dict) -> Optional[str]:
        if not options:
            return None
        nights = max(1, ctx.get("nights", 1))
        budget_left = ctx.get("budget_left")
        pref = profile.get("lodging_pref", "any")

        affordable = options
        if budget_left is not None:
            affordable = [o for o in options
                          if o["price_per_night_usd"] * nights <= budget_left] or options

        if pref and pref != "any":
            pick = [o for o in affordable if o.get("tier") == pref]
            if pick:
                return max(pick, key=lambda o: o["rating"])["_id"]
        # otherwise best value: highest rating per dollar
        return max(affordable, key=lambda o: o["rating"] / max(1, o["price_per_night_usd"]))["_id"]

    def resolve_disruption(self, disruption: dict, ctx: dict, profile: dict) -> dict:
        kind = disruption.get("kind")
        if kind == "lodging_sold_out":
            return {"action": "rebook_lodging", "reason": "previously chosen stay is sold out; pick the next best available"}
        if kind == "match_time_change":
            return {"action": "reschedule_day", "reason": "kickoff moved; re-check travel feasibility around the new time"}
        if kind == "transit_cancelled":
            return {"action": "rebook_transit", "reason": "leg cancelled; choose the next feasible departure/mode"}
        return {"action": "replan", "reason": "world changed; recompute the itinerary"}

    def summarize(self, plan: dict, profile: dict) -> str:
        t = plan["totals"]
        n_matches = sum(1 for s in plan["segments"] if s["type"] == "match")
        cities = []
        for s in plan["segments"]:
            if s["type"] == "match" and s["city"] not in cities:
                cities.append(s["city"])
        teams = ", ".join(profile.get("follows", []))
        verdict = "within your budget" if t["within_budget"] else "OVER budget - see warnings"
        return (f"Plan covers {n_matches} matches following {teams} across "
                f"{len(cities)} cities ({' -> '.join(cities)}). Estimated "
                f"${t['grand_total']:,} of a ${t['budget']:,} budget - {verdict}.")
