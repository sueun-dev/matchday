"""The orchestrator - MatchDay's control plane.

It runs the multi-step mission: discover -> plan -> propose -> (human approves) -> book,
and re-plans when the world changes. It owns *authority*: it issues every MongoDB query
through the tool gateway, enforces feasibility and budget, and performs writes **only
after a human approves**. Judgment (which match, which flight, which hotel) is delegated
to the Brain. Every database call and every reasoning step is recorded, so the whole run
is auditable.
"""
from __future__ import annotations

import datetime as dt
from collections import defaultdict
from typing import Dict, List, Optional

from .brain import Brain, OfflineBrain
from ..mcp_tools import ToolGateway, make_gateway
from ..store import Store

STAGE_PRICE = {
    "group": 150, "round_of_32": 225, "round_of_16": 300,
    "quarter_final": 450, "semi_final": 700, "third_place": 400, "final": 1100,
}
TICKET_FALLBACK = 200


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


class Agent:
    def __init__(self, tools: ToolGateway, brain: Brain, profile: dict):
        self.tools = tools
        self.brain = brain
        self.profile = profile
        self.steps: List[dict] = []
        self.run_label = "plan"

    # ------------------------------------------------------------------ #
    # reasoning trace
    # ------------------------------------------------------------------ #
    def _new_run(self, label: str):
        self.run_label = label
        self.steps = []
        self.tools.reset_trace()

    def _step(self, phase: str, note: str, since: int):
        used = [t["seq"] for t in self.tools.trace[since:]]
        self.steps.append({"n": len(self.steps) + 1, "phase": phase,
                           "note": note, "tools": used})

    # ------------------------------------------------------------------ #
    # availability (reflects live store state, mutated by disruptions)
    # ------------------------------------------------------------------ #
    @staticmethod
    def _stay_dates(first: str, last: str) -> List[str]:
        d0, d1 = _date(first), _date(last)
        return [(d0 + dt.timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]

    def _lodging_options(self, city: str, dates: List[str]) -> List[dict]:
        opts = self.tools.find("lodging", {"city": city}, sort=[("price_per_night_usd", 1)])
        return [o for o in opts if not (set(o.get("sold_out_dates", [])) & set(dates))]

    def _transit_options(self, src: str, dst: str) -> List[dict]:
        opts = self.tools.find("transit", {"from": src, "to": dst}, sort=[("duration_min", 1)])
        return [o for o in opts if not o.get("canceled")]

    # ------------------------------------------------------------------ #
    # the planner
    # ------------------------------------------------------------------ #
    def _build_plan(self) -> dict:
        p = self.profile
        follows = p["follows"]

        # 1) discover: every match involving a followed team, inside the window
        flt = {"$and": [
            {"$or": [{"home": {"$in": follows}}, {"away": {"$in": follows}}]},
            {"date": {"$gte": p["window_start"], "$lte": p["window_end"]}},
        ]}
        since = len(self.tools.trace)
        candidates = self.tools.find("matches", flt, sort=[("date", 1), ("local_time", 1)])
        self._step("discover",
                   f"Searched matches for {follows} between {p['window_start']} and "
                   f"{p['window_end']}: {len(candidates)} candidate matches.", since)

        # 1b) context: where would this take me? (aggregation superpower)
        since = len(self.tools.trace)
        spread = self.tools.aggregate("matches", [
            {"$match": flt},
            {"$group": {"_id": "$city", "n": {"$sum": 1}, "dates": {"$addToSet": "$date"}}},
            {"$sort": {"n": -1}},
        ])
        self._step("analyze",
                   "Mapped the trip footprint: " +
                   ", ".join(f"{r['_id']} x{r['n']}" for r in spread) + ".", since)

        by_id = {m["_id"]: m for m in candidates}
        order = self.brain.rank_matches(candidates, p)
        rank = {mid: i for i, mid in enumerate(order)}

        # 2) schedule: <=1 match/day; on a clash keep the higher-ranked match
        dropped: List[dict] = []
        attended: List[dict] = []
        for d in sorted({m["date"] for m in candidates}):
            day = sorted([m for m in candidates if m["date"] == d], key=lambda m: rank[m["_id"]])
            attended.append(day[0])
            for m in day[1:]:
                dropped.append({"match": m, "reason":
                                f"same-day clash with {day[0]['home']} v {day[0]['away']} in {day[0]['city']}"})
        attended.sort(key=lambda m: (m["date"], m["local_time"]))
        if dropped:
            self._step("deconflict",
                       "Resolved " + str(len(dropped)) + " same-day clash(es): " +
                       "; ".join(f"skipped {d['match']['home']} v {d['match']['away']}" for d in dropped) + ".",
                       len(self.tools.trace))

        # 3) build chronological runs (consecutive matches in the same city)
        runs: List[dict] = []
        for m in attended:
            if runs and runs[-1]["city"] == m["city"]:
                runs[-1]["matches"].append(m)
            else:
                runs.append({"city": m["city"], "matches": [m]})

        # 3b) feasibility: drop a run we cannot reach (e.g. no transit left after a cancellation)
        feasible, cur = [], p["home_city"]
        for run in runs:
            if run["city"] != cur and not self._transit_options(cur, run["city"]):
                for m in run["matches"]:
                    dropped.append({"match": m, "reason": f"no transit available {cur} -> {run['city']}"})
                self._step("route", f"No feasible transit {cur} -> {run['city']}; "
                                    f"dropped {len(run['matches'])} match(es).", len(self.tools.trace))
                continue
            feasible.append(run)
            cur = run["city"]
        runs = feasible
        attended = [m for run in runs for m in run["matches"]]

        # 4) assemble segments: travel -> stay -> matches, per run; then return home
        segments: List[dict] = []
        warnings: List[str] = []
        tickets_total = transit_total = lodging_total = 0
        current = p["home_city"]
        ticket_sum = sum(STAGE_PRICE.get(m["stage"], TICKET_FALLBACK) for m in attended)

        for run in runs:
            city = run["city"]
            ms = run["matches"]
            first_d, last_d = ms[0]["date"], ms[-1]["date"]

            if city != current:
                since = len(self.tools.trace)
                opts = self._transit_options(current, city)
                tid = self.brain.choose_transit(opts, {"to_match": ms[0]["_id"]}, p)
                chosen = next((o for o in opts if o["_id"] == tid), opts[0])
                transit_total += chosen["price_usd"]
                segments.append({"type": "travel", "from": current, "to": city,
                                 "mode": chosen["mode"], "duration_min": chosen["duration_min"],
                                 "price": chosen["price_usd"], "co2_kg": chosen.get("co2_kg"),
                                 "transit_id": chosen["_id"], "date": first_d})
                self._step("route",
                           f"{current} -> {city}: chose {chosen['mode']} "
                           f"(${chosen['price_usd']}, {chosen['duration_min']} min) from "
                           f"{len(opts)} options.", since)

            # lodging (skip if it's home)
            nights_dates = self._stay_dates(first_d, last_d)
            nights = len(nights_dates)
            if city == p["home_city"]:
                segments.append({"type": "stay", "city": city, "home": True,
                                 "nights": nights, "price_per_night": 0, "total": 0,
                                 "name": "Home", "dates": nights_dates})
            else:
                since = len(self.tools.trace)
                opts = self._lodging_options(city, nights_dates)
                budget_left = p["budget_usd"] - ticket_sum - transit_total - lodging_total
                lid = self.brain.choose_lodging(opts, {"nights": nights, "budget_left": budget_left}, p)
                lodge = next((o for o in opts if o["_id"] == lid), opts[0] if opts else None)
                if lodge:
                    total = lodge["price_per_night_usd"] * nights
                    lodging_total += total
                    segments.append({"type": "stay", "city": city, "home": False,
                                     "nights": nights, "name": lodge["name"], "tier": lodge.get("tier"),
                                     "rating": lodge.get("rating"), "lodging_id": lodge["_id"],
                                     "price_per_night": lodge["price_per_night_usd"], "total": total,
                                     "dates": nights_dates})
                    self._step("lodging",
                               f"{city}: selected {nights} night(s) at {lodge['name']} "
                               f"(${lodge['price_per_night_usd']}/night) from {len(opts)} available.", since)
                else:
                    warnings.append(f"No available lodging in {city} for {nights_dates}.")

            for m in ms:
                price = STAGE_PRICE.get(m["stage"], TICKET_FALLBACK)
                tickets_total += price
                segments.append({"type": "match", "match_id": m["_id"], "city": city,
                                 "venue": m["venue"], "date": m["date"], "time": m["local_time"],
                                 "tz": m["tz"], "stage": m["stage"], "home": m["home"],
                                 "away": m["away"], "ticket_price": price,
                                 "focus": next((t for t in follows if t in (m["home"], m["away"])), None)})
            current = city

        # return home
        if runs and current != p["home_city"]:
            since = len(self.tools.trace)
            opts = self._transit_options(current, p["home_city"])
            tid = self.brain.choose_transit(opts, {"return_home": True}, p)
            chosen = next((o for o in opts if o["_id"] == tid), opts[0] if opts else None)
            if chosen:
                transit_total += chosen["price_usd"]
                segments.append({"type": "travel", "from": current, "to": p["home_city"],
                                 "mode": chosen["mode"], "duration_min": chosen["duration_min"],
                                 "price": chosen["price_usd"], "co2_kg": chosen.get("co2_kg"),
                                 "transit_id": chosen["_id"], "date": attended[-1]["date"], "return_home": True})
                self._step("route", f"Return {current} -> {p['home_city']}: {chosen['mode']} "
                                    f"(${chosen['price_usd']}).", since)

        grand = tickets_total + transit_total + lodging_total
        within = grand <= p["budget_usd"]
        if not within:
            over = grand - p["budget_usd"]
            warnings.append(f"Plan is ${over:,} over budget. Consider dropping the "
                            f"lowest-priority match or a cheaper stay (you stay in control).")

        totals = {"tickets": tickets_total, "transit": transit_total, "lodging": lodging_total,
                  "grand_total": grand, "budget": p["budget_usd"], "within_budget": within,
                  "headroom": p["budget_usd"] - grand}

        plan = {
            "fan": {"id": p["_id"], "name": p["name"], "follows": follows,
                    "home_city": p["home_city"], "budget_usd": p["budget_usd"]},
            "segments": segments, "totals": totals, "warnings": warnings,
            "dropped": [{"home": d["match"]["home"], "away": d["match"]["away"],
                         "city": d["match"]["city"], "date": d["match"]["date"],
                         "reason": d["reason"]} for d in dropped],
            "status": "proposed", "run": self.run_label,
        }
        plan["rationale"] = self.brain.summarize(plan, p)
        self._step("propose", plan["rationale"], len(self.tools.trace))
        return plan

    # ------------------------------------------------------------------ #
    # public API
    # ------------------------------------------------------------------ #
    def plan(self) -> dict:
        self._new_run("plan")
        plan = self._build_plan()
        plan["steps"] = list(self.steps)
        plan["tool_trace"] = list(self.tools.trace)
        return plan

    def approve(self, plan: dict) -> dict:
        """The ONLY write path. Nothing is booked until this is called."""
        if plan.get("status") not in ("proposed", "revised"):
            raise ValueError(f"cannot approve a plan in status {plan.get('status')!r}")
        since = len(self.tools.trace)
        reservations = []
        for s in plan["segments"]:
            if s["type"] == "match":
                reservations.append({"_id": f"res-tkt-{s['match_id']}", "fan_id": plan["fan"]["id"],
                                     "type": "match_ticket", "ref": s["match_id"],
                                     "detail": f"{s['home']} v {s['away']} @ {s['venue']}",
                                     "date": s["date"], "price_usd": s["ticket_price"], "status": "booked"})
            elif s["type"] == "travel":
                reservations.append({"_id": f"res-trv-{s['transit_id']}-{s['date']}", "fan_id": plan["fan"]["id"],
                                     "type": "transit", "ref": s["transit_id"],
                                     "detail": f"{s['from']} -> {s['to']} ({s['mode']})",
                                     "date": s["date"], "price_usd": s["price"], "status": "booked"})
            elif s["type"] == "stay" and not s.get("home"):
                reservations.append({"_id": f"res-ldg-{s['lodging_id']}", "fan_id": plan["fan"]["id"],
                                     "type": "lodging", "ref": s["lodging_id"],
                                     "detail": f"{s['nights']}n @ {s['name']}",
                                     "date": s["dates"][0], "price_usd": s["total"], "status": "booked"})
        res = self.tools.insert_many("reservations", reservations)
        plan["status"] = "booked"
        plan["confirmation"] = {"reservations": res.get("inserted_count", 0),
                                "total_usd": plan["totals"]["grand_total"]}
        plan.setdefault("steps", []).append(
            {"n": len(plan.get("steps", [])) + 1, "phase": "book",
             "note": f"Approved by human. Booked {res.get('inserted_count', 0)} reservations "
                     f"(${plan['totals']['grand_total']:,}).",
             "tools": [t["seq"] for t in self.tools.trace[since:]]})
        return plan

    # ------------------------------------------------------------------ #
    # disruptions + re-planning
    # ------------------------------------------------------------------ #
    def inject_disruption(self, kind: str, plan: dict) -> dict:
        """Mutate the world the way reality does, mid-trip."""
        if kind == "lodging_sold_out":
            stay = next((s for s in plan["segments"] if s["type"] == "stay" and not s.get("home")), None)
            if not stay:
                return {"kind": kind, "applied": False, "detail": "no lodging to disrupt"}
            self.tools.update_many("lodging", {"_id": stay["lodging_id"]},
                                   {"$push": {"sold_out_dates": stay["dates"][0]}})
            for dte in stay["dates"][1:]:
                self.tools.update_many("lodging", {"_id": stay["lodging_id"]},
                                       {"$push": {"sold_out_dates": dte}})
            return {"kind": kind, "applied": True,
                    "detail": f"{stay['name']} just sold out for {stay['dates'][0]}..{stay['dates'][-1]}.",
                    "target": stay["lodging_id"]}
        if kind == "transit_cancelled":
            legs = [s for s in plan["segments"] if s["type"] == "travel"]
            leg = next((s for s in legs
                        if len(self._transit_options(s["from"], s["to"])) > 1), legs[0] if legs else None)
            if not leg:
                return {"kind": kind, "applied": False, "detail": "no travel leg to disrupt"}
            self.tools.update_many("transit", {"_id": leg["transit_id"]}, {"$set": {"canceled": True}})
            return {"kind": kind, "applied": True,
                    "detail": f"{leg['mode']} {leg['from']} -> {leg['to']} was cancelled.",
                    "target": leg["transit_id"]}
        if kind == "match_time_change":
            mseg = next((s for s in plan["segments"] if s["type"] == "match"), None)
            if not mseg:
                return {"kind": kind, "applied": False, "detail": "no match to disrupt"}
            self.tools.update_many("matches", {"_id": mseg["match_id"]},
                                   {"$set": {"local_time": "12:00"}})
            return {"kind": kind, "applied": True,
                    "detail": f"{mseg['home']} v {mseg['away']} kickoff moved to 12:00.",
                    "target": mseg["match_id"]}
        return {"kind": kind, "applied": False, "detail": "unknown disruption"}

    def replan(self, prev_plan: dict, disruption: dict) -> dict:
        self._new_run("replan")
        decision = self.brain.resolve_disruption(disruption, {}, self.profile)
        self._step("disruption",
                   f"Detected disruption ({disruption.get('kind')}): {disruption.get('detail')} "
                   f"-> {decision.get('action')}: {decision.get('reason')}", len(self.tools.trace))
        plan = self._build_plan()
        plan["steps"] = list(self.steps)
        plan["tool_trace"] = list(self.tools.trace)
        plan["status"] = "revised"
        plan["disruption"] = disruption
        plan["decision"] = decision
        plan["diff"] = _diff_plans(prev_plan, plan)
        return plan


def _diff_plans(a: dict, b: dict) -> List[dict]:
    """Human-readable changes between two plans (for the re-plan view)."""
    def key(seg):
        if seg["type"] == "stay":
            return ("stay", seg["city"])
        if seg["type"] == "travel":
            return ("travel", seg["from"], seg["to"])
        if seg["type"] == "match":
            return ("match", seg["match_id"])
        return (seg["type"],)

    am = {key(s): s for s in a["segments"]}
    bm = {key(s): s for s in b["segments"]}
    changes = []
    for k, s in bm.items():
        if k[0] == "stay" and not s.get("home"):
            old = am.get(k)
            if old and old.get("name") != s.get("name"):
                changes.append({"type": "stay", "city": s["city"],
                                "from": old.get("name"), "to": s.get("name"),
                                "delta_usd": s["total"] - old.get("total", 0)})
        if k[0] == "travel":
            old = am.get(k)
            if old and (old.get("mode") != s.get("mode") or old.get("transit_id") != s.get("transit_id")):
                changes.append({"type": "travel", "leg": f"{s['from']} -> {s['to']}",
                                "from": old.get("mode"), "to": s.get("mode"),
                                "delta_usd": s["price"] - old.get("price", 0)})
    if a["totals"]["grand_total"] != b["totals"]["grand_total"]:
        changes.append({"type": "total", "from": a["totals"]["grand_total"],
                        "to": b["totals"]["grand_total"],
                        "delta_usd": b["totals"]["grand_total"] - a["totals"]["grand_total"]})
    return changes


# ---------------------------------------------------------------------------
def build_agent(mode: str = "offline", profile_id: str = "fan-sam",
                store: Optional[Store] = None, brain: Optional[Brain] = None,
                connection_string: Optional[str] = None) -> Agent:
    store = store or Store()
    tools = make_gateway(mode, store=store, connection_string=connection_string)
    if brain is None:
        if mode == "live":
            from .live_brain import GeminiBrain  # lazy: needs the `live` extra
            brain = GeminiBrain(fallback=OfflineBrain())
        else:
            brain = OfflineBrain()
    profile = tools.find("fans", {"_id": profile_id})
    if not profile:
        raise ValueError(f"no fan profile {profile_id!r}")
    return Agent(tools, brain, profile[0])
