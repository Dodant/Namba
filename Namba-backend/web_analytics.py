"""First-party page views. Store coarse dimensions and a scoped visitor hash."""
import gzip
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import maxminddb
from pydantic import Field

import db
import events
from store import LIVE, Text


class View(Text):
    path: str = Field(max_length=512)
    source: str = Field(default="", max_length=253)
    touch_mac: bool = False


@lru_cache(maxsize=1)
def _reader():
    with gzip.open(Path(__file__).with_name("dbip-country-lite.mmdb.gz"), "rb") as data:
        return maxminddb.open_database(data, mode=maxminddb.MODE_FD)


def country(ip):
    try:
        record = _reader().get(ip) or {}
        return record.get("country", {}).get("iso_code", "Unknown")
    except (ValueError, OSError, maxminddb.InvalidDatabaseError):
        return "Unknown"


def environment(ua, touch_mac):
    ua = ua.lower()
    tablet = "ipad" in ua or ("macintosh" in ua and touch_mac)
    if tablet:
        os_name = "iPadOS"
    elif "iphone" in ua or "ipod" in ua:
        os_name = "iOS"
    else:
        os_name = next((name for token, name in (
            ("android", "Android"), ("windows", "Windows"), ("cros", "ChromeOS"),
            ("macintosh", "macOS"), ("linux", "Linux")) if token in ua), "Unknown")

    if tablet or "tablet" in ua or ("android" in ua and "mobile" not in ua):
        device = "Tablet"
    elif "mobile" in ua or os_name in ("Android", "iOS"):
        device = "Mobile"
    elif os_name != "Unknown":
        device = "Desktop"
    else:
        device = "Unknown"

    browser = next((name for token, name in (
        ("kakaotalk", "KakaoTalk"), ("naver(", "NAVER"), ("whale/", "Whale"),
        ("samsungbrowser/", "Samsung Internet"), ("edg/", "Edge"), ("edga/", "Edge"),
        ("edgios/", "Edge"), ("opr/", "Opera"), ("firefox/", "Firefox"),
        ("fxios/", "Firefox"), ("; wv)", "Android WebView"), ("crios/", "Chrome"),
        ("chrome/", "Chrome"), ("safari/", "Safari")) if token in ua), "Unknown")
    return device, browser, os_name


def page(path):
    if path in ("/", "/search", "/new", "/guide", "/contributors", "/heatmap",
                "/origins", "/origins/new"):
        return path
    if re.fullmatch(r"/(?:p|origins)/[0-9]{1,19}(?:/edit|/translate)?", path):
        return path
    if re.fullmatch(r"/n/-?[0-9]{1,20}", path):
        return path
    if re.fullmatch(r"/[nact]/[^/?#]+", path):
        return "/" + path[1] + "/*"
    return None


def record(con, request, view, who):
    route = page(view.path)
    ua = request.headers.get("user-agent", "")[:512]
    if not route or not ua or re.search(r"bot|spider|crawl|headless|preview|slurp", ua, re.I):
        return
    source = view.source.lower()
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}", source) or source == request.url.hostname:
        source = "Direct"
    identity = who["client_hash"] or (who["ip_hash"] + who["ua_hash"])
    visitor = events._hash("analytics:" + identity)
    dims = environment(ua, view.touch_mac)
    region = country(request.client.host) if request.client else "Unknown"
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=60)).date().isoformat()
    at = now.isoformat(timespec="seconds")
    entry = re.fullmatch(r"/p/([1-9][0-9]{0,18})", route)
    count = None
    with con:
        # Acquire the SQLite write lock before testing for repeat visits.
        con.execute("DELETE FROM web_views WHERE at < ?", (cutoff,))
        if entry:
            since = (now - timedelta(seconds=db.ENTRY_VIEW_GAP)).isoformat(timespec="seconds")
            post_id = entry[1]
            row = con.execute("SELECT views, created_at FROM posts WHERE id=? AND status=?",
                              (post_id, LIVE)).fetchone()
            if row:
                count = row["views"]
                if not con.execute("""SELECT 1 FROM web_views
                                      WHERE page=? AND visitor=? AND at>? AND at>=? LIMIT 1""",
                                   (route, visitor, since, row["created_at"])).fetchone():
                    con.execute("UPDATE posts SET views=views+1 WHERE id=?", (post_id,))
                    count += 1
        con.execute("""INSERT INTO web_views(at, visitor, page, source, country, device, browser, os)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (at, visitor, route, source, region, *dims))
    return count


def _summary(con, start, end, daily=False):
    # Split sessions at 30 minutes of inactivity. Windows are independent.
    group = "substr(at,1,10)" if daily else "''"
    return [dict(r) for r in con.execute(f"""
        WITH gaps AS (
            SELECT visitor, at, id, strftime('%s', at) - lag(strftime('%s', at)) OVER
                (PARTITION BY visitor ORDER BY at,id) AS gap
            FROM web_views WHERE at >= ? AND at < ?
        ), sessions AS (
            SELECT *, sum(CASE WHEN gap >= 1800 THEN 1 ELSE 0 END) OVER
                (PARTITION BY visitor ORDER BY at,id) AS session FROM gaps
        ), visits AS (
            SELECT {group} AS day, visitor, session, count(*) AS n
            FROM sessions GROUP BY day, visitor, session
        )
        SELECT day, count(DISTINCT visitor) AS visitors, sum(n) AS views,
               round(100.0 * sum(n=1) / count(*), 1) AS bounce
        FROM visits GROUP BY day ORDER BY day
        """, (start, end))]


def report(con, days, by="visitors"):
    now = datetime.now(timezone.utc)
    end = now.date() + timedelta(days=1)
    start = end - timedelta(days=days)
    previous = start - timedelta(days=days)
    empty = {"visitors": 0, "views": 0, "bounce": None}
    daily = {r["day"]: r for r in _summary(con, start.isoformat(), end.isoformat(), True)}
    trend = []
    for i in range(days):
        day = (start + timedelta(days=i)).isoformat()
        trend.append({"day": day, **daily.get(day, empty)})
    ranking = "views DESC, visitors DESC" if by == "views" else "visitors DESC, views DESC"
    groups = {}
    for field in ("country", "device", "browser", "os", "page", "source"):
        groups[field] = [dict(r) for r in con.execute(f"""
            SELECT {field} AS label, count(DISTINCT visitor) AS visitors, count(*) AS views
            FROM web_views WHERE at >= ? AND at < ? GROUP BY {field}
            ORDER BY {ranking}, label LIMIT 100
            """, (start.isoformat(), end.isoformat()))]
    return {
        "current": (_summary(con, start.isoformat(), end.isoformat()) or [empty])[0],
        "previous": (_summary(con, previous.isoformat(), start.isoformat()) or [empty])[0],
        "active": con.execute("SELECT count(DISTINCT visitor) FROM web_views WHERE at >= ?",
                              ((now - timedelta(minutes=5)).isoformat(timespec="seconds"),)).fetchone()[0],
        "trend": trend, "groups": groups,
    }
