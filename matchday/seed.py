"""Deterministic seed for the MatchDay dataset (2026 FIFA World Cup).

Everything here is generated from a fixed seed so the demo, the QA gate, and a live
Atlas import all see byte-identical data. The shapes mirror what you would actually
store in MongoDB; `store.py` serves them offline and the live MongoDB MCP server
serves the same documents from Atlas.

The tournament is the real thing: 48 teams, 12 groups, 16 host cities across the
USA, Canada and Mexico, June 11 - July 19, 2026. Group-stage pairings are concrete;
knockout slots are real dates/venues with to-be-determined participants (exactly the
planning problem a fan faces today).
"""
from __future__ import annotations

import datetime as dt
import math
import random
from typing import Dict, List

SEED = 2026

# ---------------------------------------------------------------------------
# Host cities (June-2026 UTC offsets; Mexican cities do not observe DST).
# ---------------------------------------------------------------------------
CITIES = [
    # name, country, tz_abbr, utc_offset, lat, lon, airport
    ("Los Angeles", "USA", "PT", -7, 33.9534, -118.3387, "LAX"),
    ("San Francisco Bay Area", "USA", "PT", -7, 37.4030, -121.9700, "SFO"),
    ("Seattle", "USA", "PT", -7, 47.5952, -122.3316, "SEA"),
    ("Dallas", "USA", "CT", -5, 32.7473, -97.0945, "DFW"),
    ("Houston", "USA", "CT", -5, 29.6847, -95.4107, "IAH"),
    ("Kansas City", "USA", "CT", -5, 39.0490, -94.4839, "MCI"),
    ("Atlanta", "USA", "ET", -4, 33.7554, -84.4008, "ATL"),
    ("Miami", "USA", "ET", -4, 25.9580, -80.2389, "MIA"),
    ("New York New Jersey", "USA", "ET", -4, 40.8135, -74.0745, "EWR"),
    ("Philadelphia", "USA", "ET", -4, 39.9008, -75.1675, "PHL"),
    ("Boston", "USA", "ET", -4, 42.0909, -71.2643, "BOS"),
    ("Toronto", "Canada", "ET", -4, 43.6332, -79.4185, "YYZ"),
    ("Vancouver", "Canada", "PT", -7, 49.2768, -123.1120, "YVR"),
    ("Mexico City", "Mexico", "CT", -6, 19.3029, -99.1505, "MEX"),
    ("Guadalajara", "Mexico", "CT", -6, 20.6815, -103.4625, "GDL"),
    ("Monterrey", "Mexico", "CT", -6, 25.6694, -100.2447, "MTY"),
]

VENUES = {
    "Los Angeles": ("SoFi Stadium", 70240),
    "San Francisco Bay Area": ("Levi's Stadium", 68500),
    "Seattle": ("Lumen Field", 69000),
    "Dallas": ("AT&T Stadium", 80000),
    "Houston": ("NRG Stadium", 72220),
    "Kansas City": ("Arrowhead Stadium", 76416),
    "Atlanta": ("Mercedes-Benz Stadium", 71000),
    "Miami": ("Hard Rock Stadium", 65326),
    "New York New Jersey": ("MetLife Stadium", 82500),
    "Philadelphia": ("Lincoln Financial Field", 69596),
    "Boston": ("Gillette Stadium", 65878),
    "Toronto": ("BMO Field", 45000),
    "Vancouver": ("BC Place", 54500),
    "Mexico City": ("Estadio Azteca", 87000),
    "Guadalajara": ("Estadio Akron", 49850),
    "Monterrey": ("Estadio BBVA", 53500),
}

# 48 teams in 12 groups (hosts seeded to their real groups: MEX=A, CAN=B, USA=D).
GROUPS = {
    "A": ["Mexico", "Croatia", "Ecuador", "Norway"],
    "B": ["Canada", "Belgium", "Morocco", "Saudi Arabia"],
    "C": ["Argentina", "Poland", "Egypt", "Australia"],
    "D": ["USA", "Switzerland", "Senegal", "Panama"],
    "E": ["France", "Denmark", "Japan", "Paraguay"],
    "F": ["Brazil", "Serbia", "Nigeria", "New Zealand"],
    "G": ["England", "Sweden", "Ivory Coast", "Costa Rica"],
    "H": ["Spain", "Ukraine", "South Korea", "Qatar"],
    "I": ["Portugal", "Austria", "Ghana", "Peru"],
    "J": ["Netherlands", "Turkey", "Cameroon", "Jamaica"],
    "K": ["Germany", "Colombia", "Tunisia", "Scotland"],
    "L": ["Uruguay", "Greece", "Algeria", "Wales"],
}

# Round-robin order for a group of 4 across three matchdays.
RR = [(0, 1), (2, 3), (0, 2), (3, 1), (3, 0), (1, 2)]
KICKOFFS_LOCAL = ["12:00", "15:00", "18:00", "21:00"]


