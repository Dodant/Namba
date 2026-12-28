"""Tells the operator's chat that something is waiting (ADR-0037).

Counts and a link, never what was filed: a removal request usually restates the
very thing it wants gone, and no purge reaches a chat server.
"""
import logging
import os
import time
from contextlib import closing
from threading import Lock, Timer
from urllib.parse import urlsplit

import db
import og_image

# An incoming webhook's URL is its password, so it is never logged. Unset: off.
WEBHOOK = os.environ.get("NAMBA_WEBHOOK_URL", "").strip()
_GAP = 300  # seconds between two messages, so a script filing reports is not a siren
_lock = Lock()
_next = 0.0
_pending = False


def waiting(con):
    """The three queues an operator answers. The dashboard shows the same."""
    def one(sql):
        return con.execute(sql).fetchone()[0]
    return {
        "requests_pending": one("SELECT COUNT(*) FROM delete_requests WHERE status = 'PENDING'"),
        "reports_open": one("SELECT COUNT(*) FROM reports WHERE status = 'OPEN'"),
        # reports and removal requests about a link, which wait on the Origins
        # page and in neither queue above
        "origin_flags_open": one("SELECT COUNT(*) FROM origin_flags WHERE status = 'OPEN'"),
    }


def filed():
    """Call after the commit. Returns at once: the first message goes out now,
    and whatever is filed inside the gap shares the one sent when it ends."""
    global _pending
    if not WEBHOOK:
        return
    with _lock:
        if _pending:
            return
        # shortcut: a restart inside the gap drops the message it was holding,
        # store it in the database if that ever hides something
        timer = Timer(max(0, _next - time.monotonic()), _send)
        timer.daemon = True
        timer.start()
        _pending = True


def _send():
    global _next, _pending
    import httpx

    with _lock:
        # before the counts are read, so one filed from here on is not missed
        _pending = False
        _next = time.monotonic() + _GAP
    try:
        with closing(db.connect()) as con:
            n = waiting(con)
        names = {"requests_pending": "delete request", "reports_open": "report",
                 "origin_flags_open": "origin flag"}
        parts = [f"{n[k]} {name}{'' if n[k] == 1 else 's'}" for k, name in names.items() if n[k]]
        if not parts:
            return  # already answered
        text = f"Namba: {', '.join(parts)} waiting\nhttps://{og_image.HOST}/admin/"
        # Discord's word for it is `content`; Slack and most others take `text`
        host = urlsplit(WEBHOOK).hostname or ""
        key = "content" if host in ("discord.com", "discordapp.com") else "text"
        httpx.post(WEBHOOK, json={key: text}, timeout=10).raise_for_status()
    except Exception as e:
        # type and status only: httpx puts the URL in its messages
        status = getattr(getattr(e, "response", None), "status_code", "")
        logging.error("Could not notify the operator: %s %s", type(e).__name__, status)
