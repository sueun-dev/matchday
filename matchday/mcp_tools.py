"""The data superpower: a MongoDB MCP tool gateway.

The agent never touches the database directly. It calls a small, typed tool surface
that mirrors the official MongoDB MCP server (`mongodb-js/mongodb-mcp-server`):

    find · aggregate · count · insert-many · update-many

Two interchangeable implementations behind one interface:

  * ``StubGateway``  — offline. Runs the queries against the in-process ``Store``
    (a real MongoDB query/aggregation subset). No Node, no Atlas, no keys.
  * ``LiveGateway``  — production. Speaks MCP over stdio to the real MongoDB MCP
    server, which talks to your Atlas cluster. Same tool names, same arguments.

Every call is appended to ``gateway.trace`` — that trace is exactly what the UI shows
as "the queries the agent ran", and what makes the agent's reasoning auditable.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .store import Store

DEFAULT_DB = "matchday"


class ToolGateway:
    """Logs every tool call, then delegates to the concrete implementation."""

    server = "mongodb-mcp"

    def __init__(self, database: str = DEFAULT_DB):
        self.database = database
        self.trace: List[dict] = []

    # -- public tool surface (mirrors the MongoDB MCP server) ------------ #
    def find(self, collection: str, filter: Optional[dict] = None,
             projection: Optional[dict] = None,
             sort: Optional[Sequence[Tuple[str, int]]] = None,
             limit: Optional[int] = None) -> List[dict]:
        t0 = time.perf_counter()
        rows = self._find(collection, filter, projection, sort, limit)
        self._log("find", collection,
                  {"filter": filter, "projection": projection,
                   "sort": sort, "limit": limit},
                  len(rows), f"find {collection} -> {len(rows)} docs", t0)
        return rows

    def aggregate(self, collection: str, pipeline: List[dict]) -> List[dict]:
        t0 = time.perf_counter()
        rows = self._aggregate(collection, pipeline)
        stages = ", ".join(next(iter(s)) for s in pipeline)
        self._log("aggregate", collection, {"pipeline": pipeline},
                  len(rows), f"aggregate {collection} [{stages}] -> {len(rows)} rows", t0)
        return rows

    def count(self, collection: str, filter: Optional[dict] = None) -> int:
        t0 = time.perf_counter()
        n = self._count(collection, filter)
        self._log("count", collection, {"filter": filter}, n,
                  f"count {collection} -> {n}", t0)
        return n

    def insert_many(self, collection: str, docs: List[dict]) -> dict:
        t0 = time.perf_counter()
        res = self._insert_many(collection, docs)
        self._log("insert-many", collection, {"documents": len(docs)},
                  res.get("inserted_count", 0),
                  f"insert-many {collection} -> {res.get('inserted_count', 0)} inserted", t0)
        return res

    def update_many(self, collection: str, filter: dict, update: dict) -> dict:
        t0 = time.perf_counter()
        res = self._update_many(collection, filter, update)
        self._log("update-many", collection, {"filter": filter, "update": update},
                  res.get("modified_count", 0),
                  f"update-many {collection} -> {res.get('modified_count', 0)} modified", t0)
        return res

    # -- trace ----------------------------------------------------------- #
    def _log(self, tool, collection, args, result_count, summary, t0):
        self.trace.append({
            "seq": len(self.trace) + 1,
            "server": self.server,
            "tool": tool,
            "database": self.database,
            "collection": collection,
            "args": _compact(args),
            "result_count": result_count,
            "summary": summary,
            "ms": round((time.perf_counter() - t0) * 1000, 2),
        })

    def reset_trace(self):
        self.trace = []

    # -- to be implemented by concrete gateways -------------------------- #
    def _find(self, *a, **k): raise NotImplementedError
    def _aggregate(self, *a, **k): raise NotImplementedError
    def _count(self, *a, **k): raise NotImplementedError
    def _insert_many(self, *a, **k): raise NotImplementedError
    def _update_many(self, *a, **k): raise NotImplementedError


class StubGateway(ToolGateway):
    """Offline gateway backed by the in-process Store."""

    def __init__(self, store: Optional[Store] = None, database: str = DEFAULT_DB):
        super().__init__(database)
        self.store = store or Store()

    def _find(self, collection, filter, projection, sort, limit):
        return self.store.find(collection, filter, projection, sort, limit)

    def _aggregate(self, collection, pipeline):
        return self.store.aggregate(collection, pipeline)

    def _count(self, collection, filter):
        return self.store.count(collection, filter)

    def _insert_many(self, collection, docs):
        return self.store.insert_many(collection, docs)

    def _update_many(self, collection, filter, update):
        return self.store.update_many(collection, filter, update)


class LiveGateway(ToolGateway):
    """Production gateway: speaks MCP over stdio to the real MongoDB MCP server.

    Requires the ``live`` extra (``pip install 'matchday[live]'``) and Node.js on the
    host (the MongoDB MCP server runs via ``npx``). Configure with the Atlas
    connection string in ``MDB_MCP_CONNECTION_STRING``. See docs/DEPLOY.md.
    """

    def __init__(self, connection_string: str, database: str = DEFAULT_DB, read_only: bool = False):
        super().__init__(database)
        self._conn = connection_string
        self._read_only = read_only
        self._loop = None
        self._thread = None
        self._session = None

    def _ensure(self):
        """Run the MCP session on a dedicated event-loop thread so the synchronous
        orchestrator can call into it. A single long-lived coroutine holds the stdio +
        session contexts open for the loop's lifetime (entering them in one coroutine and
        calling from another tears down anyio's reader tasks and breaks the pipe)."""
        if self._session is not None:
            return
        import asyncio
        import threading
        from mcp import ClientSession, StdioServerParameters  # lazy: needs the `live` extra
        from mcp.client.stdio import stdio_client

        self._loop = asyncio.new_event_loop()
        ready, boot_err = threading.Event(), {}
        params = StdioServerParameters(
            command="npx",
            args=["-y", "mongodb-mcp-server", "--connectionString", self._conn,
                  "--readOnly", "true" if self._read_only else "false"])

        async def _serve():
            try:
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as sess:
                        await sess.initialize()
                        self._session = sess
                        self._stop = asyncio.Event()
                        ready.set()
                        await self._stop.wait()  # keep contexts alive until close()
            except Exception as e:  # surface connection/boot failures to the caller
                boot_err["e"] = e
                ready.set()

        def _run():
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(_serve())

        self._thread = threading.Thread(target=_run, name="matchday-mcp", daemon=True)
        self._thread.start()
        ready.wait(timeout=90)
        if "e" in boot_err:
            raise boot_err["e"]
        if self._session is None:
            raise RuntimeError("MongoDB MCP session failed to initialize within 90s")

    def close(self):
        """Cleanly release the MCP session + server subprocess."""
        if self._loop is not None and getattr(self, "_stop", None) is not None:
            self._loop.call_soon_threadsafe(self._stop.set)

    def _call(self, tool: str, arguments: dict):
        import asyncio
        self._ensure()
        arguments = {"database": self.database, **arguments}
        fut = asyncio.run_coroutine_threadsafe(self._session.call_tool(tool, arguments), self._loop)
        return fut.result(timeout=60)

    def _find(self, collection, filter, projection, sort, limit):
        args = {"collection": collection, "filter": filter or {}}
        if projection:
            args["projection"] = projection
        if sort:
            args["sort"] = {f: d for f, d in sort}
        if limit is not None:
            args["limit"] = limit
        return _extract_docs(self._call("find", args))

    def _aggregate(self, collection, pipeline):
        return _extract_docs(self._call("aggregate", {"collection": collection, "pipeline": pipeline}))

    def _count(self, collection, filter):
        return _extract_count(self._call("count", {"collection": collection, "query": filter or {}}))

    def _insert_many(self, collection, docs):
        sc = _result_structured(self._call("insert-many", {"collection": collection, "documents": docs}))
        return {"inserted_count": (sc or {}).get("insertedCount", len(docs))}

    def _update_many(self, collection, filter, update):
        sc = _result_structured(self._call("update-many", {"collection": collection, "filter": filter, "update": update}))
        return {"modified_count": (sc or {}).get("modifiedCount", 0),
                "matched_count": (sc or {}).get("matchedCount", 0)}


