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

    def __init__(self, connection_string: str, database: str = DEFAULT_DB):
        super().__init__(database)
        self._conn = connection_string
        self._session = None  # established lazily in _ensure()

    def _ensure(self):
        if self._session is not None:
            return
        # Imported lazily so the offline package has zero dependencies.
        import asyncio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._asyncio = asyncio
        self._loop = asyncio.new_event_loop()
        params = StdioServerParameters(
            command="npx",
            args=["-y", "mongodb-mcp-server", "--connectionString", self._conn],
        )

        async def _connect():
            self._stdio_ctx = stdio_client(params)
            read, write = await self._stdio_ctx.__aenter__()
            self._session = ClientSession(read, write)
            await self._session.__aenter__()
            await self._session.initialize()

        self._loop.run_until_complete(_connect())

    def _call(self, tool: str, arguments: dict):
        self._ensure()
        arguments = {"database": self.database, **arguments}
        result = self._loop.run_until_complete(self._session.call_tool(tool, arguments))
        return _parse_mcp_result(result)

    def _find(self, collection, filter, projection, sort, limit):
        args = {"collection": collection, "filter": filter or {}}
        if projection:
            args["projection"] = projection
        if sort:
            args["sort"] = {f: d for f, d in sort}
        if limit is not None:
            args["limit"] = limit
        return _as_list(self._call("find", args))

    def _aggregate(self, collection, pipeline):
        return _as_list(self._call("aggregate", {"collection": collection, "pipeline": pipeline}))

    def _count(self, collection, filter):
        res = self._call("count", {"collection": collection, "query": filter or {}})
        return int(res.get("count", 0)) if isinstance(res, dict) else int(res)

    def _insert_many(self, collection, docs):
        res = self._call("insert-many", {"collection": collection, "documents": docs})
        return {"inserted_count": (res or {}).get("insertedCount", len(docs))}

    def _update_many(self, collection, filter, update):
        res = self._call("update-many", {"collection": collection, "filter": filter, "update": update})
        return {"modified_count": (res or {}).get("modifiedCount", 0),
                "matched_count": (res or {}).get("matchedCount", 0)}


def make_gateway(mode: str = "offline", store: Optional[Store] = None,
                 connection_string: Optional[str] = None,
                 database: str = DEFAULT_DB) -> ToolGateway:
    if mode == "live":
        if not connection_string:
            raise ValueError("live mode needs a MongoDB connection string "
                             "(set MDB_MCP_CONNECTION_STRING)")
        return LiveGateway(connection_string, database)
    return StubGateway(store, database)


# --------------------------------------------------------------------------- #
def _compact(args: dict) -> dict:
    return {k: v for k, v in args.items() if v is not None}


def _as_list(res) -> List[dict]:
    if isinstance(res, list):
        return res
    if isinstance(res, dict):
        for key in ("documents", "results", "data"):
            if key in res:
                return res[key]
    return []


def _parse_mcp_result(result) -> Any:
    """MCP tool results carry content blocks; pull JSON/text out of them."""
    import json
    content = getattr(result, "content", None) or []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            try:
                return json.loads(text)
            except Exception:
                return text
    sc = getattr(result, "structuredContent", None)
    return sc if sc is not None else {}
