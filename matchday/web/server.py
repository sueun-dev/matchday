"""MatchDay mission-control - a dependency-free web server.

Runs on the Python standard library alone (``http.server``), so the hosted demo starts
anywhere with no build step, no Node, and no API keys. Set ``MATCHDAY_MODE=live`` (with the
``live`` extra + keys) to drive the real Gemini brain + MongoDB MCP server instead.

    python3 -m matchday.cli serve            # then open http://localhost:8042
"""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .._env import load_dotenv
from ..agent import build_agent
from ..store import Store

load_dotenv()  # so MATCHDAY_MODE / keys / connection string can come from .env
STATIC = os.path.join(os.path.dirname(__file__), "static")
MODE = os.environ.get("MATCHDAY_MODE", "offline")
# Self-contained mode persists the world to a real on-disk SQLite database, so bookings
# survive a restart. Override the location with MATCHDAY_DB; set it to ":memory:" or empty
# to run without persistence.
DB_PATH = os.environ.get("MATCHDAY_DB", os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "data", "matchday.db")))


class Session:
    """One shared world for the demo; bookings + disruptions persist across restarts."""

    def __init__(self):
        self.store = Store(db_path=DB_PATH or None)
        self.plans = {}
        self.disruptions = {}

    def reset(self):
        self.store.reseed()
        self.plans = {}
        self.disruptions = {}

    def _agent(self, fan_id):
        return build_agent(mode=MODE, profile_id=fan_id, store=self.store)

    def plan(self, fan_id):
        p = self._agent(fan_id).plan()
        self.plans[fan_id] = p
        self.disruptions.pop(fan_id, None)
        return p

    def approve(self, fan_id):
        p = self.plans.get(fan_id)
        if not p:
            raise ValueError("no plan to approve; plan first")
        p = self._agent(fan_id).approve(p)
        self.plans[fan_id] = p
        return p

    def disrupt(self, fan_id, kind):
        p = self.plans.get(fan_id)
        if not p:
            raise ValueError("no plan to disrupt; plan first")
        dis = self._agent(fan_id).inject_disruption(kind, p)
        self.disruptions[fan_id] = dis
        return dis

    def replan(self, fan_id):
        prev = self.plans.get(fan_id)
        dis = self.disruptions.get(fan_id)
        if not prev or not dis:
            raise ValueError("nothing to re-plan; plan then disrupt first")
        p = self._agent(fan_id).replan(prev, dis)
        self.plans[fan_id] = p
        return p


SESSION = Session()


class Handler(BaseHTTPRequestHandler):
    server_version = "MatchDay/0.1"

    def log_message(self, *a):  # quiet
        pass

    # -- helpers -------------------------------------------------------- #
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype):
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except FileNotFoundError:
            self._json({"error": "not found"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def _dataset(self):
        s = SESSION.store
        return {k: s.count(k) for k in ("matches", "cities", "venues", "transit", "lodging", "fans", "reservations")}

    # -- routes --------------------------------------------------------- #
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            return self._file(os.path.join(STATIC, "index.html"), "text/html; charset=utf-8")
        if path == "/api/health":
            return self._json({"ok": True, "mode": MODE, "brain":
                               ("gemini" if MODE == "live" else "offline-policy"),
                               "dataset": self._dataset()})
        if path == "/api/fans":
            fans = SESSION.store.find("fans")
            return self._json([{"id": f["_id"], "name": f["name"], "follows": f["follows"],
                                "home_city": f["home_city"], "budget_usd": f["budget_usd"],
                                "window_start": f["window_start"], "window_end": f["window_end"],
                                "prefer_low_co2": f.get("prefer_low_co2", False),
                                "lodging_pref": f.get("lodging_pref", "any")} for f in fans])
        if path.startswith("/static/"):
            name = path[len("/static/"):]
            ext = name.rsplit(".", 1)[-1].lower()
            ctype = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml",
                     "html": "text/html"}.get(ext, "application/octet-stream")
            return self._file(os.path.join(STATIC, os.path.basename(name)), ctype + "; charset=utf-8")
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        body = self._body()
        fan = body.get("fan_id", "fan-sam")
        try:
            if path == "/api/plan":
                return self._json(SESSION.plan(fan))
            if path == "/api/approve":
                return self._json(SESSION.approve(fan))
            if path == "/api/disrupt":
                return self._json(SESSION.disrupt(fan, body.get("kind", "lodging_sold_out")))
            if path == "/api/replan":
                return self._json(SESSION.replan(fan))
            if path == "/api/reset":
                SESSION.reset()
                return self._json({"ok": True, "dataset": self._dataset()})
        except Exception as e:  # surface planning errors as JSON
            return self._json({"error": str(e)}, 400)
        return self._json({"error": "not found"}, 404)


def serve(port: int = 8042, host: str = "0.0.0.0"):
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"MatchDay mission-control on http://localhost:{port}  (mode: {MODE})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()


if __name__ == "__main__":
    serve()