def make_gateway(mode: str = "offline", store: Optional[Store] = None,
                 connection_string: Optional[str] = None,
                 database: str = DEFAULT_DB) -> ToolGateway:
    if mode == "live":
        connection_string = connection_string or os.environ.get("MDB_MCP_CONNECTION_STRING")
        if not connection_string:
            raise ValueError("live mode needs a MongoDB connection string "
                             "(set MDB_MCP_CONNECTION_STRING)")
        return LiveGateway(connection_string, database)
    return StubGateway(store, database)


# --------------------------------------------------------------------------- #
def _compact(args: dict) -> dict:
    return {k: v for k, v in args.items() if v is not None}


# The MongoDB MCP server returns query results as text, wrapping the JSON array of
# documents in <untrusted-user-data-UUID> tags (its prompt-injection guard); writes/counts
# come back as a sentence and/or structuredContent. These helpers parse all of that.
_UNTRUSTED = re.compile(r"<untrusted-user-data-[0-9a-fA-F-]+>(.*?)</untrusted-user-data-[0-9a-fA-F-]+>", re.DOTALL)


def _result_text(result) -> str:
    return "\n".join(getattr(b, "text", "") or "" for b in (getattr(result, "content", None) or []))


def _result_structured(result):
    return getattr(result, "structuredContent", None)


def _extract_docs(result) -> List[dict]:
    sc = _result_structured(result)
    if isinstance(sc, dict):
        for k in ("documents", "results", "content", "data"):
            if isinstance(sc.get(k), list):
                return sc[k]
    text = _result_text(result)
    # The server wraps results in <untrusted-user-data-UUID> tags, but its warning prose
    # ALSO names those tags inline ("...between the <tag> and </tag>..."), so a naive match
    # grabs the wrong span. Scan every tagged block plus the raw brackets, and return the
    # first chunk that actually parses as a JSON array/object.
    candidates = list(_UNTRUSTED.findall(text))
    i, j = text.find("["), text.rfind("]")
    if 0 <= i < j:
        candidates.append(text[i:j + 1])
    for blob in candidates:
        blob = blob.strip()
        if not blob or blob[0] not in "[{":
            continue
        try:
            data = json.loads(blob)
            return data if isinstance(data, list) else [data]
        except Exception:
            continue
    return []


def _extract_count(result) -> int:
    sc = _result_structured(result)
    if isinstance(sc, dict) and "count" in sc:
        return int(sc["count"])
    m = re.search(r"(\d[\d,]*)\s+document", _result_text(result))
    return int(m.group(1).replace(",", "")) if m else 0
