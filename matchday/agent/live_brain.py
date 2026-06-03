"""GeminiBrain — the live brain, powered by Gemini.

Implements the same ``Brain`` interface as ``OfflineBrain``, but the judgment calls are
made by Gemini (via the unified ``google-genai`` SDK — the same model the Agent
Development Kit orchestrates; see ``adk_agent.py`` for the deployable Agent Builder form).

Design choices that matter for a hackathon judge:
  * **Structured output.** Every decision is requested as strict JSON, so the model's
    choice is parsed, not free-text — the orchestrator stays in control.
  * **Graceful fallback.** Any error (no key, quota, malformed output) falls back to the
    deterministic OfflineBrain, so the product degrades instead of breaking.
  * **Bounded authority.** The model only ever *chooses among options the orchestrator
    already proved feasible*; it never invents a flight or books anything itself.

Requires the ``live`` extra: ``pip install 'matchday[live]'`` and a ``GOOGLE_API_KEY``.
"""
from __future__ import annotations

import json
import os
from typing import List, Optional

from .brain import Brain, OfflineBrain

DEFAULT_MODEL = os.environ.get("MATCHDAY_MODEL", "gemini-2.5-flash")


class GeminiBrain(Brain):
    name = "gemini"

    def __init__(self, model: str = DEFAULT_MODEL, fallback: Optional[Brain] = None,
                 api_key: Optional[str] = None):
        self.model = model
        self.fallback = fallback or OfflineBrain()
        self._client = None
        self._api_key = api_key or os.environ.get("GOOGLE_API_KEY")

    # -- low-level: ask Gemini for a JSON decision ----------------------- #
    def _client_or_none(self):
        if self._client is not None:
            return self._client
        try:
            from google import genai  # provided by the `live` extra
            self._client = genai.Client(api_key=self._api_key) if self._api_key else genai.Client()
            return self._client
        except Exception:
            return None

    def _decide(self, system: str, payload: dict) -> Optional[dict]:
        client = self._client_or_none()
        if client is None:
            return None
        try:
            from google.genai import types
            resp = client.models.generate_content(
                model=self.model,
                contents=[system, json.dumps(payload, default=str)],
                config=types.GenerateContentConfig(
                    temperature=0,
                    response_mime_type="application/json",
                    system_instruction=(
                        "You are MatchDay's planning brain for the 2026 World Cup. "
                        "Choose only from the provided options. Reply with strict JSON only."),
                ),
            )
            return json.loads(resp.text)
        except Exception:
            return None

    # -- Brain interface ------------------------------------------------- #
    def rank_matches(self, candidates: List[dict], profile: dict) -> List[str]:
        slim = [{"id": m["_id"], "home": m["home"], "away": m["away"],
                 "city": m["city"], "date": m["date"], "stage": m["stage"]} for m in candidates]
        out = self._decide(
            "Rank these matches by how much this fan would want to attend, most first. "
            "Prioritise the teams they follow (earlier in the list = higher priority), "
            "then earlier dates. Return {\"order\": [match_id, ...]}.",
            {"follows": profile.get("follows"), "matches": slim})
        if out and isinstance(out.get("order"), list):
            valid = [mid for mid in out["order"] if mid in {m["_id"] for m in candidates}]
            missing = [m["_id"] for m in candidates if m["_id"] not in valid]
            return valid + missing
        return self.fallback.rank_matches(candidates, profile)

    def choose_transit(self, options, ctx, profile):
        if not options:
            return None
        out = self._decide(
            "Choose the single best transit option for this fan. Balance price, duration "
            "and (if they prefer low CO2) emissions. Return {\"id\": transit_id}.",
            {"prefer_low_co2": profile.get("prefer_low_co2"),
             "options": [{"id": o["_id"], "mode": o["mode"], "price": o["price_usd"],
                          "duration_min": o["duration_min"], "co2_kg": o.get("co2_kg")} for o in options]})
        if out and out.get("id") in {o["_id"] for o in options}:
            return out["id"]
        return self.fallback.choose_transit(options, ctx, profile)

    def choose_lodging(self, options, ctx, profile):
        if not options:
            return None
        out = self._decide(
            "Choose the best-value lodging within budget_left for nights nights. Respect "
            "lodging_pref if affordable. Return {\"id\": lodging_id}.",
            {"nights": ctx.get("nights"), "budget_left": ctx.get("budget_left"),
             "lodging_pref": profile.get("lodging_pref"),
             "options": [{"id": o["_id"], "name": o["name"], "tier": o.get("tier"),
                          "rating": o.get("rating"), "price_per_night": o["price_per_night_usd"]} for o in options]})
        if out and out.get("id") in {o["_id"] for o in options}:
            return out["id"]
        return self.fallback.choose_lodging(options, ctx, profile)

    def resolve_disruption(self, disruption, ctx, profile):
        out = self._decide(
            "A disruption hit the trip. Pick a recovery action from: rebook_lodging, "
            "rebook_transit, reschedule_day, replan. Return {\"action\":..., \"reason\":...}.",
            {"disruption": disruption})
        if out and out.get("action"):
            return out
        return self.fallback.resolve_disruption(disruption, ctx, profile)

    def summarize(self, plan, profile):
        out = self._decide(
            "Write one friendly sentence (<=40 words) summarising this plan for the fan. "
            "Return {\"text\": \"...\"}.",
            {"totals": plan["totals"], "follows": profile.get("follows"),
             "n_matches": sum(1 for s in plan["segments"] if s["type"] == "match")})
        if out and out.get("text"):
            return out["text"]
        return self.fallback.summarize(plan, profile)
