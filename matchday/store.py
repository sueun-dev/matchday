"""A small but faithful in-process MongoDB-compatible store.

This is NOT a mock that returns canned answers — it implements a real subset of the
MongoDB query and aggregation language (operator matching + a pipeline engine), so the
offline demo runs the *same* queries the agent would issue against Atlas through the
MongoDB MCP server. Swapping to the real server changes the transport, not the queries.

Supported find filter operators:
    $eq $ne $gt $gte $lt $lte $in $nin $regex $exists  and  $or / $and / $nor
Supported aggregation stages:
    $match $project $group $sort $limit $skip $count $unwind
Supported $group accumulators:
    $sum $avg $min $max $first $last $push $addToSet
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import seed


# --------------------------------------------------------------------------- #
# field access + operator matching
# --------------------------------------------------------------------------- #
def _get(doc: dict, path: str):
    cur: Any = doc
    for part in path.split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def _cmp(value, op: str, target) -> bool:
    if op == "$eq":
        return value == target
    if op == "$ne":
        return value != target
    if op == "$gt":
        return value is not None and value > target
    if op == "$gte":
        return value is not None and value >= target
    if op == "$lt":
        return value is not None and value < target
    if op == "$lte":
        return value is not None and value <= target
    if op == "$in":
        if isinstance(value, list):
            return any(v in target for v in value)
        return value in target
    if op == "$nin":
        return value not in target
    if op == "$regex":
        return value is not None and re.search(target, str(value)) is not None
    if op == "$exists":
        return (value is not None) == bool(target)
    raise ValueError(f"unsupported operator {op}")


def match(doc: dict, flt: Optional[dict]) -> bool:
    if not flt:
        return True
    for key, cond in flt.items():
        if key == "$or":
            if not any(match(doc, c) for c in cond):
                return False
            continue
        if key == "$and":
            if not all(match(doc, c) for c in cond):
                return False
            continue
        if key == "$nor":
            if any(match(doc, c) for c in cond):
                return False
            continue
        value = _get(doc, key)
        if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
            for op, target in cond.items():
                if not _cmp(value, op, target):
                    return False
        else:
            if value != cond:
                return False
    return True


# --------------------------------------------------------------------------- #
# aggregation helpers
# --------------------------------------------------------------------------- #
def _resolve(doc: dict, expr):
    """Resolve a group/project expression against a document."""
    if isinstance(expr, str) and expr.startswith("$"):
        return _get(doc, expr[1:])
    if isinstance(expr, dict):
        return {k: _resolve(doc, v) for k, v in expr.items()}
    return expr


def _key_of(value) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _accumulate(acc_spec: dict, docs: List[dict]) -> dict:
    out: Dict[str, Any] = {}
    for field, spec in acc_spec.items():
        (op, expr), = spec.items()
        vals = [_resolve(d, expr) for d in docs]
        nn = [v for v in vals if v is not None]
        if op == "$sum":
            out[field] = sum(v if isinstance(v, (int, float)) else 1 for v in vals) \
                if expr != 1 else len(docs)
        elif op == "$avg":
            out[field] = (sum(nn) / len(nn)) if nn else None
        elif op == "$min":
            out[field] = min(nn) if nn else None
        elif op == "$max":
            out[field] = max(nn) if nn else None
        elif op == "$first":
            out[field] = vals[0] if vals else None
        elif op == "$last":
            out[field] = vals[-1] if vals else None
        elif op == "$push":
            out[field] = vals
        elif op == "$addToSet":
            seen, uniq = set(), []
            for v in vals:
                kk = _key_of(v)
                if kk not in seen:
                    seen.add(kk)
                    uniq.append(v)
            out[field] = uniq
        else:
            raise ValueError(f"unsupported accumulator {op}")
    return out


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
class Store:
    def __init__(self, data: Optional[Dict[str, List[dict]]] = None):
        self._data: Dict[str, List[dict]] = copy.deepcopy(data or seed.build())

    # -- helpers --------------------------------------------------------- #
    def collection(self, name: str) -> List[dict]:
        if name not in self._data:
            raise KeyError(f"no such collection: {name}")
        return self._data[name]

    def collections(self) -> List[str]:
        return sorted(self._data)

    def snapshot(self) -> Dict[str, List[dict]]:
        return copy.deepcopy(self._data)

    # -- reads ----------------------------------------------------------- #
    def find(self, collection: str, filter: Optional[dict] = None,
             projection: Optional[dict] = None,
             sort: Optional[Sequence[Tuple[str, int]]] = None,
             limit: Optional[int] = None, skip: int = 0) -> List[dict]:
        rows = [d for d in self.collection(collection) if match(d, filter)]
        if sort:
            for field, direction in reversed(list(sort)):
                rows.sort(key=lambda d, f=field: (_get(d, f) is None, _get(d, f)),
                          reverse=direction < 0)
        if skip:
            rows = rows[skip:]
        if limit is not None:
            rows = rows[:limit]
        rows = copy.deepcopy(rows)
        if projection:
            rows = [_project(d, projection) for d in rows]
        return rows

    def count(self, collection: str, filter: Optional[dict] = None) -> int:
        return sum(1 for d in self.collection(collection) if match(d, filter))

    def aggregate(self, collection: str, pipeline: List[dict]) -> List[dict]:
        rows: List[dict] = copy.deepcopy(self.collection(collection))
        for stage in pipeline:
            (op, spec), = stage.items()
            if op == "$match":
                rows = [d for d in rows if match(d, spec)]
            elif op == "$project":
                rows = [_project(d, spec) for d in rows]
            elif op == "$sort":
                for field, direction in reversed(list(spec.items())):
                    rows.sort(key=lambda d, f=field: (_get(d, f) is None, _get(d, f)),
                              reverse=direction < 0)
            elif op == "$limit":
                rows = rows[:spec]
            elif op == "$skip":
                rows = rows[spec:]
            elif op == "$count":
                rows = [{spec: len(rows)}]
            elif op == "$unwind":
                path = spec[1:] if isinstance(spec, str) else spec["path"][1:]
                out = []
                for d in rows:
                    arr = _get(d, path) or []
                    for item in arr:
                        nd = copy.deepcopy(d)
                        nd[path] = item
                        out.append(nd)
                rows = out
            elif op == "$group":
                rows = _group(rows, spec)
            else:
                raise ValueError(f"unsupported stage {op}")
        return rows

    # -- writes ---------------------------------------------------------- #
    def insert_many(self, collection: str, docs: List[dict]) -> dict:
        self._data.setdefault(collection, [])
        self._data[collection].extend(copy.deepcopy(docs))
        return {"inserted_count": len(docs), "inserted_ids": [d.get("_id") for d in docs]}

    def update_many(self, collection: str, filter: dict, update: dict) -> dict:
        n = 0
        for d in self.collection(collection):
            if match(d, filter):
                _apply_update(d, update)
                n += 1
        return {"matched_count": n, "modified_count": n}

    def delete_many(self, collection: str, filter: dict) -> dict:
        col = self.collection(collection)
        keep = [d for d in col if not match(d, filter)]
        removed = len(col) - len(keep)
        self._data[collection] = keep
        return {"deleted_count": removed}


def _project(doc: dict, projection: dict) -> dict:
    if not projection:
        return doc
    includes = {k for k, v in projection.items() if v and not (isinstance(v, str) and v.startswith("$"))}
    excludes = {k for k, v in projection.items() if v == 0}
    renames = {k: v[1:] for k, v in projection.items() if isinstance(v, str) and v.startswith("$")}
    out: Dict[str, Any] = {}
    if includes or renames:
        for k in includes:
            if k in doc:
                out[k] = doc[k]
        for new, src in renames.items():
            out[new] = _get(doc, src)
        if "_id" not in projection and "_id" in doc:
            out.setdefault("_id", doc["_id"])
        if projection.get("_id") == 0:
            out.pop("_id", None)
        return out
    return {k: v for k, v in doc.items() if k not in excludes}


def _group(rows: List[dict], spec: dict) -> List[dict]:
    id_expr = spec["_id"]
    acc_spec = {k: v for k, v in spec.items() if k != "_id"}
    buckets: Dict[str, Tuple[Any, List[dict]]] = {}
    order: List[str] = []
    for d in rows:
        gid = _resolve(d, id_expr)
        key = _key_of(gid)
        if key not in buckets:
            buckets[key] = (gid, [])
            order.append(key)
        buckets[key][1].append(d)
    out = []
    for key in order:
        gid, docs = buckets[key]
        row = {"_id": gid}
        row.update(_accumulate(acc_spec, docs))
        out.append(row)
    return out


def _apply_update(doc: dict, update: dict) -> None:
    for op, fields in update.items():
        if op == "$set":
            for k, v in fields.items():
                doc[k] = v
        elif op == "$inc":
            for k, v in fields.items():
                doc[k] = (doc.get(k) or 0) + v
        elif op == "$push":
            for k, v in fields.items():
                doc.setdefault(k, []).append(v)
        elif op == "$addToSet":
            for k, v in fields.items():
                arr = doc.setdefault(k, [])
                if v not in arr:
                    arr.append(v)
        else:
            raise ValueError(f"unsupported update operator {op}")
