"""One row for everything that happened, and the identity behind it.

Two jobs that are really one. `client_of()` answers "who is this request from"
without ever storing an address, and `record()` writes down what they did. The
table is the wiki's activity feed, the operator's audit log and the raw material
for spotting a spammer, which is why they are one table and not three: the
shape is identical and the dashboard would otherwise be a UNION.

Append-only, by convention rather than by trigger -- nothing in this codebase
issues an UPDATE or a DELETE against `events`. That is what makes it an audit
log an operator cannot quietly tidy up after themselves in. It has no foreign
keys for the same reason `revisions` has none: a record of what happened to a
thing has to outlive the thing.

At the bottom is the one thing in here that is not an event and says so: the
editor plugin's daily counter, which needs `client_of()` and nothing else this
file does.
"""
import hashlib
import json
import os
import secrets
import time

import db

# The cookie that keeps one visitor one client across a changed address. Set on
# the document rather than from a middleware, so one page load sets it once
# instead of once per asset. Advisory: clearing it is a click, which is exactly
# why the IP hash is kept beside it.
COOKIE = "namba_cid"
COOKIE_MAX_AGE = 400 * 24 * 3600   # the ceiling Chrome enforces anyway

SECRET_PATH = os.path.join(os.path.dirname(os.path.abspath(db.DB_PATH)), "secret.key")


