"""MatchDay command line.

    python3 -m matchday.cli demo            # full narrated scenario (great for the video)
    python3 -m matchday.cli plan            # plan only, show itinerary + reasoning + queries
    python3 -m matchday.cli plan --fan fan-amara
    python3 -m matchday.cli serve           # launch the web mission-control UI
    python3 -m matchday.cli seed-dump out/  # dump JSON collections for `mongoimport` (live)

Add --live to use the Gemini brain + MongoDB MCP server (needs the `live` extra + keys);
otherwise everything runs offline and deterministic.
"""
from __future__ import annotations

import json
import sys

from ._env import load_dotenv
from .agent import build_agent

C = {"b": "\033[1m", "d": "\033[2m", "g": "\033[32m", "c": "\033[36m",
     "y": "\033[33m", "r": "\033[31m", "x": "\033[0m"}


def _money(n):
    return f"${n:,}"


def _print_plan(plan, show_steps=True):
    f = plan["fan"]
    print(f"\n{C['c']}=== MatchDay plan for {f['name']} — follows {', '.join(f['follows'])} "
          f"(home {f['home_city']}, budget {_money(f['budget_usd'])}) ==={C['x']}")
    for s in plan["segments"]:
        if s["type"] == "match":
            star = f" {C['y']}<- {s['focus']}{C['x']}" if s.get("focus") else ""
            print(f"  {C['b']}MATCH{C['x']} {s['date']} {s['time']}{s['tz']}  "
                  f"{s['home']} v {s['away']}  @ {s['venue']}, {s['city']}  "
                  f"{C['d']}({_money(s['ticket_price'])}){C['x']}{star}")
        elif s["type"] == "travel":
            tag = " (return)" if s.get("return_home") else ""
            print(f"  {C['d']}travel{C['x']} {s['from']} -> {s['to']}  {s['mode']}  "
                  f"{C['d']}{s['duration_min']}min, {_money(s['price'])}{tag}{C['x']}")
        elif s["type"] == "stay":
            if s.get("home"):
                print(f"  {C['d']}stay   {s['city']}: home (no lodging){C['x']}")
            else:
                print(f"  {C['d']}stay   {s['city']}: {s['nights']}n {s['name']} "
                      f"({_money(s['price_per_night'])}/n) = {_money(s['total'])}{C['x']}")
    t = plan["totals"]
    verdict = (f"{C['g']}within budget{C['x']}" if t["within_budget"]
               else f"{C['r']}OVER budget{C['x']}")
    print(f"  {C['b']}TOTAL{C['x']} tickets {_money(t['tickets'])} + transit {_money(t['transit'])} "
          f"+ lodging {_money(t['lodging'])} = {C['b']}{_money(t['grand_total'])}{C['x']} "
          f"/ {_money(t['budget'])}  {verdict}")
    for w in plan.get("warnings", []):
        print(f"  {C['y']}! {w}{C['x']}")
    if plan.get("dropped"):
        for d in plan["dropped"]:
            print(f"  {C['d']}skipped {d['home']} v {d['away']} ({d['date']}): {d['reason']}{C['x']}")
    if show_steps:
        print(f"\n{C['d']}agent reasoning ({len(plan.get('steps', []))} steps, "
              f"{len(plan.get('tool_trace', []))} MongoDB MCP calls):{C['x']}")
        for st in plan.get("steps", []):
            ref = f" {C['d']}[mcp {','.join(map(str, st['tools']))}]{C['x']}" if st["tools"] else ""
            print(f"  {st['n']:>2}. {C['b']}{st['phase']}{C['x']}: {st['note']}{ref}")


def cmd_plan(args):
    fan = _opt(args, "--fan", "fan-sam")
    ag = build_agent(mode="live" if "--live" in args else "offline", profile_id=fan)
    _print_plan(ag.plan())
    return 0


def cmd_demo(args):
    mode = "live" if "--live" in args else "offline"
    from .store import Store
    store = Store()
    ag = build_agent(mode=mode, profile_id=_opt(args, "--fan", "fan-sam"), store=store)
    print(f"{C['b']}MatchDay — autonomous World Cup concierge (brain: {ag.brain.name}){C['x']}")

    print(f"\n{C['c']}STEP 1 — the agent plans the whole trip (read-only, nothing booked){C['x']}")
    plan = ag.plan()
    _print_plan(plan)

    print(f"\n{C['c']}STEP 2 — human reviews and approves (you stay in control){C['x']}")
    plan = ag.approve(plan)
    print(f"  {C['g']}approved -> booked {plan['confirmation']['reservations']} reservations, "
          f"{_money(plan['confirmation']['total_usd'])}{C['x']}")

    print(f"\n{C['c']}STEP 3 — the world changes; the agent re-plans{C['x']}")
    ag2 = build_agent(mode=mode, profile_id=ag.profile["_id"], store=store)
    p2 = ag2.plan()
    dis = ag2.inject_disruption("lodging_sold_out", p2)
    print(f"  {C['y']}disruption: {dis['detail']}{C['x']}")
    rp = ag2.replan(p2, dis)
    print(f"  {C['b']}decision{C['x']}: {rp['decision']['action']} — {rp['decision']['reason']}")
    for ch in rp["diff"]:
        if ch["type"] == "stay":
            print(f"  {C['g']}re-booked{C['x']} {ch['city']}: {ch['from']} -> {ch['to']} "
                  f"({'+' if ch['delta_usd'] >= 0 else ''}{_money(ch['delta_usd'])})")
        elif ch["type"] == "total":
            print(f"  new total {_money(ch['to'])} ({'+' if ch['delta_usd'] >= 0 else ''}{_money(ch['delta_usd'])})")
    print(f"\n{C['d']}Re-plan is proposed, not auto-booked — the human approves again.{C['x']}")
    return 0


def cmd_serve(args):
    import os
    from .web.server import serve
    serve(port=int(_opt(args, "--port", os.environ.get("PORT", "8042"))))
    return 0


def cmd_seed_dump(args):
    import os
    from . import seed
    out = args[0] if args and not args[0].startswith("-") else "seed_export"
    os.makedirs(out, exist_ok=True)
    data = seed.build()
    for name, docs in data.items():
        with open(os.path.join(out, f"{name}.json"), "w") as fh:
            for d in docs:
                fh.write(json.dumps(d) + "\n")
    print(f"wrote {len(data)} collections to {out}/ (import with: "
          f"mongoimport --db matchday --collection <name> --file <name>.json)")
    return 0


def _opt(args, flag, default=None):
    if flag in args:
        i = args.index(flag)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def main(argv=None):
    load_dotenv()  # pick up GOOGLE_API_KEY / MDB_MCP_CONNECTION_STRING from .env if present
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "demo"
    rest = argv[1:]
    table = {"plan": cmd_plan, "demo": cmd_demo, "serve": cmd_serve, "seed-dump": cmd_seed_dump}
    if cmd in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if cmd not in table:
        print(f"unknown command {cmd!r}\n{__doc__}")
        return 2
    return table[cmd](rest)


if __name__ == "__main__":
    raise SystemExit(main())
