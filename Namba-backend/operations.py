"""Bounded HTTP history kept separately from the wiki's write lock and backups."""
import logging
import os
import sqlite3
import time
from collections import defaultdict
from contextlib import closing
from math import ceil
from threading import Lock

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

import db

_started = time.monotonic()
_HISTORY = db.DB_PATH + ".requests"
_LIMIT = 20000
_DAYS = 7
_lock = Lock()
_writer = None


def runtime():
    return {"uptime": int(time.monotonic() - _started),
            "revision": os.getenv("NAMBA_REVISION", ""),
            "run": os.getenv("NAMBA_RUN_ID", "")}


def _cutoff():
    return int((time.time() - _DAYS * 86400) * 1000)


def _database():
    # Called under _lock. Serialize writes on one connection, with independent
    # read snapshots so a report never blocks a request on the wiki.
    global _writer
    if _writer is None:
        con = sqlite3.connect(_HISTORY, timeout=.25, check_same_thread=False)
        con.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
                method TEXT NOT NULL, route TEXT NOT NULL, status INTEGER NOT NULL,
                headers_ms REAL, ms REAL NOT NULL, size INTEGER NOT NULL, cache TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS requests_at ON requests(at);
        """)
        _writer = con
    return _writer


def _save(row):
    try:
        with _lock, _database() as con:
            cur = con.execute("""INSERT INTO requests(at, method, route, status, headers_ms, ms, size, cache)
                                 VALUES (:at,:method,:route,:status,:headers_ms,:ms,:size,:cache)""", row)
            con.execute("DELETE FROM requests WHERE id <= ?", (cur.lastrowid - _LIMIT,))
            con.execute("DELETE FROM requests WHERE at < ?", (_cutoff(),))
    except sqlite3.Error:
        logging.exception("Could not persist HTTP metrics")


def _summary(rows):
    times = sorted(r["ms"] for r in rows)
    n = len(times)
    return {"count": n, "errors": sum(r["status"] >= 500 for r in rows),
            "bytes": sum(r["size"] for r in rows),
            "median": times[ceil(n * .5) - 1] if n else None,
            "p95": times[ceil(n * .95) - 1] if n else None}


def snapshot(view="requests", q="", exact=False, status="", cache=None, offset=0, until=0):
    with _lock:
        _database()
    with closing(sqlite3.connect(_HISTORY)) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")
        latest = con.execute("SELECT coalesce(max(id),0) FROM requests").fetchone()[0]
        until = min(until or latest, latest)
        clauses = ["at >= ?", "id <= ?"]
        values = [_cutoff(), until]
        if view == "security":
            clauses.append("status IN (403,429)")
        elif view == "errors":
            clauses.append("status >= 400")
        where = " AND ".join(clauses)
        codes = [403, 429] if view == "security" else [
            r[0] for r in con.execute(f"SELECT DISTINCT status FROM requests WHERE {where} ORDER BY status", values)]
        if q:
            clauses.append("method || ' ' || route = ?" if exact else
                           "instr(lower(method || ' ' || route), lower(?)) > 0")
            values.append(q if exact else q.strip())
        if status:
            clauses.append("CAST(status AS TEXT) LIKE ?")
            values.append(status + "%")
        if cache is not None:
            clauses.append("cache = ?")
            values.append(cache)
        where = " AND ".join(clauses)
        order = "ms DESC, id DESC" if view == "slow" else "id DESC"
        rows = con.execute(f"SELECT * FROM requests WHERE {where} ORDER BY {order}", values).fetchall()

    groups = []
    if view in ("overview", "performance", "status", "cache"):
        grouped = defaultdict(list)
        for r in rows:
            key = str(r["status"]) if view == "status" else r["method"] + " " + r["route"]
            grouped[key, r["cache"] if view == "cache" else None].append(r)
        for (key, policy), members in grouped.items():
            groups.append({"label": key, "cache": policy, **_summary(members)})
        sort = {"performance": "p95", "cache": "bytes"}.get(view, "count")
        groups.sort(key=lambda g: g[sort], reverse=True)
    offset = offset if offset < len(rows) else 0
    return {"capacity": _LIMIT, "days": _DAYS, "codes": codes, "until": until, "offset": offset,
            "total": _summary(rows), "groups": groups,
            "rows": [] if groups else [dict(r) for r in rows[offset:offset + 50]]}


def _route(scope):
    # Only framework templates and fixed buckets. Never record arbitrary paths,
    # query parameters, cookies, addresses or request/response bodies.
    route = getattr(scope.get("route"), "path", None)
    if route and route != "/{path:path}":
        return route
    path = scope["path"]
    if path == "/":
        return "/"
    for prefix in ("assets", "uploads", "api", "n", "p", "admin"):
        if path.startswith(f"/{prefix}/") or path == f"/{prefix}":
            return f"/{prefix}/*"
    return "/*"


def _probe(scope, status):
    # The Dockerfile's HEALTHCHECK: stdlib urllib from inside the container.
    # Four rows a minute of it would push real requests out of the history.
    # Address and agent can both be forged through a proxy, so only a successful
    # read of its two URLs is skipped: a refusal or an error is always recorded.
    return (status == 200 and scope["method"] == "GET" and scope["path"] in ("/", "/api/tags")
            and (scope.get("client") or ("",))[0] == "127.0.0.1"
            and Headers(scope=scope).get("user-agent", "").startswith("Python-urllib/"))


class OriginMetrics:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/api/admin/operations":
            return await self.app(scope, receive, send)

        start = time.perf_counter()
        method = scope["method"]
        row = dict(at=int(time.time() * 1000),
                   method=method if method in {"GET", "HEAD", "POST", "PUT", "PATCH",
                                               "DELETE", "OPTIONS"} else "OTHER",
                   status=500, headers_ms=None, size=0, cache="")

        async def measure(message):
            if message["type"] == "http.response.start":
                row.update(status=message["status"],
                           headers_ms=round((time.perf_counter() - start) * 1000, 2),
                           cache=Headers(scope=message).get("cache-control", "")[:128])
            elif message["type"] == "http.response.body":
                row["size"] += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, receive, measure)
        finally:
            if not _probe(scope, row["status"]):
                row.update(route=_route(scope), ms=round((time.perf_counter() - start) * 1000, 2))
                await run_in_threadpool(_save, row)


_github_lock = Lock()
_cache = {}


def github_history(deployments=False):
    """Cache both feeds for three minutes to share the anonymous GitHub quota."""
    import httpx

    if deployments:
        path = "deployments"
        params = {"environment": "production"}
        fields = ("id", "sha", "ref", "created_at", "environment")
    else:
        path = "actions/workflows/deploy.yml/runs"
        params = {}
        fields = ("id", "run_number", "head_sha", "head_branch", "event",
                  "created_at", "status", "conclusion")
    with _github_lock:
        expires, rows = _cache.get(path, (0, None))
        if time.monotonic() >= expires:
            try:
                response = httpx.get("https://api.github.com/repos/Dodant/Namba/" + path,
                                     params={**params, "per_page": 30}, timeout=5)
                response.raise_for_status()
                data = response.json()
                items = data if deployments else data["workflow_runs"]
                rows = [{k: item[k] for k in fields} for item in items]
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                rows = None
            _cache[path] = (time.monotonic() + 180, rows)
        return rows


def deployment_status(deployment_id):
    """Fetch job details only when opened, for a known production deployment."""
    import httpx
    import re

    deployments = github_history(True)
    row = next((d for d in deployments or [] if d["id"] == deployment_id), None)
    if not row:
        return None
    path = f"deployments/{deployment_id}/statuses"
    with _github_lock:
        now = time.monotonic()
        for key in [k for k, v in _cache.items() if v[0] <= now]:
            del _cache[key]
        if path not in _cache:
            try:
                response = httpx.get("https://api.github.com/repos/Dodant/Namba/" + path, timeout=5)
                response.raise_for_status()
                latest = (response.json() or [{"state": "pending"}])[0]
                match = re.fullmatch(r"https://github\.com/Dodant/Namba/actions/runs/(\d+)(?:/job/\d+)?",
                                     latest.get("log_url") or "")
                status = {"state": latest["state"], "run": match[1] if match else ""}
            except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
                status = None
            _cache[path] = (now + 180, status)
        status = _cache[path][1]
        if not status:
            return None
        info = runtime()
        serving = bool(status["run"] and status["run"] == info["run"] and row["sha"] == info["revision"])
        return {**status, "serving": serving}