def _haversine_km(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    r = 6371.0
    p1, p2 = math.radians(la1), math.radians(la2)
    dp = math.radians(la2 - la1)
    dl = math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _utc(date: dt.date, hhmm: str, offset_hours: int) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    local = dt.datetime(date.year, date.month, date.day, h, m)
    return (local - dt.timedelta(hours=offset_hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def build() -> Dict[str, List[dict]]:
    rng = random.Random(SEED)

    cities = []
    coord = {}
    offset = {}
    for i, (name, country, tz, off, lat, lon, air) in enumerate(CITIES, 1):
        cities.append({
            "_id": f"city-{i:02d}", "name": name, "country": country,
            "tz": tz, "utc_offset": off, "lat": lat, "lon": lon, "airport": air,
        })
        coord[name] = (lat, lon)
        offset[name] = off
    city_id = {c["name"]: c["_id"] for c in cities}

    venues = []
    for i, (cname, (vname, cap)) in enumerate(VENUES.items(), 1):
        venues.append({"_id": f"venue-{i:02d}", "name": vname,
                       "city": cname, "city_id": city_id[cname], "capacity": cap})
    venue_by_city = {v["city"]: v for v in venues}

    # ---- matches -------------------------------------------------------
    matches = []
    match_no = 0
    city_cycle = list(VENUES.keys())
    md_windows = [  # (matchday -> list of candidate dates)
        [dt.date(2026, 6, d) for d in range(11, 18)],
        [dt.date(2026, 6, d) for d in range(18, 24)],
        [dt.date(2026, 6, d) for d in range(24, 28)],
    ]
    ci = 0
    for gi, (g, teams) in enumerate(GROUPS.items()):
        for md in range(3):
            for (a, b) in RR[md * 2:md * 2 + 2]:
                match_no += 1
                cname = city_cycle[ci % len(city_cycle)]
                ci += 1
                date = md_windows[md][(gi + a + b) % len(md_windows[md])]
                hhmm = KICKOFFS_LOCAL[(match_no + gi) % len(KICKOFFS_LOCAL)]
                matches.append({
                    "_id": f"match-{match_no:03d}", "match_no": match_no,
                    "stage": "group", "group": g,
                    "home": teams[a], "away": teams[b],
                    "city": cname, "city_id": city_id[cname],
                    "venue": venue_by_city[cname]["name"],
                    "venue_id": venue_by_city[cname]["_id"],
                    "kickoff_utc": _utc(date, hhmm, offset[cname]),
                    "date": date.isoformat(), "local_time": hhmm,
                    "tz": next(c['tz'] for c in cities if c['name'] == cname),
                    "status": "scheduled",
                })

    # Pin the traditional host opener: Mexico at Estadio Azteca on opening day.
    for m in matches:
        if m["stage"] == "group" and m["home"] == "Mexico":
            m.update(city="Mexico City", city_id=city_id["Mexico City"],
                     venue=venue_by_city["Mexico City"]["name"],
                     venue_id=venue_by_city["Mexico City"]["_id"],
                     date="2026-06-11", local_time="18:00", tz="CT",
                     kickoff_utc=_utc(dt.date(2026, 6, 11), "18:00", offset["Mexico City"]))
            break

    # ---- knockout slots: real dates/venues, TBD participants ----------
    ko_plan = [
        ("round_of_32", 16, [dt.date(2026, 6, d) for d in range(28, 31)] + [dt.date(2026, 7, d) for d in range(1, 4)]),
        ("round_of_16", 8, [dt.date(2026, 7, d) for d in range(4, 8)]),
        ("quarter_final", 4, [dt.date(2026, 7, d) for d in (9, 10, 11)]),
        ("semi_final", 2, [dt.date(2026, 7, 14), dt.date(2026, 7, 15)]),
        ("third_place", 1, [dt.date(2026, 7, 18)]),
        ("final", 1, [dt.date(2026, 7, 19)]),
    ]
    final_cities = ["New York New Jersey", "Dallas", "Atlanta", "Miami",
                    "Los Angeles", "Kansas City", "Mexico City", "Seattle"]
    for stage, n, dates in ko_plan:
        for k in range(n):
            match_no += 1
            if stage == "final":
                cname = "New York New Jersey"  # 2026 final venue: MetLife
            elif stage == "third_place":
                cname = "Miami"
            else:
                cname = final_cities[(match_no + k) % len(final_cities)]
            date = dates[k % len(dates)]
            hhmm = KICKOFFS_LOCAL[(k + 1) % len(KICKOFFS_LOCAL)]
            matches.append({
                "_id": f"match-{match_no:03d}", "match_no": match_no,
                "stage": stage, "group": None,
                "home": f"TBD ({stage} #{k + 1})", "away": "TBD",
                "city": cname, "city_id": city_id[cname],
                "venue": venue_by_city[cname]["name"], "venue_id": venue_by_city[cname]["_id"],
                "kickoff_utc": _utc(date, hhmm, offset[cname]),
                "date": date.isoformat(), "local_time": hhmm,
                "tz": next(c['tz'] for c in cities if c['name'] == cname),
                "status": "scheduled",
            })

    # ---- intercity transit (one route doc per ordered pair + mode) ----
    transit = []
    tid = 0
    names = list(VENUES.keys())
    for src in names:
        for dst in names:
            if src == dst:
                continue
            dkm = _haversine_km(coord[src], coord[dst])
            # flight: always available
            tid += 1
            fdur = int(70 + dkm / 13.0)
            transit.append({
                "_id": f"transit-{tid:04d}", "from": src, "to": dst, "mode": "flight",
                "distance_km": round(dkm, 1), "duration_min": fdur,
                "price_usd": int(70 + dkm * 0.11),
                "daily_departures": ["06:30", "09:15", "12:40", "16:05", "19:30"],
                "co2_kg": round(dkm * 0.18, 1),
            })
            # train for medium distances (NE corridor & nearby)
            if dkm < 600:
                tid += 1
                transit.append({
                    "_id": f"transit-{tid:04d}", "from": src, "to": dst, "mode": "train",
                    "distance_km": round(dkm, 1), "duration_min": int(90 + dkm / 1.6),
                    "price_usd": int(35 + dkm * 0.07),
                    "daily_departures": ["07:00", "11:00", "15:00", "18:30"],
                    "co2_kg": round(dkm * 0.04, 1),
                })
            # drive for short distances
            if dkm < 350:
                tid += 1
                transit.append({
                    "_id": f"transit-{tid:04d}", "from": src, "to": dst, "mode": "drive",
                    "distance_km": round(dkm, 1), "duration_min": int(40 + dkm / 0.95),
                    "price_usd": int(25 + dkm * 0.18),
                    "daily_departures": ["any"],
                    "co2_kg": round(dkm * 0.21, 1),
                })

    # ---- lodging (4 tiers per city) -----------------------------------
    lodging = []
    lid = 0
    tiers = [("Hostel", 1, 65), ("Inn", 3, 130), ("Hotel", 4, 240), ("Suite", 5, 470)]
    for cname in VENUES.keys():
        # deterministic per-city cost factor (builtin hash() is salted per process)
        base = 1.0 + (sum(ord(ch) for ch in cname) % 35) / 100.0
        for label, rating, price in tiers:
            lid += 1
            lodging.append({
                "_id": f"lodging-{lid:03d}", "city": cname, "city_id": city_id[cname],
                "name": f"{cname} {label}", "tier": label.lower(),
                "rating": rating,
                "price_per_night_usd": int(price * base),
                "walk_min_to_venue": rng.choice([8, 12, 18, 25, 35]),
                "sold_out_dates": [],
            })

    # ---- fan profiles --------------------------------------------------
    fans = [
        {
            "_id": "fan-sam", "name": "Sam Rivera",
            "follows": ["Mexico", "Argentina"],
            "home_city": "Los Angeles",
            "budget_usd": 5000,
            "window_start": "2026-06-11", "window_end": "2026-06-28",
            "max_intercity_per_day": 1,
            "lodging_pref": "any", "prefer_low_co2": False,
        },
        {
            "_id": "fan-amara", "name": "Amara Okafor",
            "follows": ["Nigeria", "Brazil", "England"],
            "home_city": "New York New Jersey",
            "budget_usd": 7500,
            "window_start": "2026-06-12", "window_end": "2026-07-01",
            "max_intercity_per_day": 1,
            "lodging_pref": "hotel", "prefer_low_co2": True,
        },
        {
            # Superfan chasing four giants -> forces same-day clashes the agent must
            # deconflict (keep the higher-ranked match, surface what it skipped).
            "_id": "fan-leo", "name": "Leo Fontaine",
            "follows": ["Mexico", "Argentina", "Brazil", "England"],
            "home_city": "Los Angeles",
            "budget_usd": 9000,
            "window_start": "2026-06-11", "window_end": "2026-06-28",
            "max_intercity_per_day": 1,
            "lodging_pref": "any", "prefer_low_co2": False,
        },
        {
            # Wants five teams on a tight budget -> the plan runs over, so the agent
            # flags it and tells you to drop a match or downgrade a stay. You stay in control.
            "_id": "fan-priya", "name": "Priya Nair",
            "follows": ["Brazil", "Argentina", "Mexico", "USA", "England"],
            "home_city": "Miami",
            "budget_usd": 6000,
            "window_start": "2026-06-11", "window_end": "2026-06-28",
            "max_intercity_per_day": 1,
            "lodging_pref": "any", "prefer_low_co2": False,
        },
    ]

    return {
        "cities": cities, "venues": venues, "matches": matches,
        "transit": transit, "lodging": lodging, "fans": fans,
        "reservations": [],  # written by the agent after approval
    }


if __name__ == "__main__":  # quick sanity dump
    data = build()
    for k, v in data.items():
        print(f"{k:14} {len(v)} docs")