def _secret():
    """The per-install key the client hashes are salted with.

    Durable on purpose, and not left to an environment variable somebody
    forgets to set: a key that changed on restart would void every stored block
    and orphan every hash in this table without anything failing loudly.
    NAMBA_SECRET wins if it is set -- put it in the environment if the database
    directory is not somewhere you want a key. Otherwise one is written beside
    the database, and **it belongs in the backup with the database**: without it
    the hashes in here stop matching anything.
    """
    env = os.environ.get("NAMBA_SECRET")
    if env:
        return env.encode()
    try:
        # 0600 at creation, not by a chmod afterwards -- the gap between a
        # world-readable file and the fix is the whole problem. O_EXCL so two
        # workers starting together cannot each write a different key: the
        # loser falls through to the read below.
        fd = os.open(SECRET_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(secrets.token_hex(32).encode())
    except FileExistsError:
        pass
    with open(SECRET_PATH, "rb") as fh:
        return fh.read().strip()


SECRET = _secret()


def _hash(value):
    """Salted, not bare: the whole IPv4 space is a rainbow table anybody can
    build in an afternoon, and a bare sha256 of an address is the address."""
    return hashlib.sha256(SECRET + b"\x00" + value.encode()).hexdigest()


def client_of(request):
    """Who this request is from, as hashes and no address.

    The raw IP is never stored anywhere -- not in this table, not in the write
    limiter's dict, not in a log line this code writes. The user agent goes the
    same way. The cookie hash is None when there is no cookie rather than the
    hash of "": every visitor without one would otherwise look like the same
    client, which is the opposite of what it is for.
    """
    cid = request.cookies.get(COOKIE)
    return {
        "ip_hash": _hash(request.client.host if request.client else "unknown"),
        "ua_hash": _hash(request.headers.get("user-agent", "")),
        "client_hash": _hash(cid) if cid else None,
    }


# A visitor's own writes, as SQL. A crash and a refused sign-in have no admin_id
# either, and neither is a change somebody made to the wiki.
VISITOR = "admin_id IS NULL AND action NOT IN ('ERROR', 'LOGIN_FAILED')"


def record(con, action, *, client=None, who=None, target_type=None, target_id=None,
           revision_id=None, admin_id=None, **meta):
    """Append one row. Returns its id.

    `admin_id` is what separates the two halves of the table: None is a visitor,
    set is an audit row for an operator's own decision. `who` is the nickname
    that was typed, when there was one -- it is not an identity and is not
    checked, exactly like `posts.author`.
    """
    cur = con.execute(
        """INSERT INTO events (at, action, admin_id, actor, target_type, target_id,
                               revision_id, ip_hash, ua_hash, client_hash, meta)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (db.now(), action, admin_id, who, target_type, target_id, revision_id,
         (client or {}).get("ip_hash"), (client or {}).get("ua_hash"),
         (client or {}).get("client_hash"),
         json.dumps(meta, ensure_ascii=False) if meta else None),
    )
    return cur.lastrowid


# --- the editor plugin --------------------------------------------------
# What the plugin's curl sends as its user agent. A prefix rather than the whole
# string, so a later version may sign itself and still be counted.
PLUGIN_UA = "namba-plugin"


def is_plugin(request):
    """Whether this request says it is the plugin.

    Self-declared and forgeable, like everything else on a wiki with no
    accounts -- what it buys is the opposite of identification. A browser
    reading the wiki records nothing at all, so the one read this codebase
    writes down is the one that asked to be.
    """
    return request.headers.get("user-agent", "").startswith(PLUGIN_UA)


# Calls not written yet, per client: `{ip_hash: [day, calls, first_at, last_at,
# monotonic]}`. The fourth structure in this codebase that lives in process
# memory, and the root CLAUDE.md's one-process rule names it beside the other
# three -- a second worker is a second dict and one client's calls split
# between them.
#
# It exists because a count is not worth a write lock per request. `/api/posts`
# is the endpoint every page of the wiki reads from and it carries no limiter,
# reads being free here, so an upsert per call let a forged user agent hold
# SQLite's one write lock on an unmetered path. One write per client per
# minute instead, with the calls in between added up here (ADR-0028).
_pending = {}
PLUGIN_FLUSH = 60
# The same sweep, for the same reason, as main.KEEP_CLIENTS: an entry stays
# after its calls are written so that the next one knows when the window
# started, so without this every address that ever asked would sit here for
# the life of the process. Only entries with nothing pending are dropped --
# an absent entry writes immediately, which is the right answer for a client
# whose window has expired anyway.
PLUGIN_KEEP = 10_000


def _flush(con, h, day, calls, first_at, last_at):
    con.execute(
        """INSERT INTO plugin_days (day, ip_hash, calls, first_at, last_at)
           VALUES (?,?,?,?,?)
           ON CONFLICT(day, ip_hash) DO UPDATE
             SET calls = calls + excluded.calls, last_at = excluded.last_at""",
        (day, h, calls, first_at, last_at),
    )


def count_plugin(con, client):
    """One row per client per day, and at most one write a minute. Not an event.

    `plugin_days` in the schema has the argument for the separate table and
    `_pending` above has the argument for not writing on every call. What
    belongs here is the consequence: this is the only write in the codebase
    that is not something a person did, so it takes no `action`, no actor and
    no target -- a count, a first and a last, and no way to ask it who.

    The first call of a day is written straight away, so a client that runs the
    plugin once is a client the panel has heard of. The calls inside the minute
    after it are added up in memory and land on the call that follows, which is
    the one place a count can be lost: whatever is still pending when the
    process stops, or when a client stops asking, is never written. Under a
    minute of one client's polling is the whole of it, and a usage figure is
    allowed to be that honest -- a write lock on the wiki's busiest read is
    not.
    """
    at, mono = db.now(), time.monotonic()
    day, h = at[:10], client["ip_hash"]
    held = _pending.get(h)
    if held and held[0] == day and mono - held[4] < PLUGIN_FLUSH:
        held[1] += 1
        held[3] = at
        return
    if len(_pending) > PLUGIN_KEEP:
        for k in [k for k, v in _pending.items()
                  if not v[1] and mono - v[4] >= PLUGIN_FLUSH]:
            del _pending[k]
    if held and held[0] != day and held[1]:
        # yesterday's tail, filed under the day it happened on
        _flush(con, h, held[0], held[1], held[2], held[3])
    carried = held[1] if held and held[0] == day else 0
    _flush(con, h, day, carried + 1, at, at)
    _pending[h] = [day, 0, at, at, mono]
