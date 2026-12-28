"""Self-check: python test_namba.py   (no pytest, no fixtures)"""
import html
import io
import json
import math
import os
import re
import string
import struct
import tempfile
import time
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree

_tmp = tempfile.mkdtemp()
os.environ["NAMBA_DB"] = os.path.join(_tmp, "test.db")
os.environ["NAMBA_UPLOADS"] = os.path.join(_tmp, "uploads")
os.environ.pop("NAMBA_WEBHOOK_URL", None)  # the suite files reports; nobody is to hear of them
# A stand-in for the built front end. The real dist/ is a build artefact and is
# not in the repo, and what is being tested is the injection, not Vite's output.
os.environ["NAMBA_DIST"] = os.path.join(_tmp, "dist")
os.makedirs(os.path.join(_tmp, "dist", "assets"))
with open(os.path.join(_tmp, "dist", "index.html"), "w") as _fh:
    _fh.write(
        '<!doctype html>\n<html><head><title>Namba — a wiki of numbers</title>\n'
        '<meta name="description" content="Every number means something." />\n'
        "</head><body><div id=\"root\"></div></body></html>"
    )
with open(os.path.join(_tmp, "dist", "assets", "app.js"), "w") as _fh:
    _fh.write("console.log(1)")

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient as _TestClient  # noqa: E402

import admin  # noqa: E402
import admin_api  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
import events  # noqa: E402
import main  # noqa: E402
import notify  # noqa: E402
import numfmt  # noqa: E402
import og_image  # noqa: E402
import seo  # noqa: E402
import seo_locale  # noqa: E402
import sqlite3  # noqa: E402
import store  # noqa: E402
from numfmt import (  # noqa: E402
    FORMATS, bucket_of, date_key, grouped_value, is_abbr, parse_number,
)

# The write limiter counts per IP, and the whole suite is one IP making a
# hundred writes in a second. Lift it here rather than thin it out in main.py,
# where it is the only thing between an open wiki and a script.
main.WRITE_LIMIT = 10_000


class TestClient(_TestClient):
    """The browser draws a nickname before its first public write.

    Most tests care about the write they name rather than repeating that UI
    precondition in every fixture, so this client stands in for the browser.
    Tests of the raw API use ``_TestClient`` directly.
    """

    def request(self, method, url, **kwargs):
        verb, path = method.upper(), str(url).split("?", 1)[0]
        body_named = (
            (verb == "POST" and path == "/api/posts")
            or (verb == "PATCH" and re.fullmatch(r"/api/posts/\d+", path))
            or (verb == "PUT" and re.fullmatch(r"/api/posts/\d+/translations", path))
            or (verb == "POST" and re.fullmatch(
                r"/api/posts/\d+/(?:comments|delete-request|links)", path))
            or (verb == "POST" and re.fullmatch(
                r"/api/posts/\d+/revisions/\d+/restore", path))
        )
        if body_named:
            payload = kwargs.get("json")
            kwargs["json"] = ({"author": "test-nickname"} if payload is None
                              else {"author": "test-nickname", **payload})
        query_named = verb == "DELETE" and (
            re.fullmatch(r"/api/posts/\d+/translations/\d+", path)
            or re.fullmatch(r"/api/posts/\d+/links/\d+", path)
        )
        if query_named:
            kwargs["params"] = {"author": "test-nickname", **(kwargs.get("params") or {})}
        return super().request(method, url, **kwargs)


def test_origins():
    """An Origins entry is one link between two names, and everything else
    about the tab follows from that: chains are never stored, a loop is
    refused by whichever write would close it, and hiding is the whole of
    moderation here as it is for an entry.
    """
    c = _TestClient(main.app)

    def file(name, origin, **more):
        return c.post("/api/origins", json={
            "name": name, "origin": origin, "body": "a story", "author": "ada", **more})

    def live():
        return [o for o in c.get("/api/origins").json() if o["name"].startswith("og-")]

    before = len(_events())
    # decomposed Hangul in, composed out: one name is one spelling
    a = file("  og-Java ", "og-\u110c\u1161\u1107\u1161", name_note=" language ",
             origin_note="  ", lang="")
    assert a.status_code == 201, a.text
    a = a.json()
    assert (a["name"], a["origin"]) == ("og-Java", "og-\uc790\ubc14"), a
    assert (a["name_note"], a["origin_note"], a["lang"]) == ("language", None, None), a
    assert "status" not in a, "the public shape does not say what an operator decided"
    b = file("og-JavaScript", "og-Java", lang="English").json()
    assert [o["id"] for o in live()] == [a["id"], b["id"]], live()

    made = [e for e in _events() if e["target_type"] == "origin"
            and e["target_id"] in (a["id"], b["id"])]
    assert [(e["action"], e["actor"], e["admin_id"]) for e in made] == \
        [("ORIGIN", "ada", None)] * 2, made
    c.get("/api/origins")
    assert len(_events()) == before + 2, "a read reached the table"

    # the same pair again is the story told twice, not a refusal
    assert file("og-JavaScript", "og-Java", lang="\ud55c\uad6d\uc5b4").status_code == 201

    # a loop is refused however long it is and however it is cased
    for name, origin in (("og-java", "OG-JAVASCRIPT"),
                         ("og-\uc790\ubc14", "og-javascript")):
        r = file(name, origin)
        assert r.status_code == 422 and "again" in r.text, (name, origin, r.text)
    # a name from its own spelling is two things with one name, not a loop,
    # and it closes none for the links around it
    twin = file("og-Nike", "OG-NIKE", name_note="company", origin_note="goddess")
    assert twin.status_code == 201, twin.text
    assert file("og-Swoosh", "og-nike").status_code == 201
    assert file("og-nike", "og-swoosh").status_code == 422
    # ...and so is everything a model refuses
    for bad in ({"name": "   "}, {"name": "x" * 41},
                {"body": "x" * 601}, {"author": "anonymous"}, {"name_note": "x" * 61}):
        r = c.post("/api/origins", json={"name": "og-n", "origin": "og-o",
                                         "body": "b", "author": "ada", **bad})
        assert r.status_code == 422, (bad, r.status_code)
    # a like is a counter on the link, floored at zero, and a missing link is 404
    assert c.post(f"/api/origins/{a['id']}/like").json() == {"likes": 1}
    assert [o["likes"] for o in c.get("/api/origins").json() if o["id"] == a["id"]] == [1]
    assert c.delete(f"/api/origins/{a['id']}/like").json() == {"likes": 0}
    assert c.delete(f"/api/origins/{a['id']}/like").json() == {"likes": 0}
    assert c.post("/api/origins/999999/like").status_code == 404

    # an edit rewrites the words and never the names; the first writer keeps
    # the byline, and what was replaced is kept rather than lost
    r = c.patch(f"/api/origins/{a['id']}", json={
        "body": "retold", "name_note": "a language", "author": "grace",
        "name": "og-Other"})
    assert r.status_code == 200, r.text
    e = r.json()
    assert (e["body"], e["name_note"], e["author"], e["edited_by"], e["name"]) == (
        "retold", "a language", "ada", "grace", a["name"]), e
    # the history beside the form, and a restore that is itself undoable
    revs = c.get(f"/api/origins/{a['id']}/revisions").json()
    assert [(v["body"], v["written_by"]) for v in revs] == [("a story", "ada")], revs
    r = c.post(f"/api/origins/{a['id']}/revisions/{revs[0]['id']}/restore",
               json={"author": "hopper"})
    assert r.status_code == 200, r.text
    assert (r.json()["body"], r.json()["name_note"], r.json()["edited_by"]) == (
        "a story", "language", "hopper"), r.json()
    revs = c.get(f"/api/origins/{a['id']}/revisions").json()
    assert [(v["body"], v["written_by"]) for v in revs] == [
        ("retold", "grace"), ("a story", "ada")], revs
    assert c.post(f"/api/origins/{b['id']}/revisions/{revs[0]['id']}/restore",
                  json={"author": "hopper"}).status_code == 404, "another link's version"
    assert c.get("/api/origins/999999/revisions").status_code == 404
    assert c.patch("/api/origins/999999", json={"author": "grace"}).status_code == 404
    assert c.patch(f"/api/origins/{a['id']}", json={"body": "x"}).status_code == 422

    # beside the link: a comment, and the two flags an operator reads
    said = c.post(f"/api/origins/{a['id']}/comments", json={"body": "nice", "author": "ada"})
    assert said.status_code == 201 and [x["body"] for x in said.json()] == ["nice"], said.text
    assert c.get(f"/api/origins/{a['id']}/comments").json() == said.json()
    assert c.post("/api/origins/999999/comments",
                  json={"body": "x", "author": "ada"}).status_code == 404
    flag = lambda: c.post(f"/api/origins/{a['id']}/report",
                          json={"reason": "SPAM", "detail": "an advert"})
    assert flag().status_code == 201
    assert flag().status_code == 409, "one open report per reader"
    gone = c.post(f"/api/origins/{a['id']}/delete-request",
                  json={"reason": "OTHER", "detail": "mine", "author": "ada"})
    assert gone.status_code == 201, gone.text  # a different kind, so not the 409
    assert c.post(f"/api/origins/{a['id']}/delete-request",
                  json={"reason": "OTHER", "author": "ada"}).status_code == 409
    assert c.post(f"/api/origins/{a['id']}/report",
                  json={"reason": "NOT-A-REASON"}).status_code == 422

    # a picture of either name is one of this wiki's uploads and nothing else;
    # an edit that replaces one keeps the old path, where the sweep can see it
    pic = c.post("/api/origins", json={
        "name": "og-pic", "origin": "og-src2", "author": "ada",
        "name_image": "/uploads/og-a.png", "origin_image": "/uploads/og-b.png"})
    assert pic.status_code == 201 and pic.json()["origin_image"] == "/uploads/og-b.png", pic.text
    assert c.post("/api/origins", json={
        "name": "og-pic2", "origin": "og-src3", "author": "ada",
        "name_image": "https://example.com/x.png"}).status_code == 422
    r = c.patch(f"/api/origins/{pic.json()['id']}", json={
        "author": "grace", "name_image": "/uploads/og-c.png", "origin_image": None})
    assert (r.json()["name_image"], r.json()["origin_image"]) == ("/uploads/og-c.png", None), r.text
    # an edit carries what it changes: a field it leaves out stays as it was
    r = c.patch(f"/api/origins/{pic.json()['id']}", json={"author": "grace", "body": "said"})
    assert (r.json()["name_image"], r.json()["body"]) == ("/uploads/og-c.png", "said"), r.text
    import gc_uploads
    con = db.connect()
    assert {"og-a.png", "og-b.png", "og-c.png"} <= gc_uploads.referenced(con)
    con.close()

    # the story is optional: a link with none, or only spaces, is still a link
    for more in ({}, {"body": "  "}):
        r = c.post("/api/origins", json={"name": "og-bare", "origin": "og-src",
                                         "author": "ada", **more})
        assert r.status_code == 201 and r.json()["body"] == "", r.text
    r = c.post("/api/origins", headers={"sec-fetch-site": "cross-site"}, json={
        "name": "og-n", "origin": "og-o", "body": "b", "author": "ada"})
    assert r.status_code == 403, r.status_code

    # the operator's half: a login, the hidden rows, and the hide itself
    assert c.get("/api/admin/origins").status_code == 401
    assert c.post(f"/api/admin/origins/{b['id']}/status",
                  json={"status": "HIDDEN"}).status_code == 401
    assert c.get(f"/api/admin/origins/{a['id']}/flags").status_code == 401
    assert c.post(f"/api/admin/origins/{a['id']}/flags/close",
                  json={"status": "RESOLVED"}).status_code == 401
    op = _operator(TestClient(main.app))
    # the flags reach the operator's page, and closing them leaves the link
    rows = op.get("/api/admin/origins").json()["rows"]
    assert rows[0]["id"] == a["id"] and rows[0]["flags"] == 2, rows[0]
    flags = op.get(f"/api/admin/origins/{a['id']}/flags").json()
    assert {(f["kind"], f["reason"], f["detail"]) for f in flags} == {
        ("report", "SPAM", "an advert"), ("remove", "OTHER", "mine")}, flags
    closed = op.post(f"/api/admin/origins/{a['id']}/flags/close",
                     json={"status": "RESOLVED", "note": "read"})
    assert closed.status_code == 200 and closed.json()["closed"] == 2, closed.text
    assert op.post(f"/api/admin/origins/{a['id']}/flags/close",
                   json={"status": "RESOLVED"}).status_code == 404
    assert a["id"] in [o["id"] for o in live()]
    assert flag().status_code == 201, "a closed report does not hold the next one"

    # the operator's rename: the one write that retypes a link's two names
    bare = [o for o in live() if o["name"] == "og-bare"][0]
    names = f"/api/admin/origins/{bare['id']}/names"
    assert c.post(names, json={"name": "x", "origin": "y"}).status_code == 401
    r = op.post(names, json={"name": "og-Bare", "origin": "og-source", "note": "typo"})
    assert r.status_code == 200, r.text
    now_ = [o for o in live() if o["id"] == bare["id"]][0]
    assert (now_["name"], now_["origin"], now_["author"]) == ("og-Bare", "og-source", "ada"), now_
    assert now_["edited_by"].startswith("operator "), now_
    audit = _events(action="ORIGIN_RENAME", target_id=bare["id"])
    assert len(audit) == 1 and audit[0]["admin_id"] and "og-src" in audit[0]["meta"], audit
    assert op.post(names, json={"name": "og-Bare", "origin": "og-source"}).status_code == 409
    # a loop is refused here too, and its own old names are not what closes it
    assert op.post(names, json={"name": "og-source", "origin": "OG-BARE"}).status_code == 200
    assert op.post(names, json={"name": b["origin"], "origin": b["name"]}).status_code == 409
    for bad in ({"name": "  ", "origin": "y"}, {"name": "x" * 41, "origin": "y"}):
        assert op.post(names, json=bad).status_code == 422, bad
    assert op.post("/api/admin/origins/999999/names",
                   json={"name": "x", "origin": "y"}).status_code == 404

    hid = op.post(f"/api/admin/origins/{b['id']}/status",
                  json={"status": "HIDDEN", "note": "spam"})
    assert hid.status_code == 200 and hid.json()["was"] == "ACTIVE", hid.text
    assert b["id"] not in [o["id"] for o in live()], "a hidden link is still public"
    # and not only off the list: every route that takes its id has lost it
    for verb, path, body in (
            ("PATCH", "", {"author": "x", "body": "y"}), ("GET", "/revisions", None),
            ("POST", "/revisions/1/restore", {"author": "x"}), ("GET", "/comments", None),
            ("POST", "/comments", {"author": "x", "body": "y"}), ("POST", "/like", None),
            ("DELETE", "/like", None), ("POST", "/report", {"reason": "SPAM"}),
            ("POST", "/delete-request", {"reason": "OTHER", "author": "x"})):
        r = c.request(verb, f"/api/origins/{b['id']}{path}", json=body)
        assert r.status_code == 404, (verb, path, r.status_code)
    rows = op.get("/api/admin/origins", params={"q": "og-JavaScript"}).json()
    assert {r["id"]: r["status"] for r in rows["rows"]}[b["id"]] == "HIDDEN", rows
    only = op.get("/api/admin/origins", params={"status": "HIDDEN"}).json()["rows"]
    assert only and all(r["status"] == "HIDDEN" for r in only), only
    audit = _events(action="ORIGIN_HIDE", target_id=b["id"])
    assert len(audit) == 1 and audit[0]["admin_id"] and "spam" in audit[0]["meta"], audit
    again = op.post(f"/api/admin/origins/{b['id']}/status", json={"status": "HIDDEN"})
    assert again.status_code == 409, again.status_code
    assert op.post("/api/admin/origins/999999/status",
                   json={"status": "HIDDEN"}).status_code == 404
    assert op.post(f"/api/admin/origins/{b['id']}/status",
                   json={"status": "GONE"}).status_code == 422
    # DELETED is the third state and moves like the other two
    move = lambda oid, to: op.post(f"/api/admin/origins/{oid}/status", json={"status": to})
    assert move(a["id"], "ACTIVE").status_code == 409
    assert move(b["id"], "DELETED").json()["was"] == "HIDDEN"
    assert len(_events(action="ORIGIN_DELETE", target_id=b["id"])) == 1
    assert move(b["id"], "DELETED").status_code == 409
    assert move(b["id"], "HIDDEN").json()["was"] == "DELETED"
    assert move(pic.json()["id"], "DELETED").status_code == 200
    assert pic.json()["id"] not in [o["id"] for o in live()]
    assert move(pic.json()["id"], "ACTIVE").json()["was"] == "DELETED"

    # a hidden link holds no place in a chain, so the other half of its loop
    # can be filed -- and then it is the restore that is refused
    con = db.connect()
    with con:  # the Korean retelling of the same link, out of the way
        con.execute("UPDATE origins SET status = 'HIDDEN' WHERE name = 'og-JavaScript'")
    con.close()
    back = file("og-\uc790\ubc14", "og-JavaScript")
    assert back.status_code == 201, back.text
    shut = op.post(f"/api/admin/origins/{b['id']}/status", json={"status": "ACTIVE"})
    assert shut.status_code == 409 and "loop" in shut.text, shut.text
    op.post(f"/api/admin/origins/{back.json()['id']}/status", json={"status": "HIDDEN"})
    assert op.post(f"/api/admin/origins/{b['id']}/status",
                   json={"status": "ACTIVE"}).status_code == 200
    assert b["id"] in [o["id"] for o in live()]

    # the one hard delete, from a shell
    assert admin.purge_origin(a["id"]) == ("og-Java", "og-\uc790\ubc14")
    assert a["id"] not in [o["id"] for o in live()]
    con = db.connect()
    assert not con.execute("SELECT 1 FROM origin_revisions WHERE origin_id = ?",
                           (a["id"],)).fetchone(), "a purge left what an edit replaced"
    for table in ("origin_comments", "origin_flags"):
        assert not con.execute(f"SELECT 1 FROM {table} WHERE origin_id = ?",
                               (a["id"],)).fetchone(), f"a purge left {table}"
    con.close()
    try:
        admin.purge_origin(a["id"])
        raise AssertionError("purged a link that was already gone")
    except LookupError:
        pass
    # and its pictures, the two it has and the ones its edits replaced
    os.makedirs(db.UPLOAD_DIR, exist_ok=True)
    pics = [os.path.join(db.UPLOAD_DIR, n) for n in ("og-a.png", "og-b.png", "og-c.png")]
    for path in pics:
        open(path, "wb").close()
    admin.purge_origin(pic.json()["id"])
    assert not [p for p in pics if os.path.exists(p)], "a purge left a link's pictures"


def test_a_revision_says_what_it_said():
    """Two versions under one title are the same row twice unless the history
    carries what each said: the start of its body, and whether it had a
    picture. That is what a Restore is chosen by."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={
        "value": "4711", "title": "A cologne", "body": "first " + "x" * 300,
        "image": "/uploads/rev-a.png"}).json()
    c.patch(f"/api/posts/{p['id']}", json={"body": "second", "image": None,
                                            "author": "hesse"})
    c.patch(f"/api/posts/{p['id']}", json={"body": "third", "author": "hesse"})
    revs = c.get(f"/api/posts/{p['id']}/revisions").json()
    assert [(r["body"][:6], r["image"]) for r in revs] == [
        ("second", False), ("first ", True)], revs
    assert len(revs[1]["body"]) == main.BLURB, "the excerpt is capped"


def test_parse():
    cases = {
        "42": ("INTEGER", 42.0),
        "299792458": ("INTEGER", 299792458.0),
        "3.14": ("DECIMAL", 3.14),
        "42.195": ("DECIMAL", 42.195),
        "273.15": ("DECIMAL", 273.15),
        "10:04PM": ("TIME", 22 * 60 + 4),      # 22:04
        "12:07AM": ("TIME", 7),                # just past midnight
        "02:17AM": ("TIME", 137),
        "09:41": ("TIME", 581),
        "11:11": ("TIME", 671),
        "1:29:300": ("MIXED", None),           # Heinrich's law, not a clock
        "11/22/63": ("MIXED", None),
        "3.15.20": ("MIXED", None),            # two dots
        "80/20": ("MIXED", None),
        "40-40": ("MIXED", None),
        # and a date is not guessed at either, for the same reason: 12-25 is
        # Christmas and 80-20 is a ratio, and nothing in either string says
        # which. CALENDAR is reached by picking it, the way TIME is on 1:29:300
        "12-25": ("MIXED", None),
        "02-29": ("MIXED", None),
        "9¾": ("MIXED", None),
        "24/7": ("MIXED", None),
        "25:99": ("MIXED", None),              # colon, but no such time
        "": ("MIXED", None),
        # letters are the last kind, and the punctuation an abbreviation
        # carries inside it comes with them
        "UFO": ("ABBR", None),
        "ufo": ("ABBR", None),                 # the case is settled on write
        "CSI": ("ABBR", None),
        "R&D": ("ABBR", None),
        "Ph.D": ("ABBR", None),
        "X-ray": ("ABBR", None),
        "I/O": ("ABBR", None),                 # a slash is punctuation too
        "TL;DR": ("ABBR", None),               # and so is a semicolon
        "3M": ("MIXED", None),                 # a digit in it, so not a word
        "G7": ("MIXED", None),
        "유에프오": ("MIXED", None),              # another alphabet is not this one
        "УФО": ("MIXED", None),
    }
    for raw, want in cases.items():
        got = parse_number(raw)
        assert got == want, f"parse_number({raw!r}) = {got}, want {want}"

    # What may be *filed* as one, which is the looser question: parse_number
    # only ever guesses, and a poster picking ABBR is otherwise taken at their
    # word. Digits pass here and not above -- MP3 and Y2K are abbreviations
    # nothing can guess at -- but the alphabet is not negotiable.
    for ok in ("UFO", "ufo", "CSI", "R&D", "Ph.D", "X-ray", "I/O", "N/A", "km/h",
               "TL;DR", "MP3", "Y2K", "COVID-19", "3M", " UFO "):
        assert is_abbr(ok), ok
    for no in ("유에프오", "УФО", "宇宙", "café", "Ünicode", "42", "9.5", "9¾",
               "", "   ", "-", "...", "UF O", "UFO!"):
        assert not is_abbr(no), no

    # And what may be filed as a date, the other claim about what a value is.
    # The
    # key is the check: a value this cannot read is not a date, and the month
    # has to come back out of it for the band. Padding is part of the spelling
    # -- `1-5` is refused rather than folded to `01-05`, because nothing here
    # would keep the difference and one day must have one address (ADR-0005).
    for raw, want in {"01-01": 101.0, "04-01": 401.0, "12-25": 1225.0,
                      "02-29": 229.0, "12-31": 1231.0}.items():
        assert date_key(raw) == want, (raw, date_key(raw))
    assert date_key(" 12-25 ") == 1225.0, "stripped like every other value"
    # A digit that is not ASCII is another spelling of the same day, and the
    # front end cannot read one at all -- so these are refused here too, or
    # Christmas has three addresses and two of them render as raw characters.
    for no in ("1-5", "01-5", "1-05", "2026-12-25", "12-32", "02-30", "04-31",
               "13-01", "00-01", "12-00", "12/25", "12-25x", "", "   ", None,
               "١٢-٢٥", "１２-２５", "1２-25"):
        assert date_key(no) is None, no

    # INTEGER and DECIMAL are the claim that the value reads as a number, and
    # `resolve_format` is where the claim is checked rather than believed --
    # the sort key it settles off the value is load-bearing twice. Without one
    # an Integer entry is in no band on the index and is drawn nowhere at all;
    # with a non-finite one it cannot be serialized, and SQLite keeps NaN as
    # NULL (the first case again) and Inf as Inf, which json.dumps refuses --
    # so one such row 500s every list endpoint until an operator finds it.
    for no in ("9 3/4", "11/22/63", "UFO", "12-25", "nan", "NaN", "inf",
               "-inf", "Infinity", "0x1f"):
        for fmt in ("INTEGER", "DECIMAL"):
            try:
                store.resolve_format(no, fmt)
            except Exception as e:
                assert getattr(e, "status_code", None) == 422, (no, fmt, e)
            else:
                raise AssertionError(f"{no!r} was filed as {fmt}")
    # ...and what an explicit pick is still *for*: a number `parse_number`
    # would have filed elsewhere. It guesses neither a minus sign nor an
    # exponent, and both are numbers -- so the check is float(), not a stricter
    # regex, and bucket_of already takes the magnitude of a negative.
    for yes, key in (("-42", -42.0), ("1e5", 100000.0), ("42", 42.0),
                     ("3.14", 3.14), ("0", 0.0),
                     # float() reads a Python underscore and a non-ASCII
                     # numeral, and both stay -- two spellings of a number are
                     # two entries sharing a sort key, which is the rule for
                     # the four that read digits (ADR-0005). Only CALENDAR
                     # promised the opposite, and only its regex says [0-9].
                     ("1_000", 1000.0), ("٤٢", 42.0)):
        for fmt in ("INTEGER", "DECIMAL"):
            assert store.resolve_format(yes, fmt) == (yes, fmt, key), (yes, fmt)
    # TIME is the one still taken at its word: nothing bands or serializes on
    # its key, so an explicit one on a value that is not a clock files with
    # none, and MIXED is the remainder and claims nothing at all.
    assert store.resolve_format("1:29:300", "TIME") == ("1:29:300", "TIME", None)
    assert store.resolve_format("9 3/4", "MIXED") == ("9 3/4", "MIXED", None)
    # The check is on the settled format and not on the disagreement, because
    # `parse_number` hands back float()'s answer too and float("9" * 309) is
    # `inf` rather than a ValueError -- so the path where the poster and the
    # parser agree could settle a key the other one is refused for. Nothing
    # but the 32-character cap on `value` stands between that and the outage,
    # and a cap is not where this rule should live.
    assert not math.isfinite(float("9" * 309)), "float() started raising"
    for given in (None, "INTEGER"):
        try:
            store.resolve_format("9" * 400, given)
        except Exception as e:
            assert getattr(e, "status_code", None) == 422, (given, e)
        else:
            raise AssertionError(f"an overflowing value was filed, given={given!r}")


def test_the_two_apps_still_agree():
    """The hand-copied lists in `../Namba-frontend/src/` match these ones.

    The root CLAUDE.md calls these "kept in sync by hand" and says change one,
    change the other -- and until this test there was nothing checking that
    anybody had. The 422 the API answers only catches drift in one direction:
    a front end offering a reason the backend does not know fails loudly, while
    a backend that grows one the front end never lists just quietly drops a
    choice off a menu. Nobody sees an error; the option is simply not there.

    Parsed out of the TypeScript with a regex rather than by generating either
    side from the other. Codegen is what this repo declined -- being one repo so
    the pair can move in one commit *is* the design -- so the job here is to
    notice, not to enforce a source of truth.

    Missing file is a failure, not a skip: the two apps living in one checkout
    is the premise, and a check that quietly passes when it cannot look is the
    kind of test that is worse than none.
    """
    def read(name):
        path = os.path.join(db.DIR, os.pardir, "Namba-frontend", "src", name)
        assert os.path.isfile(path), f"the other half of the repo is not at {path}"
        return open(path, encoding="utf-8").read()

    src, fmt_src = read("api.ts"), read("format.ts")

    def listed(name):
        """One `export const NAME = [...]` as Python.

        Every literal in these lists -- 'SPAM', 1, 24 * 7, null -- happens to be
        valid Python once null is None, so one reader does all eight rather than
        a parser per shape. eval with no builtins, over a file in this repo.
        """
        m = re.search(rf"export const {name}\b[^=]*=\s*\[(.*?)\]", src, re.S)
        assert m, f"{name} is not in api.ts at all"
        # `...'ABC'` is JavaScript spread and `*'ABC'` is Python unpacking, and
        # over a string they mean the same thing, so ABBR_BUCKETS reads with the
        # same eval as the other eight. None of these lists contains an
        # ellipsis in a literal, which is the only thing this would eat.
        body = (m.group(1).replace("null", "None").replace("...", "*")
                .strip().rstrip(","))
        return tuple(eval(f"[{body}]", {"__builtins__": {}}))  # noqa: S307

    def number(name):
        m = re.search(rf"export const {name}\b[^=]*=\s*(\d+)", src)
        assert m, f"{name} is not in api.ts at all"
        return int(m.group(1))

    # the six formats -- a format is a parser branch, it decides which of the
    # sections a value is read in, and both sides have to agree on the word
    assert listed("FORMATS") == FORMATS, listed("FORMATS")
    # the five vocabularies the TEXT columns may hold, plus what the panel offers
    for name in ("DELETE_REASONS", "REPORT_REASONS", "POST_STATUSES",
                 "REQUEST_STATUSES", "REPORT_STATUSES", "BLOCK_TYPES",
                 "BLOCK_HOURS"):
        assert listed(name) == getattr(db, name), (name, listed(name))
    # the two tag limits
    assert number("TAG_MAX") == main.TAG_MAX
    assert number("TAGS_PER_POST") == main.TAGS_PER_POST

    # every reason on either side has words on it, or the picker shows a bare
    # SCREAMING_CASE token to a reader
    labels = set(re.findall(r"^  (\w+): '", src, re.M))
    for reason in set(db.DELETE_REASONS) | set(db.REPORT_REASONS):
        assert reason in labels, f"REASON_LABEL has nothing to say about {reason}"

    # The bands an index is cut into. Not a vocabulary either side stores, which
    # is why it was not in the table: `bucket_of` computes the label and the two
    # lists over there are what Home.tsx renders, one band per member, each
    # filtered by `n.bucket === b`. So a label this function can return and that
    # list does not carry is not a missing menu item -- it is entries that are
    # on the wiki and on no page. The other direction is a heading with nothing
    # under it, which is why this compares sets rather than one inclusion.
    #
    # The band's *words* need no check: `m.buckets` is keyed by `typeof
    # BUCKETS[number]`, so a label with no prose does not compile.
    integers = {bucket_of(k) for k in
                (0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000, 10 ** 9, -42)}
    assert integers == set(listed("BUCKETS")), (integers, listed("BUCKETS"))
    abbrs = {bucket_of(None, "ABBR", c) for c in
             string.ascii_uppercase + string.ascii_lowercase + string.digits}
    assert abbrs == set(listed("ABBR_BUCKETS")), (abbrs, listed("ABBR_BUCKETS"))
    months = {bucket_of(date_key(f"{m:02d}-01"), "CALENDAR") for m in range(1, 13)}
    assert months == set(listed("MONTH_BUCKETS")), (months, listed("MONTH_BUCKETS"))
    # and only those three formats band at all, or a list would render one band
    # per row -- TIME sorts by minutes past midnight, where a magnitude means
    # nothing, and Decimal and Mixed sort by string and read as one list
    for fmt in ("TIME", "DECIMAL", "MIXED"):
        assert bucket_of(100, fmt) is None, fmt
    assert bucket_of(None, "ABBR", "...") is None, "no letter and no digit, no band"
    assert bucket_of(None, "ABBR", ".NET") == "N", "a band comes off the first letter"

    # Which format is which section. `SECTION_FORMATS` is the one map on this
    # side and `OF_FORMAT` is its copy over there, read the other way round --
    # and this pair is worth more than a menu item, because the form asks it
    # what to disable and which format to drop: a seventh format in a new
    # section that only this side knows about leaves the edit menu offering a
    # move Save answers 422 to, and nothing errors until somebody presses it.
    m = re.search(r"const OF_FORMAT\b[^=]*=\s*\{(.*?)\}", src, re.S)
    assert m, "OF_FORMAT is not in api.ts at all"
    theirs = dict(re.findall(r"(\w+)\s*:\s*'([^']+)'", m.group(1)))
    assert theirs == {f: s for s, f in store.SECTION_FORMATS.items()}, theirs

    # What a calendar date is, which lives in format.ts rather than api.ts and
    # is two halves: the days each month has, and the shape of the value.
    days = re.search(r"const MONTH_DAYS\b[^=]*=\s*\[(.*?)\]", fmt_src, re.S)
    assert days, "MONTH_DAYS is not in format.ts at all"
    assert tuple(int(d) for d in re.findall(r"\d+", days.group(1))) \
        == numfmt._MONTH_DAYS, days.group(1)
    # The pattern compared as text, with JavaScript's `\d` written the way
    # this side has to write it. They are not interchangeable: a Python `\d`
    # matches every Unicode decimal numeral, so `١٢-٢٥` and `１２-２５` passed
    # here and not there, and one day had three /c/ addresses. JavaScript's is
    # ASCII whatever the flags, so `[0-9]` is the spelling that means the same
    # thing on both sides.
    shape = re.search(r"const DATE\b[^=]*=\s*/(.*?)/", fmt_src)
    assert shape, "DATE is not in format.ts at all"
    assert shape.group(1).replace(r"\d", "[0-9]") == numfmt._DATE.pattern, \
        (shape.group(1), numfmt._DATE.pattern)
    assert r"\d" not in numfmt._DATE.pattern, \
        "a Python \\d here matches ٤ and ４, and a date is ASCII"


def test_two_editors_do_not_undo_each_other():
    """A save from a copy that has since been edited is refused, not applied.

    This is the one way content disappears from a wiki whose whole premise is
    that nothing does. There is no delete route, `author` is never overwritten
    and every edit snapshots -- and none of that helps here, because the loss
    is a *write*: the edit form fills itself from the entry and then sends every
    field back, so a save is a read-modify-write with a person-sized gap in the
    middle. Two people who open the form a minute apart both hold a complete
    copy, and the second to save writes their copy of the fields they never
    touched over the first one's edit. Nothing errors. The wiki just quietly
    says what the loser of a race said.

    `base_updated_at` is the entry as the sender last saw it, which is what
    MediaWiki calls `basetimestamp`. Whole seconds, like every date in this
    database, so two saves inside one second still race -- what this catches is
    the gap that loses work rather than the gap that needs a thread scheduler.

    Optional, and that is the promise being kept rather than an omission: a
    write with no base behaves as it always did. This is an open API with no
    key, and forcing a two-step on `curl` would be charging everyone for a
    problem the form has.
    """
    c = TestClient(main.app)
    made = c.post("/api/posts", json={
        "value": "108", "title": "Beads on a mala", "author": "ananda",
        "body": "one for each bead", "tags": ["myth"],
    }).json()
    pid = made["id"]

    # Backdated so the two saves below cannot land in the same second, which is
    # the resolution of every date here and therefore of this check.
    opened_at = "2026-01-01T00:00:00+00:00"
    con = db.connect()
    with con:
        con.execute("UPDATE posts SET updated_at = ? WHERE id = ?", (opened_at, pid))
    con.close()

    # two people open /p/{id}/edit and both hold this
    opened = c.get(f"/api/posts/{pid}").json()
    assert opened["updated_at"] == opened_at
    form = {k: opened[k] for k in
            ("value", "format", "title", "body", "image", "lang", "grouped")}

    # the first one fixes the title
    first = c.patch(f"/api/posts/{pid}", json={
        **form, "title": "Beads on a japamala", "author": "sariputta",
        "base_updated_at": opened_at,
    })
    assert first.status_code == 200, first.text
    assert first.json()["title"] == "Beads on a japamala"

    revisions = len(c.get(f"/api/posts/{pid}/revisions").json())
    events_before = len(_events())

    # the second saves their own copy, minutes later, having only touched the
    # body -- but sending the title they read before the fix
    late = c.patch(f"/api/posts/{pid}", json={
        **form, "body": "one bead for each name", "author": "upali",
        "base_updated_at": opened_at,
    })
    assert late.status_code == 409, late.text

    now = c.get(f"/api/posts/{pid}").json()
    assert now["title"] == "Beads on a japamala", "the first edit was written back"
    assert now["body"] == "one for each bead", "the refused edit was applied anyway"
    assert now["edited_by"] == "sariputta"
    # a refused write leaves nothing: no snapshot of a state that never was, and
    # nothing in the log. The refusal happens inside the transaction that took
    # the snapshot, which is what rolls it back.
    assert len(c.get(f"/api/posts/{pid}/revisions").json()) == revisions
    assert len(_events()) == events_before
    assert c.get(f"/api/posts/{pid}").json()["tags"] == ["myth"], \
        "the refused write still rewrote the tags"

    # ...and the same save goes through once it is sent from what stands now
    fresh = c.get(f"/api/posts/{pid}").json()
    ok = c.patch(f"/api/posts/{pid}", json={
        **form, "title": fresh["title"], "body": "one bead for each name",
        "author": "upali", "base_updated_at": fresh["updated_at"],
    })
    assert ok.status_code == 200, ok.text
    assert ok.json() == {**ok.json(), "title": "Beads on a japamala",
                         "body": "one bead for each name"}

    # no base, no check -- an API client that never read the entry still writes
    blind = c.patch(f"/api/posts/{pid}", json={"body": "108 beads", "author": "kassapa"})
    assert blind.status_code == 200, blind.text
    assert blind.json()["body"] == "108 beads"


def test_recent_sort():
    """The feed is last touched, not first written -- an edit to an old entry
    has to come back to the top, or most of what happens on a wiki never shows.
    The clock is stubbed because now() is second-resolution and the whole test
    fits inside one tick, which would leave the order to the id tiebreak."""
    c = TestClient(main.app)
    real = main.now
    ticks = iter(f"2999-01-01T00:00:0{i}+00:00" for i in range(9))
    main.now = lambda: next(ticks)
    try:
        first = c.post("/api/posts", json={"value": "9001", "title": "written first"}).json()
        second = c.post("/api/posts", json={"value": "9002", "title": "written second"}).json()
        top = lambda: [p["id"] for p in
                       c.get("/api/posts", params={"sort": "recent", "limit": 2}).json()]
        assert top() == [second["id"], first["id"]], top()
        c.patch(f"/api/posts/{first['id']}", json={"title": "and then edited"})
        assert top() == [first["id"], second["id"]], "an edit did not lift it"
    finally:
        main.now = real
    for p in (first, second):
        admin.set_status(p["id"], "HIDDEN")


def test_share_card():
    """/p/12 has to arrive with its own <head>: no crawler runs the JS that
    would set it, which is the whole reason the API serves the front end."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={
        "value": "1729", "title": "Taxicab number",
        "body": "## Ramanujan\n\nThe **dullest** number, until [he](https://x.test) spoke.",
    }).json()

    page = c.get(f"/p/{p['id']}").text
    assert "<title>1729 — Taxicab number · Namba</title>" in page, page[:400]
    assert 'property="og:title" content="1729 — Taxicab number · Namba"' in page
    # the description is prose, not markdown source, and there is only one
    assert 'property="og:description" content="Ramanujan The dullest number, until he spoke."' in page
    assert page.count('name="description"') == 1
    assert 'property="og:url" content="http://testserver/p/%d"' % p["id"] in page
    # no picture of its own, so it gets the card og_image draws for it, and
    # the alt says what that card reads
    assert 'name="twitter:card" content="summary_large_image"' in page
    assert 'property="og:image" content="http://testserver/og/p/%d.png?l=en&amp;h=' % p["id"] in page
    assert 'property="og:image:alt" content="1729 — Taxicab number"' in page
    assert 'name="twitter:title" content="1729 — Taxicab number · Namba"' in page
    # the entry's own address, said once, so /p/12?anything is not a second page
    assert 'rel="canonical" href="http://testserver/p/%d"' % p["id"] in page
    assert 'property="article:published_time"' in page

    # An entry's picture is one of this wiki's uploads and nothing else. The
    # page draws `image` straight into an <img>, so an outside URL is a
    # tracking pixel every reader fetches -- the same argument that keeps link
    # unfurling out, from the reader's side of the wire -- and og_head would
    # build an og:image out of it that points nowhere. Refused on both writes;
    # a restore does not re-check, since a snapshot has to be restorable.
    for bad in ("https://tracker.test/pixel.gif", "//tracker.test/x.png",
                "/uploads/../secret.key", "/uploads/x.svg", "/uploads/x",
                "uploads/x.png", "/uploads/sub/x.png", "javascript:alert(1)"):
        r = c.patch(f"/api/posts/{p['id']}", json={"image": bad})
        assert r.status_code == 422, (bad, r.status_code, r.text)
        r = c.post("/api/posts", json={"value": "1729", "title": "x", "image": bad})
        assert r.status_code == 422, (bad, r.status_code, r.text)
    assert c.get(f"/api/posts/{p['id']}").json()["image"] is None, "a refusal wrote nothing"
    # ...and null still clears one: the form's Remove button rides on it
    assert c.patch(f"/api/posts/{p['id']}", json={"image": "/uploads/x.webp"}
                   ).json()["image"] == "/uploads/x.webp"
    assert c.patch(f"/api/posts/{p['id']}", json={"image": None}).json()["image"] is None

    # an entry with a picture uses its own, at an absolute url, and takes no
    # alt: nothing here has ever seen that image
    with_img = c.patch(f"/api/posts/{p['id']}", json={"image": "/uploads/x.png"}).json()
    page = c.get(f"/p/{with_img['id']}").text
    assert 'property="og:image" content="http://testserver/uploads/x.png"' in page
    assert "og.png" not in page and "/og/" not in page, "its own picture, not a card"
    assert "og:image:alt" not in page
    assert _ld(page)[0][0]["image"] == "http://testserver/uploads/x.png"

    # a title with a quote in it must not break out of the attribute
    ev = c.post("/api/posts", json={"value": "13", "title": 'the "unlucky" <one>'}).json()
    page = c.get(f"/p/{ev['id']}").text
    assert "<one>" not in page and "&lt;one&gt;" in page, "markup got through"

    # ...and a title with a backslash in it must not break the *regex*. This is
    # a different escape from the one above and html.escape does not do it: a
    # string replacement in re.sub reads \1 as a group reference, so this used
    # to raise `invalid group reference` and answer 500 for good. The body goes
    # through the same substitution, so it is checked here too.
    bs = c.post("/api/posts", json={
        "value": "512", "title": r"C:\1\2 backup", "body": r"the \g<0> folder",
    }).json()
    res = c.get(f"/p/{bs['id']}")
    assert res.status_code == 200, "a backslash in a title took the page down"
    assert r"C:\1\2 backup" in res.text and r"the \g&lt;0&gt; folder" in res.text

    # the entry's JSON-LD is what an answer engine reads it out of, and it has
    # to survive a title nobody would choose: "<" is escaped everywhere in it,
    # or "</script>" in an entry title ends the block for the HTML parser.
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                        c.get(f"/p/{p['id']}").text, re.S)
    assert len(blocks) == 1, blocks
    art, crumb = json.loads(blocks[0])
    assert art["@type"] == "Article" and art["headline"] == "Taxicab number"
    assert art["author"]["name"] == "test-nickname" and art["about"]["name"] == "1729"
    assert art["datePublished"] == p["created_at"], art["datePublished"]
    assert crumb["@type"] == "BreadcrumbList"
    assert [i["item"] for i in crumb["itemListElement"]] == [
        "http://testserver/", "http://testserver/n/1729",
        "http://testserver/p/%d" % p["id"]]

    # every asset is still an asset, and the api still answers first
    asset = c.get("/assets/app.js")
    assert asset.text == "console.log(1)"
    # the bundle's name carries its content hash, so this is the one place a
    # year is safe -- and the two files beside it that keep their names across
    # deploys must not get it, or a deploy is a stale app for everyone holding
    # the old one
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    for keeps_its_name in ("/", "/index.html"):
        assert "cache-control" not in c.get(keeps_its_name).headers, keeps_its_name
    assert c.get("/api/tags").status_code == 200
    unknown = c.get(f"/p/{p['id']}999")
    assert unknown.text.count("og:title") == 0, "unknown id got a card"
    # the same document for the app, but a crawler is told there is no page
    assert unknown.status_code == 404, unknown.status_code
    # ...but a mistyped *endpoint* is not a page. The catch-all used to hand it
    # index.html with a 200, so a client asking the wrong /api path got HTML
    # where it expected JSON and res.ok said everything was fine.
    miss = c.get("/api/psots")
    assert miss.status_code == 404 and miss.json()["detail"] == "no such endpoint"
    assert c.get("/api").status_code == 404
    # ".." off the wire must not walk out of dist
    assert c.get("/../test.db").status_code in (200, 404) and "sqlite" not in c.get("/../test.db").text.lower()


def _ld(page):
    """Every JSON-LD block on a page, parsed."""
    return [json.loads(b) for b in re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]


def test_the_site_has_one_name():
    """index.html's <title> and App.tsx's SITE_TITLE are the same string.

    The English build default, client-side navigation title and localized SEO
    dictionary are separate because Python cannot import a TypeScript object.
    Assert all three, and every translated client title, so changing the name
    in one place cannot quietly leave a stale browser tab or search result.

    Same bargain as test_the_two_apps_still_agree: notice, do not enforce. Drift
    here is quiet -- the tab reads the old name after a navigation and is right
    again on reload -- which is exactly the kind nobody reports.
    """
    root = os.path.join(db.DIR, os.pardir, "Namba-frontend")
    page = open(os.path.join(root, "index.html"), encoding="utf-8").read()
    app = open(os.path.join(root, "src", "App.tsx"), encoding="utf-8").read()
    in_html = re.search(r"<title>(.*?)</title>", page, re.S)
    in_app = re.search(r"const SITE_TITLE = '(.*?)'", app)
    assert in_html, "index.html has no <title> -- og_head rewrites that tag by regex"
    assert in_app, "App.tsx has no SITE_TITLE"
    assert in_html.group(1) == in_app.group(1), (in_html.group(1), in_app.group(1))
    assert in_html.group(1) == seo_locale.words("en")["site_title"]
    # One file per locale under src/locales/, named by the same code this
    # dictionary is keyed on -- so a locale the front end dropped is a missing
    # file here rather than a title that quietly stopped being checked.
    for locale, text in seo_locale.TEXT.items():
        title = text["site_title"]
        path = os.path.join(root, "src", "locales", f"{locale}.ts")
        assert os.path.isfile(path), f"no {locale}.ts, but seo_locale still writes {locale}"
        words = open(path, encoding="utf-8").read()
        assert f"siteTitle: '{title}'" in words, (locale, title)


def test_every_locale_says_the_same_things():
    """`seo_locale.TEXT` has the guard the front end gets from its type system.

    `MESSAGES` over there is `Record<UiLocale, Messages>` with `Messages =
    typeof EN`, so a locale missing a line does not compile. Python has no such
    thing, and the two ways it goes wrong are both quiet: a *missing* key raises
    a KeyError deep in a <head> writer, and a translation that drops a
    `{placeholder}` renders a description with a hole in it, because
    `str.format` is happy to be handed a field it never uses.

    English is the shape the rest are measured against, the same as over there.
    """
    en = seo_locale.TEXT["en"]

    def fields(s):
        return {f for _, f, _, _ in string.Formatter().parse(s) if f}

    assert set(seo_locale.OG_LOCALES) == set(seo_locale.TEXT), \
        "a locale with prose but no Open Graph code is a KeyError in og_tags"
    assert seo.UI_LOCALES == set(seo_locale.TEXT), \
        "UI_LOCALES is derived from TEXT -- if this fails somebody spelled it again"

    for locale, text in seo_locale.TEXT.items():
        assert set(text) == set(en), (locale, sorted(set(en) ^ set(text)))
        for key, english in en.items():
            assert fields(text[key]) == fields(english), \
                (locale, key, sorted(fields(english)), sorted(fields(text[key])))


def test_localized_metadata():
    """Every server-rendered metadata channel follows the UI locale.

    The entry's own language is content and remains separate: a French UI does
    not turn a Korean article into French, even though its surrounding site
    description and share-card prose are French.
    """
    c = TestClient(main.app)
    # The header each locale is asked for, derived rather than listed: an
    # Open Graph code is already a language and a region, which is the shape
    # Accept-Language wants. Listed, this dict was a fourth copy of the locale
    # list, and a locale added to TEXT was simply never asked for here.
    for locale, og in seo_locale.OG_LOCALES.items():
        header = og.replace("_", "-")
        res = c.get("/", headers={"Accept-Language": header})
        page = res.text
        text = seo_locale.words(locale)
        assert res.headers["content-language"] == locale
        assert res.headers["vary"] == "Accept-Language, Cookie"
        assert f'<html lang="{locale}">' in page, (locale, page[:100])
        assert f"<title>{text['site_title']}</title>" in page, locale
        assert text["site_desc"] in page, locale
        assert (f'property="og:locale" content="{seo_locale.OG_LOCALES[locale]}"'
                in page), locale
        assert (page.count('property="og:locale:alternate"')
                == len(seo_locale.TEXT) - 1), locale
        assert text["image_alt"] in page, locale
        site, = _ld(page)[0]
        assert site["inLanguage"] == locale, (locale, site)

    post = c.post("/api/posts", json={
        "value": "7654321.5", "title": "Localized metadata entry",
        "grouped": True, "lang": "한국어", "tags": ["metadata-test"],
    }).json()

    number = c.get(
        "/n/7654321.5", headers={"Accept-Language": "de-DE"},
    ).text
    assert "<title>7.654.321,5 — 1 Eintrag · Namba</title>" in number
    assert "Was 7.654.321,5 bedeutet — 1 Eintrag auf Namba" in number
    collection, _ = _ld(number)[0]
    assert collection["inLanguage"] == "de"
    assert collection["isPartOf"]["inLanguage"] == "de"

    entry = c.get(
        f"/p/{post['id']}", headers={"Accept-Language": "fr-FR"},
    ).text
    assert "<title>7\u202f654\u202f321,5 — Localized metadata entry · Namba</title>" in entry
    assert ("Localized metadata entry — ce que signifie 7\u202f654\u202f321,5 sur Namba."
            in entry)
    article, _ = _ld(entry)[0]
    assert article["inLanguage"] == {"@type": "Language", "name": "한국어"}
    assert article["isPartOf"]["inLanguage"] == "fr"

    tagged = c.get(
        "/t/metadata-test", headers={"Accept-Language": "es-ES"},
    ).text
    assert "<title>metadata-test — 1 entrada · Namba</title>" in tagged
    assert "Números con la etiqueta metadata-test — 1 entrada en Namba" in tagged

    abbreviation = c.post("/api/posts", json={
        "value": "SEO", "format": "ABBR", "title": "Search engine optimization",
    }).json()
    abbr = c.get(
        "/a/SEO", headers={"Accept-Language": "ja-JP"},
    ).text
    assert "<title>SEO — 1件の項目 · Namba</title>" in abbr
    assert "SEOが表すもの — Nambaの1件の項目" in abbr

    guide = c.get("/guide", headers={"Accept-Language": "ko-KR"}).text
    assert "<title>항목 작성 지침 — Namba</title>" in guide
    assert seo_locale.words("ko")["guide_desc"] in guide
    webpage, crumb = _ld(guide)[0]
    assert crumb["itemListElement"][-1]["name"] == "항목 작성 지침"
    assert webpage["@type"] == "WebPage" and webpage["inLanguage"] == "ko", webpage

    noindex = c.get("/new", headers={"Accept-Language": "zh-CN"})
    assert noindex.headers["content-language"] == "zh-Hans"
    assert '<html lang="zh-Hans">' in noindex.text
    assert 'content="noindex, follow"' in noindex.text
    # and the words under that lang are the same language, not index.html's
    zh = seo_locale.words("zh-Hans")
    assert f"<title>{zh['site_title']}</title>" in noindex.text, noindex.text[:400]
    assert html.escape(zh["site_desc"], quote=True) in noindex.text

    # The explicit UI cookie remains authoritative over Accept-Language for
    # every metadata field, not only for decimal punctuation.
    c.cookies.set("namba_ui_locale", "de")
    chosen = c.get("/", headers={"Accept-Language": "fr-FR"})
    assert chosen.headers["content-language"] == "de"
    assert "<title>Namba — ein Wiki über Zahlen</title>" in chosen.text
    assert 'property="og:locale" content="de_DE"' in chosen.text
    c.cookies.delete("namba_ui_locale")


def test_head_per_route():
    """Every page worth keeping arrives with a head of its own, and every page
    that is not worth keeping says so.

    Only /p/{id} used to get one. /n/42 -- the page this wiki exists to have --
    was byte-for-byte the front page as far as a crawler could tell, and so
    were /t/book and a mistyped path. None of it can be set from React: no
    crawler runs the JavaScript that would do it, which is why this is here and
    not there.
    """
    c = TestClient(main.app)
    a = c.post("/api/posts", json={
        "value": "808", "title": "Roland TR-808",
        "body": "The drum machine.", "tags": ["breakbeat"]}).json()
    c.post("/api/posts", json={
        # an ampersand, because the same string has to survive an HTML
        # attribute and a JSON string on the same page and they escape
        # differently
        "value": "808", "title": "808s & Heartbreak", "tags": ["breakbeat"]})

    # -- the front page: what the site is, and that it can be searched
    home = c.get("/").text
    assert "<title>Namba — a wiki of numbers</title>" in home, "site title lost"
    assert 'rel="canonical" href="http://testserver/"' in home
    assert "noindex" not in home
    site, = _ld(home)[0]
    assert site["@type"] == "WebSite" and site["url"] == "http://testserver/"
    assert site["potentialAction"]["target"]["urlTemplate"] == (
        "http://testserver/search?q={search_term_string}")
    # ?view=feed and ?format= re-sort one index; ?tag=book is /t/book already.
    # Four addresses for one page, and the canonical says which.
    for q in ("?view=feed", "?format=TIME", "?tag=breakbeat"):
        assert 'rel="canonical" href="http://testserver/"' in c.get("/" + q).text, q

    # -- /n/808 is about 808, and names what is filed under it
    page = c.get("/n/808").text
    assert "<title>808 — 2 entries · Namba</title>" in page, page[:400]
    assert ('name="description" content="What 808 means — 2 entries on Namba: '
            "Roland TR-808; 808s &amp; Heartbreak.\"") in page, page[:600]
    assert 'rel="canonical" href="http://testserver/n/808"' in page
    coll, crumb = _ld(page)[0]
    assert coll["@type"] == "CollectionPage" and coll["about"]["name"] == "808"
    assert coll["mainEntity"]["numberOfItems"] == 2
    # names, not just urls: this and the description are all a reader that does
    # not run the JavaScript ever learns about what is on this page
    assert [i["name"] for i in coll["mainEntity"]["itemListElement"]] == [
        "Roland TR-808", "808s & Heartbreak"]
    assert crumb["itemListElement"][-1]["item"] == "http://testserver/n/808"

    # -- a value with a slash in it. The router hands us a decoded path, where
    # "n/11%2F22%2F63" and a three-segment path are the same string, so this
    # reads the raw one. Get it wrong and the page 404s its own number.
    c.post("/api/posts", json={"value": "11/22/63", "title": "Stephen King"})
    page = c.get("/n/11%2F22%2F63").text
    assert "<title>11/22/63 — " in page, page[:400]
    assert "Stephen King" in _ld(page)[0][0]["mainEntity"]["itemListElement"][-1]["name"]
    assert 'href="http://testserver/n/11%2F22%2F63"' in page, "canonical re-encoded"
    # ...and one segment only. /n/42/anything is not a page the client has.
    assert "noindex" in c.get("/n/808/x").text

    # -- /a/{value} is the same page for the other section, in its own words.
    # An abbreviation is not a number, so it does not answer at /n/ and the
    # sentence under it does not say "means".
    c.post("/api/posts", json={"value": "UFO", "format": "ABBR",
                               "title": "Unidentified flying object"})
    page = c.get("/a/UFO").text
    assert "<title>UFO — 1 entry · Namba</title>" in page, page[:400]
    assert 'content="What UFO stands for — 1 entry on Namba: ' in page, page[:600]
    assert 'rel="canonical" href="http://testserver/a/UFO"' in page
    coll, crumb = _ld(page)[0]
    assert coll["about"]["name"] == "UFO"
    assert crumb["itemListElement"][-1]["item"] == "http://testserver/a/UFO"
    # a word has one spelling, so /a/ufo is the same page and says the stored
    # one -- in its title and its canonical, not just in its rows
    lower = c.get("/a/ufo").text
    assert "<title>UFO — 1 entry · Namba</title>" in lower, lower[:400]
    assert 'rel="canonical" href="http://testserver/a/UFO"' in lower
    # a slash in an abbreviation is the same raw-path trap as 11/22/63
    c.post("/api/posts", json={"value": "I/O", "format": "ABBR", "title": "input/output"})
    page = c.get("/a/I%2FO").text
    assert "<title>I/O — 1 entry · Namba</title>" in page, page[:400]
    assert 'rel="canonical" href="http://testserver/a/I%2FO"' in page, "canonical re-encoded"
    # a semicolon is a reserved character in a URL the same way, and TL;DR
    # is an abbreviation somebody will file
    c.post("/api/posts", json={"value": "TL;DR", "format": "ABBR", "title": "too long"})
    page = c.get("/a/TL%3BDR").text
    assert "<title>TL;DR — 1 entry · Namba</title>" in page, page[:400]
    assert 'rel="canonical" href="http://testserver/a/TL%3BDR"' in page, "canonical re-encoded"
    # ...and the two sections do not leak into each other
    assert "noindex" in c.get("/n/UFO").text, "an abbreviation answered at /n/"
    assert "Unidentified" not in c.get("/n/UFO").text

    # the same letters filed as a number on purpose -- which takes a poster
    # choosing Mixed for UFO -- is a second entry at a second address. One
    # each, and neither head names the other's, or the section condition is
    # only being carried by the fact that nothing was filed under both.
    c.post("/api/posts", json={"value": "UFO", "format": "MIXED",
                               "title": "a ratio somebody wrote UFO"})
    abbr, num = c.get("/a/UFO").text, c.get("/n/UFO").text
    assert "<title>UFO — 1 entry · Namba</title>" in abbr, abbr[:400]
    assert "a ratio" not in abbr, "the Mixed entry reached the abbreviation's page"
    assert "<title>UFO — 1 entry · Namba</title>" in num, num[:400]
    assert "Unidentified" not in num, "the abbreviation reached the number's page"

    # A date is a third section for the same reason: 12-25 filed as a date is
    # a day of the year, and there is no number 12-25 for it to be about.
    c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                               "title": "Christmas Day"})
    page = c.get("/c/12-25").text
    assert "<title>12-25 — 1 entry · Namba</title>" in page, page[:400]
    assert 'content="What happens on 12-25 — 1 entry on Namba: ' in page, page[:600]
    assert 'rel="canonical" href="http://testserver/c/12-25"' in page
    coll, crumb = _ld(page)[0]
    assert coll["about"]["name"] == "12-25"
    assert crumb["itemListElement"][-1]["item"] == "http://testserver/c/12-25"
    assert "noindex" in c.get("/n/12-25").text, "a date answered at /n/"
    assert "Christmas" not in c.get("/n/12-25").text
    # and the same characters filed as Mixed on purpose is a second entry at a
    # second address, so neither head is leaning on the other being empty
    c.post("/api/posts", json={"value": "12-25", "format": "MIXED",
                               "title": "a score somebody wrote 12-25"})
    date, num = c.get("/c/12-25").text, c.get("/n/12-25").text
    assert "<title>12-25 — 1 entry · Namba</title>" in date, date[:400]
    assert "a score" not in date, "the Mixed entry reached the date's page"
    assert "<title>12-25 — 1 entry · Namba</title>" in num, num[:400]
    assert "Christmas" not in num, "the date reached the number's page"

    # -- a tag page is the same shape, and folds case like tagLabel() does
    page = c.get("/t/BREAKBEAT").text
    assert "<title>breakbeat — 2 entries · Namba</title>" in page, page[:400]
    assert 'rel="canonical" href="http://testserver/t/breakbeat"' in page
    assert _ld(page)[0][0]["about"]["name"] == "breakbeat"

    # -- an empty number is a real page and not one to index: /n/ is an open
    # set, so indexing it means an unbounded number of blank pages in front of
    # the ones that say something.
    for empty in ("/n/999999999", "/c/01-02", "/t/nothingistaggedthis"):
        page = c.get(empty).text
        assert "noindex" in page, empty
        assert 'rel="canonical"' in page, empty
        # ...and still a card. noindex keeps it out of a search result; it says
        # nothing about the chat window someone pastes "be the first" into.
        assert 'property="og:image" content="http://testserver/og.png"' in page, empty

    # -- ...except /c/, the one closed section. There are 366 days, so an
    # unreadable one is not an empty date page, it is not a page: no canonical
    # claiming it exists, the same answer every mistyped path gets. CalendarPage
    # in App.tsx draws the reader the matching "Nothing here".
    # The padded spellings go the same way. date_key() strips, because on a
    # write it reads a value somebody typed -- but here the segment *is* the
    # address, and monthDay() in format.ts does not strip, so left alone
    # /c/%2012-25 took a date page's head and a canonical pointing at itself
    # while the reader was told there was nothing there.
    for nothing in ("/c/99-99", "/c/1-5", "/c/02-30", "/c/christmas",
                    "/c/%2012-25", "/c/12-25%20", "/c/%0912-25", "/c/12-25%0A"):
        page = c.get(nothing).text
        assert "noindex" in page, nothing
        assert 'rel="canonical"' not in page, nothing

    # -- the entry itself is grouped as its own flag says
    grouped = c.post("/api/posts", json={
        "value": "1000", "title": "A grand", "grouped": True}).json()
    assert "<title>1,000 — A grand · Namba</title>" in c.get(f"/p/{grouped['id']}").text
    # the list page groups only when every entry filed under the number agrees,
    # which is the rule the hero draws by -- so whether 1000 reads as 1,000
    # here depends on the entries, and the *link* never does either way
    page = c.get("/n/1000").text
    assert 'href="http://testserver/n/1000"' in page, (
        "the link is built from the raw value, never the grouped one")
    assert "1%2C000" not in page and "/n/1,000" not in page

    # -- an entry with no body still gets a description of its own. Most of
    # this wiki is a title and nothing else, and the fallback used to name only
    # the number -- so every bodiless entry filed under 13 had the same one.
    bare = c.post("/api/posts", json={"value": "808", "title": "no body here"}).json()
    page = c.get(f"/p/{bare['id']}").text
    assert 'content="no body here — what 808 means, on Namba."' in page, page[:600]
    twin = c.post("/api/posts", json={"value": "808", "title": "nor here"}).json()
    assert 'content="nor here — what 808 means, on Namba."' in c.get(f"/p/{twin['id']}").text

    # -- an abbreviation's entry says what it stands for rather than what it
    # means, and the crumb above it points at the section it is read in. Both
    # come off the row's own format: hardcode either back to the number's and
    # the page still looks right, which is why they are asserted here.
    dna = c.post("/api/posts", json={"value": "DNA", "format": "ABBR",
                                     "title": "Deoxyribonucleic acid"}).json()
    page = c.get(f"/p/{dna['id']}").text
    assert 'content="Deoxyribonucleic acid — what DNA stands for, on Namba."' in page, \
        page[:600]
    article, crumb = _ld(page)[0]
    assert article["about"]["name"] == "DNA"
    assert [i["item"] for i in crumb["itemListElement"]] == [
        "http://testserver/", "http://testserver/a/DNA",
        f"http://testserver/p/{dna['id']}"], crumb
    # the drawn card og:image names, since there is no upload to name
    assert article["image"].startswith(
        f"http://testserver/og/p/{dna['id']}.png?l=en&h="), article
    admin.set_status(dna["id"], "HIDDEN")
    assert c.get(f"/p/{dna['id']}").status_code == 404, "a hidden entry is no page"

    # -- and a date's entry says what happens on it, with the crumb into the
    # third section. Same argument as the abbreviation above: og_head picks
    # both off section_of(post["format"]), so a third arm that fell back to
    # the number's would leave a page that still looks right.
    yule = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                      "title": "Christmas Day"}).json()
    page = c.get(f"/p/{yule['id']}").text
    assert 'content="Christmas Day — what happens on 12-25, on Namba."' in page, \
        page[:600]
    article, crumb = _ld(page)[0]
    assert article["about"]["name"] == "12-25"
    assert [i["item"] for i in crumb["itemListElement"]] == [
        "http://testserver/", "http://testserver/c/12-25",
        f"http://testserver/p/{yule['id']}"], crumb
    admin.set_status(yule["id"], "HIDDEN")

    # -- and every one of them carries the site's card. An entry, a number, a
    # tag and the front page: four routes, no picture between them, and before
    # the fallback existed all four pasted into Slack as a bare grey box.
    # Two of them have a picture to draw now -- the number and the entry --
    # and the other two still fall back to the file.
    for path, card in (("/", "http://testserver/og.png"),
                       ("/n/808", "http://testserver/og/n.png?v=808&amp;l=en&amp;h="),
                       ("/t/breakbeat", "http://testserver/og.png"),
                       (f"/p/{a['id']}", f"http://testserver/og/p/{a['id']}.png?l=en&amp;h=")):
        page = c.get(path).text
        assert f'property="og:image" content="{card}' in page, path
        assert f'name="twitter:image" content="{card}' in page, path
        assert 'name="twitter:card" content="summary_large_image"' in page, path
        assert 'property="og:image:width" content="1200"' in page, path

    # -- /guide is the second page here that is not a query, and the only
    # route besides the front page that seo.index_html() indexes on purpose. It
    # has to carry a title and a blurb of its own: head_home() would give it the
    # site's, and a search result for the rules would then be a duplicate of
    # the front page's.
    page = c.get("/guide").text
    assert "<title>Entry guidelines — Namba</title>" in page, page[:400]
    assert 'rel="canonical" href="http://testserver/guide"' in page
    assert "noindex" not in page, "the one page that says what a wiki keeps"
    assert "only counts its own sequels" in page, page[:800]
    assert "a wiki of numbers" not in page, "the site's own blurb, on the rules"
    webpage, crumb = _ld(page)[0]
    assert webpage["@type"] == "WebPage", webpage
    assert webpage["url"] == "http://testserver/guide", webpage
    assert webpage["isPartOf"]["@id"] == "http://testserver/#site", webpage
    assert [i["name"] for i in crumb["itemListElement"]] == [
        "Namba", "Entry guidelines"], crumb
    assert [i["item"] for i in crumb["itemListElement"]] == [
        "http://testserver/", "http://testserver/guide"], crumb
    assert 'property="og:image" content="http://testserver/og.png"' in page

    # -- and everything else stays out of an index. Three controls, one form,
    # an entry an operator took down, and a path that does not exist -- all of
    # which answer 200 with the app, and all of which used to answer with the
    # front page's head.
    for path in ("/search?q=x", "/random", "/new", f"/p/{a['id']}/edit",
                 f"/p/{a['id']}999", "/nope", "/n/", "/a/", "/t/"):
        assert 'content="noindex, follow"' in c.get(path).text, path
    # follow, not nofollow: /search and /new are full of links to entries that
    # should be crawled, and the page just should not be the one in the result.
    assert "nofollow" not in c.get("/search?q=x").text


def test_robots_and_sitemap():
    """A crawler can find the whole wiki, and is allowed to.

    Every link to /n/42 and /t/book is a <Link> the router draws after the
    JavaScript runs, and most crawlers -- every AI one -- do not run it. Before
    the sitemap this site was one page deep however much was written in it.
    """
    c = TestClient(main.app)
    p = c.post("/api/posts", json={
        "value": "23", "title": "Discordians", "tags": ["conspiracy"]}).json()
    gone = c.post("/api/posts", json={"value": "23", "title": "taken down"}).json()

    res = c.get("/robots.txt")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    assert "Sitemap: http://testserver/sitemap.xml" in res.text
    assert "Disallow: /admin" in res.text and "Disallow: /api/" in res.text
    # One group and no per-bot rule. Everything here is CC0 and the footer
    # invites anyone to feed it to a machine, so blocking the machines would
    # contradict the licence the site states on every page. If that changes it
    # changes in both places; these assertions check only the robots half.
    assert res.text.count("User-agent:") == 1
    for bot in ("GPTBot", "ClaudeBot", "PerplexityBot", "CCBot", "Google-Extended"):
        assert bot not in res.text, f"{bot} is blocked but the footer says CC0"

    res = c.get("/sitemap.xml")
    assert res.headers["content-type"].startswith("application/xml")
    root = ElementTree.fromstring(res.text)          # well-formed, or this raises
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    locs = [u.findtext(f"{ns}loc") for u in root.findall(f"{ns}url")]
    assert "http://testserver/" in locs
    # the rules page is reachable from the footer by a <Link> the router draws
    # after the JavaScript runs, which most crawlers do not -- so this file is
    # the only way in, the same as it is for every entry below it
    assert "http://testserver/guide" in locs
    assert f"http://testserver/p/{p['id']}" in locs
    assert "http://testserver/n/23" in locs
    assert "http://testserver/t/conspiracy" in locs
    assert len(locs) == len(set(locs)), "one address per page"
    # every entry carries the date it was last rewritten, which is the whole
    # point of asking a crawler back
    at = root.find(f"{ns}url/[{ns}loc='http://testserver/p/{p['id']}']").findtext(f"{ns}lastmod")
    assert at == c.get(f"/api/posts/{p['id']}").json()["updated_at"], at

    # a value that is not URL-safe has to come back out the way api.ts would
    # have built it, or the sitemap points at a page that is not there
    c.post("/api/posts", json={"value": "9¾", "title": "the platform"})
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    assert "http://testserver/n/9%C2%BE" in locs, [x for x in locs if "9" in x]
    assert c.get("/n/9%C2%BE").text.count("<title>9¾ — 1 entry · Namba</title>") == 1

    # an abbreviation is listed at its own address and at no other. Grouped by
    # section as well as by value, or the one page a crawler can reach would be
    # the one it is not told about.
    ab = c.post("/api/posts", json={"value": "CSI", "format": "ABBR",
                                    "title": "Crime scene investigation"}).json()
    c.post("/api/posts", json={"value": "CSI", "format": "MIXED",
                               "title": "the same letters, filed as a number"})
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    assert "http://testserver/a/CSI" in locs, [x for x in locs if "CSI" in x]
    assert "http://testserver/n/CSI" in locs, "the Mixed one has an address too"
    assert len(locs) == len(set(locs)), "one address per page"
    admin.set_status(ab["id"], "HIDDEN")
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    assert "http://testserver/a/CSI" not in locs, "a hidden abbreviation was listed"

    # a date is a third section with a third address, and the same characters
    # filed as Mixed still get theirs
    cal = c.post("/api/posts", json={"value": "07-14", "format": "CALENDAR",
                                     "title": "Bastille Day"}).json()
    c.post("/api/posts", json={"value": "07-14", "format": "MIXED",
                               "title": "the same characters, filed as a number"})
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    assert "http://testserver/c/07-14" in locs, [x for x in locs if "07" in x]
    assert "http://testserver/n/07-14" in locs, "the Mixed one has an address too"
    assert len(locs) == len(set(locs)), "one address per page"
    admin.set_status(cal["id"], "HIDDEN")
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    assert "http://testserver/c/07-14" not in locs, "a hidden date was listed"

    # two spellings of one abbreviation are one page, so they are one <loc> --
    # and it is the spelling the page's own canonical claims, or this file
    # sends a crawler to a URL that points it somewhere else.
    c.post("/api/posts", json={"value": "DB", "format": "ABBR", "title": "Database"})
    c.post("/api/posts", json={"value": "dB", "format": "ABBR", "title": "Decibel"})
    locs = [u.findtext(f"{ns}loc") for u in
            ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")]
    spelled = [x for x in locs if x.lower() == "http://testserver/a/db"]
    assert spelled == ["http://testserver/a/DB"], spelled
    for asked in ("DB", "dB", "db"):
        page = c.get(f"/a/{asked}").text
        assert 'rel="canonical" href="http://testserver/a/DB"' in page, asked
        assert "Decibel" in page and "Database" in page, asked

    # a hidden entry keeps its row and must not be handed to a crawler anyway
    admin.set_status(gone["id"], "HIDDEN")
    locs = ElementTree.fromstring(c.get("/sitemap.xml").text).findall(f"{ns}url")
    locs = [u.findtext(f"{ns}loc") for u in locs]
    assert f"http://testserver/p/{gone['id']}" not in locs
    assert "http://testserver/n/23" in locs, "the other entry under 23 is still up"


def _events(**where):
    """Straight out of the table. There is no endpoint over it yet -- the
    operator's reads arrive with the admin router -- and this is the layer
    underneath them."""
    con = db.connect()
    try:
        sql = "SELECT * FROM events"
        if where:
            sql += " WHERE " + " AND ".join(f"{k} = ?" for k in where)
        return [dict(r) for r in con.execute(sql + " ORDER BY id",
                                            tuple(where.values()))]
    finally:
        con.close()


def _visitor(pid):
    """A client with a namba_cid of its own. Every TestClient reports the same
    address, so a second one is not a second person until it has loaded a page:
    the document is what sets the cookie the dedup keys on."""
    c = TestClient(main.app)
    c.get(f"/p/{pid}")
    assert events.COOKIE in c.cookies
    return c


def _operator(c, email="mod@namba.test", role="ADMIN"):
    """Sign in as an operator, creating one the only way there is to. Returns the
    client, which now carries the session cookie.

    The role is forced rather than passed to add_admin: only the *first* account
    is promoted automatically, and which test runs first is alphabetical."""
    try:
        admin.add_admin(email, "a long enough password")
    except ValueError:
        admin.set_active(email, True)
        admin.set_password(email, "a long enough password")
    con = db.connect()
    with con:
        con.execute("UPDATE admins SET role = ? WHERE email = ?", (role, email))
    con.close()
    got = _totp_login(c, email, "a long enough password")
    assert got.status_code == 200, got.text
    return c


def _enroll_totp(email):
    """Enroll the current test account without weakening the production path."""
    at = time.time()
    setup = admin.totp_enrollment(email)
    admin.enable_totp(
        email, setup["generation"],
        auth.totp_code(setup["admin_id"], setup["generation"], at=at),
    )
    return setup, at


def _totp_login(c, email, password):
    """A fresh enrollment makes rapid test logins use distinct counters."""
    setup, at = _enroll_totp(email)
    auth._attempts.clear()
    auth._mfa_attempts.clear()
    begun = c.post("/api/admin/login", json={"email": email, "password": password})
    if begun.status_code != 202:
        return begun
    code = auth.totp_code(
        setup["admin_id"], setup["generation"], at=at + auth.TOTP_STEP,
    )
    return c.post("/api/admin/login/totp",
                  json={"challenge": begun.json()["challenge"], "code": code})


def test_delete_requests():
    """Removing an entry is a request now, so the request has to be a real
    thing: a row with a reason, a queue, a decision, and an audit trail on both
    halves of it."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "31337", "title": "please remove me",
                                   "body": "0118 999 881 999 119 725 3"}).json()
    pid = p["id"]

    # the whole queue is behind the login
    assert TestClient(main.app).get("/api/admin/delete-requests").status_code == 401

    # the shape is checked the way a tag's is: an invented reason is a 422, not
    # a row nobody can filter on
    assert c.post(f"/api/posts/{pid}/delete-request",
                  json={"reason": "BECAUSE"}).status_code == 422
    assert c.post(f"/api/posts/{pid}/delete-request",
                  json={"reason": "SPAM", "detail": "x" * 1001}).status_code == 422
    assert c.post("/api/posts/999999/delete-request",
                  json={"reason": "SPAM"}).status_code == 404

    asked = c.post(f"/api/posts/{pid}/delete-request",
                   json={"reason": "OTHER", "detail": "that is a phone number",
                         "author": "moss"})
    assert asked.status_code == 201, asked.text
    req_id = asked.json()["id"]

    # one pending request per client, or a count stops counting people
    assert c.post(f"/api/posts/{pid}/delete-request",
                  json={"reason": "SPAM"}).status_code == 409

    # and asking changes nothing at all about the entry
    assert c.get(f"/api/posts/{pid}").status_code == 200

    ops = _operator(TestClient(main.app))
    queue = ops.get("/api/admin/delete-requests").json()
    mine = next(r for r in queue["rows"] if r["id"] == req_id)
    assert queue["total"] >= 1 and mine["status"] == "PENDING"
    assert mine["reason"] == "OTHER" and mine["requested_by"] == "moss"
    assert mine["title"] == "please remove me", "the queue does not say what it is about"
    assert mine["post_status"] == "ACTIVE"
    assert "testclient" not in str(mine), "the raw address reached the queue"

    # a rejection leaves the entry alone and says why
    bad = ops.post(f"/api/admin/delete-requests/{req_id}/decide",
                   json={"decision": "MAYBE"})
    assert bad.status_code == 422, bad.text
    done = ops.post(f"/api/admin/delete-requests/{req_id}/decide",
                    json={"decision": "REJECT", "note": "it is a joke, not a number"})
    assert done.json()["status"] == "REJECTED"
    assert c.get(f"/api/posts/{pid}").status_code == 200
    assert ops.post(f"/api/admin/delete-requests/{req_id}/decide",
                    json={"decision": "APPROVE"}).status_code == 409, \
        "a decided request was decided twice"

    # an approval hides the entry, and takes every other pending request on it
    # with it -- they were all asking for what just happened
    one, two = _visitor(pid), _visitor(pid)   # two people, so two pending requests
    a = one.post(f"/api/posts/{pid}/delete-request", json={"reason": "SPAM"}).json()
    b = two.post(f"/api/posts/{pid}/delete-request", json={"reason": "VANDALISM"}).json()
    assert a["id"] != b["id"], (a, b)
    ops.post(f"/api/admin/delete-requests/{a['id']}/decide",
             json={"decision": "APPROVE", "note": "yes, that is somebody's phone"})
    assert c.get(f"/api/posts/{pid}").status_code == 404, "the entry is still up"
    left = ops.get("/api/admin/delete-requests", params={"status": "ALL"}).json()["rows"]
    assert {r["status"] for r in left if r["post_id"] == pid} == {"APPROVED", "REJECTED"}
    assert next(r for r in left if r["id"] == b["id"])["decision_note"] \
        == f"decided with request {a['id']}"

    # ...reversibly. It is a column, so the entry is whole and so is its history.
    admin.set_status(pid, "ACTIVE")
    assert c.get(f"/api/posts/{pid}").json()["body"].startswith("0118")

    # both halves are audited, and the operator's half carries who
    kinds = {e["action"]: e for e in _events(target_id=pid)}
    assert kinds["CONTENT_DELETE"]["admin_id"], "the decision has no name on it"
    assert _events(action="DELETE_REQUEST"), "the asking was not recorded"
    assert _events(action="REQUEST_REJECT")[-1]["admin_id"]
    admin.set_status(pid, "HIDDEN")


def test_reports():
    """A report is counted per entry, because five people objecting to one entry
    is one thing for an operator to look at."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "8008", "title": "buy cheap watches"}).json()
    pid = p["id"]

    assert c.post(f"/api/posts/{pid}/report", json={"reason": "NONSENSE"}
                  ).status_code == 422
    # a report has no byline: it is addressed to the operator and read once
    assert c.post(f"/api/posts/{pid}/report",
                  json={"reason": "AD", "author": "sneak"}).status_code == 201
    assert c.post(f"/api/posts/{pid}/report", json={"reason": "SPAM"}
                  ).status_code == 409, "one client filed two open reports"

    others = [_visitor(pid) for _ in range(2)]
    for i, o in enumerate(others):
        got = o.post(f"/api/posts/{pid}/report",
                     json={"reason": "SPAM", "detail": f"seen it {i} times"})
        assert got.status_code == 201, got.text
    assert got.json()["open"] == 3, got.json()

    ops = _operator(TestClient(main.app))
    row = next(r for r in ops.get("/api/admin/reports").json()["rows"]
               if r["post_id"] == pid)
    assert row["reports"] == 3 and row["title"] == "buy cheap watches"
    assert set(row["reasons"].split(",")) == {"AD", "SPAM"}
    assert row["first_at"] <= row["last_at"]
    assert "sneak" not in str(row), "a report carried a byline"

    detail = ops.get(f"/api/admin/posts/{pid}").json()["reports"]
    assert len(detail) == 3 and all(len(d["ip_hash"]) == 64 for d in detail)
    assert len({d["ip_hash"] for d in detail}) >= 1

    # closing them is one decision on one entry, and it touches nothing else
    assert ops.post(f"/api/admin/reports/{pid}/decide",
                    json={"decision": "SHRUG"}).status_code == 422
    shut = ops.post(f"/api/admin/reports/{pid}/decide",
                    json={"decision": "RESOLVE", "note": "hidden and blocked"})
    assert shut.json() == {"post_id": pid, "status": "RESOLVED", "closed": 3}
    assert c.get(f"/api/posts/{pid}").status_code == 200, \
        "resolving a report changed the entry, which is four things in one button"
    assert ops.get("/api/admin/reports").json()["rows"] == [] or \
        pid not in [r["post_id"] for r in ops.get("/api/admin/reports").json()["rows"]]
    assert ops.post(f"/api/admin/reports/{pid}/decide",
                    json={"decision": "IGNORE"}).status_code == 404

    # ...and now the entry can be reported again, by the same people
    assert c.post(f"/api/posts/{pid}/report", json={"reason": "AD"}).status_code == 201
    assert _events(action="REPORT_RESOLVE")[-1]["admin_id"]
    admin.set_status(pid, "HIDDEN")


def test_the_operator_hears_about_the_queue():
    """Every way of filing something asks for a message, a refused one does
    not, a burst is one message, and it carries no word of what was filed."""
    from unittest.mock import patch
    import httpx

    c = TestClient(main.app)
    pid = c.post("/api/posts", json={"value": "8118", "title": "a private matter"}).json()["id"]
    oid = c.post("/api/origins", json={"name": "Notified", "origin": "Notify", "author": "asker"}).json()["id"]
    body = {"reason": "OTHER", "detail": "my number is 555-0100", "author": "asker"}
    paths = [f"/api/{kind}/{n}/{what}" for kind, n in (("posts", pid), ("origins", oid))
             for what in ("report", "delete-request")]
    with patch.object(notify, "filed") as filed:
        for i, path in enumerate(paths, 1):
            assert c.post(path, json=body).status_code == 201, path
            assert filed.call_count == i, path
            assert c.post(path, json=body).status_code == 409
            assert filed.call_count == i, "a refused one was announced"

    timers, sent = [], []

    class FakeTimer:
        def __init__(self, delay, fn):
            timers.append((delay, fn))

        def start(self):
            pass

    def post(url, json, timeout):
        sent.append(json)
        return httpx.Response(answer, request=httpx.Request("POST", url))

    answer = 200
    with patch.object(notify, "Timer", FakeTimer), patch.object(httpx, "post", post), \
         patch.object(notify, "_next", 0.0), patch.object(notify, "_pending", False), \
         patch.object(notify.logging, "error") as error:
        notify.filed()
        assert not timers, "no webhook is set and something was still scheduled"
        with patch.object(notify, "WEBHOOK", "https://hooks.slack.com/services/hush"):
            notify.filed()
            notify.filed()
            assert [d for d, _ in timers] == [0], "a burst is one message"
            timers[0][1]()
            con = db.connect()
            n = notify.waiting(con)
            con.close()
            assert n["reports_open"] and n["requests_pending"] and n["origin_flags_open"] >= 2
            text = sent[0]["text"]
            assert f"{n['origin_flags_open']} origin flags" in text and text.endswith("/admin/")
            for word in ("555", "private", "asker", "8118", "Notif"):
                assert word not in text, word
            notify.filed()
            assert 0 < timers[1][0] <= notify._GAP, "the second did not wait its turn"
            answer = 404
            timers[1][1]()
            assert error.called and "hush" not in str(error.call_args), "the URL is a secret"
            answer = 200
            with patch.object(notify, "waiting", return_value=dict.fromkeys(n, 0)):
                timers[1][1]()
            assert len(sent) == 2, "a queue already answered was announced"
        with patch.object(notify, "WEBHOOK", "https://discord.com/api/webhooks/1/hush"):
            timers[1][1]()
            assert list(sent[-1]) == ["content"]
    admin.set_status(pid, "HIDDEN")


def test_events_log_every_write():
    """The log is the activity feed, the audit trail and the spam evidence at
    once, so every write that changes something has to land in it -- and the
    reads must not, or a page view would be the loudest thing in the table.
    """
    c = TestClient(main.app)
    before = len(_events())
    # a user agent of its own: TestClient sends "testclient" as both the client
    # address and the UA, so the two hashes would match for a reason that has
    # nothing to do with the code
    p = c.post("/api/posts", json={"value": "1123", "title": "Fibonacci-ish",
                                   "author": "leonardo"},
               headers={"user-agent": "namba-test/1.0"}).json()
    pid = p["id"]
    other = c.post("/api/posts", json={"value": "1124", "title": "one along"}).json()
    c.patch(f"/api/posts/{pid}", json={"title": "Fibonacci", "author": "pisa"})
    c.put(f"/api/posts/{pid}/translations",
          json={"lang": "Latin", "title": "Fibonacci", "body": "", "author": "pisa"})
    c.post(f"/api/posts/{pid}/comments", json={"body": "1 1 2 3", "author": "ada"})
    c.post(f"/api/posts/{pid}/links", json={"other_id": other["id"]})
    c.post(f"/api/posts/{pid}/like")        # a write, and deliberately not logged
    c.get(f"/api/posts/{pid}")              # reads log nothing at all
    c.get("/api/numbers")
    c.get(f"/api/posts/{pid}/revisions")

    mine = [r for r in _events(target_id=pid) if r["target_type"] == "post"]
    assert [r["action"] for r in mine] == [
        "CREATE", "EDIT", "TRANSLATE", "COMMENT", "LINK"], [r["action"] for r in mine]
    assert len(_events()) == before + 6, "a read or a like reached the table"

    create, edit, translate, comment, link = mine
    assert create["actor"] == "leonardo", create
    assert json.loads(create["meta"])["value"] == "1123"
    assert create["revision_id"] is None, "a create has no prior state to point at"
    assert json.loads(translate["meta"])["lang"] == "Latin"
    assert comment["revision_id"] is None, "a comment takes no snapshot"
    assert json.loads(link["meta"])["other"] == other["id"]

    # "who did this" and "what it was before" are one join apart, which is the
    # whole reason a revision id is on the row
    assert edit["revision_id"], "an edit did not point at the snapshot it pushed"
    con = db.connect()
    try:
        was = con.execute("SELECT snapshot FROM revisions WHERE id = ?",
                          (edit["revision_id"],)).fetchone()
    finally:
        con.close()
    assert json.loads(was["snapshot"])["title"] == "Fibonacci-ish"

    # no address reaches the table, in any column, ever
    assert len(create["ip_hash"]) == 64 and len(create["ua_hash"]) == 64
    assert create["ip_hash"] != create["ua_hash"], "one hash is doing both jobs"
    assert "testclient" not in " ".join(
        str(v) for r in _events() for v in r.values() if v is not None), \
        "the raw client address reached the table"

    # A write that wrote nothing leaves nothing. Both of these used to record
    # anyway: the unlink appended an UNLINK row for a link that was never
    # there, and the untranslate committed its snapshot before raising the 404,
    # so a 404 grew the edit history by one. `events` is append-only and
    # `revisions` is what a restore reaches for, so neither is a table to leave
    # a record of nothing in -- and the abuse view counts those event rows as
    # this client's writes.
    quiet = _events()[-1]["id"]
    revs_before = len(c.get(f"/api/posts/{pid}/revisions").json())
    assert c.delete(f"/api/posts/{pid}/links/{other['id']}").status_code == 200
    assert c.delete(f"/api/posts/{pid}/links/{other['id']}").status_code == 200
    assert c.delete(f"/api/posts/{pid}/translations/999999").status_code == 404
    assert len(c.get(f"/api/posts/{pid}/revisions").json()) == revs_before, \
        "a 404 left a revision behind"
    after = [r["action"] for r in _events() if r["id"] > quiet]
    assert after == ["UNLINK"], after

    # nothing has told this visitor apart from any other yet
    assert create["client_hash"] is None

    # the document is where the cookie is set, so that a page load sets it once
    # rather than once per asset
    assert events.COOKIE not in c.cookies
    assert c.get(f"/p/{pid}").cookies[events.COOKIE]
    c.post(f"/api/posts/{pid}/comments", json={"body": "and now with a cookie"})
    tagged = _events(action="COMMENT")[-1]
    assert tagged["client_hash"] and tagged["client_hash"] != tagged["ip_hash"]
    admin.set_status(pid, "HIDDEN")
    admin.set_status(other["id"], "HIDDEN")


def test_client_secret_is_durable():
    """A key that changed on restart would void every stored block and orphan
    every hash in events without one thing failing loudly, so it is written
    beside the database rather than left to an environment variable somebody
    forgets. It belongs in the backup with the database."""
    assert events.SECRET == events._secret(), "a second read produced another key"
    assert oct(os.stat(events.SECRET_PATH).st_mode)[-3:] == "600", "world-readable"

    # and it is the whole reason the hash is not just the address in disguise:
    # under another install's key the same address is another hash
    here = events._hash("203.0.113.9")
    was = events.SECRET
    try:
        events.SECRET = b"another install entirely"
        assert events._hash("203.0.113.9") != here, "the key is not in the hash"
    finally:
        events.SECRET = was
    assert events._hash("203.0.113.9") == here


def test_grouping():
    """Localized separators are a way of writing the number, never part of it."""
    assert grouped_value("1000", True) == "1,000"
    assert grouped_value("1000", False) == "1000"
    assert grouped_value("299792458", True) == "299,792,458"
    assert grouped_value("100", True) == "100", "no thousand to separate"
    assert grouped_value("1234.5678", True) == "1,234.5678", "only the whole part"
    assert grouped_value("1000.5", True, "de") == "1.000,5"
    assert grouped_value("1000.5", False, "de") == "1000,5"
    assert grouped_value("1000.5", True, "fr") == "1\u202f000,5"
    assert grouped_value("1000.5", False, "fr") == "1000,5"
    # nothing that is not a plain number is touched
    for odd in ("10:04PM", "11/22/63", "9\u00be", "80/20", "UFO"):
        assert grouped_value(odd, True) == odd, odd

    c = TestClient(main.app)
    # 1000 and 1,000 are one number at one address, whatever the box says --
    # a separator never reaches the column, or /n/1000 and /n/1%2C000 become
    # two pages about it
    typed = c.post("/api/posts", json={"value": "1,000", "title": "a grand",
                                       "grouped": True}).json()
    assert typed["value"] == "1000", typed["value"]
    assert typed["format"] == "INTEGER" and typed["sort_key"] == 1000.0
    assert typed["bucket"] == "1000"

    # ...including with the box off. Typing the commas is how you ask for
    # them, so the flag follows rather than the separator being swallowed.
    off = c.post("/api/posts", json={"value": "1,000", "title": "typed it out"}).json()
    assert off["value"] == "1000" and off["format"] == "INTEGER", off
    assert off["grouped"] is True, "the typed separators were thrown away"
    assert len(c.get("/api/posts", params={"value": "1000"}).json()) == 2, \
        "the two spellings did not land on the same number"

    # German and French UI punctuation reaches the same canonical value too.
    # The locale is input grammar only and never comes back as entry content.
    german = c.post("/api/posts", json={
        "value": "1.000,5", "number_locale": "de", "title": "de spelling",
    }).json()
    assert german["value"] == "1000.5" and german["grouped"] is True, german
    french = c.post("/api/posts", json={
        "value": "1\u202f000,5", "number_locale": "fr", "title": "fr spelling",
    }).json()
    assert french["value"] == "1000.5" and french["grouped"] is True, french
    ungrouped_de = c.post("/api/posts", json={
        "value": "1000,5", "number_locale": "de", "title": "decimal comma",
    }).json()
    assert ungrouped_de["value"] == "1000.5" and ungrouped_de["grouped"] is False

    # a comma that is not a thousands separator is left alone
    for odd in ("1,2,3", "12,34", "Apollo,11"):
        assert c.post("/api/posts", json={"value": odd, "title": odd}
                      ).json()["value"] == odd, odd
    admin.set_status(off["id"], "HIDDEN")

    def row(**params):
        nums = c.get("/api/numbers", params={"format": "INTEGER", **params}).json()
        return next(n for n in nums if n["value"] == "1000")

    # one entry, and it asked for separators
    assert row()["grouped"] is True

    # a second entry that did not: the row falls back to the plain form, since
    # that is the one nobody had to opt into
    plain = c.post("/api/posts", json={"value": "1000", "title": "no commas"}).json()
    assert row()["grouped"] is False

    # and it comes back once the disagreement goes -- an entry taken off the
    # wiki gets no vote on how its number is written
    admin.set_status(plain["id"], "HIDDEN")
    assert row()["grouped"] is True

    # the preference survives an edit that never mentions it, and a restore
    c.patch(f"/api/posts/{typed['id']}", json={"title": "a grand, renamed"})
    assert c.get(f"/api/posts/{typed['id']}").json()["grouped"] is True
    c.patch(f"/api/posts/{typed['id']}", json={"grouped": False})
    assert c.get(f"/api/posts/{typed['id']}").json()["grouped"] is False
    rev = c.get(f"/api/posts/{typed['id']}/revisions").json()[0]
    back = c.post(f"/api/posts/{typed['id']}/revisions/{rev['id']}/restore").json()
    assert back["grouped"] is True

    # and the share card reads the number the way the entry asks for it
    assert "<title>1,000 — " in c.get(f"/p/{typed['id']}").text
    de_page = c.get(
        f"/p/{german['id']}", headers={"Accept-Language": "de-DE,de;q=0.9"},
    )
    assert "<title>1.000,5 — de spelling · Namba</title>" in de_page.text
    assert de_page.headers["vary"] == "Accept-Language, Cookie"
    # An explicit UI choice wins over a browser default on a later refresh.
    c.cookies.set("namba_ui_locale", "fr")
    fr_page = c.get(
        f"/p/{french['id']}", headers={"Accept-Language": "de-DE"},
    ).text
    assert "<title>1\u202f000,5 — fr spelling · Namba</title>" in fr_page
    c.cookies.delete("namba_ui_locale")


def test_password_hashing():
    """stdlib scrypt, and the parameters travel inside the hash so that raising
    them later leaves every existing password working."""
    h = auth.hash_password("correct horse battery staple")
    assert h.startswith(f"scrypt${auth.N}${auth.R}${auth.P}$")
    assert auth.verify("correct horse battery staple", h)
    assert not auth.verify("correct horse battery stapl", h)
    assert "correct" not in h and "staple" not in h

    # salted, so the same password twice is not the same row
    assert h != auth.hash_password("correct horse battery staple")

    # a stored value this cannot parse is a no, never a 500 -- it is reached
    # with whatever is in the column, and the column is not always trustworthy
    for junk in ("", "$", "scrypt$x$8$1$aa$bb", "bcrypt$2$8$1$aa$bb", "aaaa"):
        assert auth.verify("anything", junk) is False, junk

    # and it reads its own parameters back rather than assuming today's
    cheap = auth.hash_password("x" * 12).replace(f"scrypt${auth.N}$", "scrypt$1024$")
    assert not auth.verify("x" * 12, cheap), "the stored cost was ignored"

    # RFC 6238's first SHA-1 vector. The RFC prints eight digits; the admin
    # login uses the conventional six over the same HOTP calculation.
    secret = b"12345678901234567890"
    assert auth.hotp(secret, 59 // 30, digits=8) == "94287082"


def test_totp_enrollment_requires_terminal_output():
    """Reject redirected streams before accessing an account or deriving a key."""
    import io
    import runpy
    import sys
    from unittest.mock import patch

    for input_tty, output_tty in ((True, False), (False, True), (False, False)):
        stdin, stdout = io.StringIO(), io.StringIO()
        with patch.object(stdin, "isatty", return_value=input_tty), \
             patch.object(stdout, "isatty", return_value=output_tty), \
             patch.object(sys, "stdin", stdin), \
             patch.object(sys, "stdout", stdout), \
             patch.object(sys, "argv", [admin.__file__, "totp-enroll", "cli@namba.test"]), \
             patch.object(db, "connect") as connect, \
             patch.object(auth, "totp_setup_key") as setup_key:
            try:
                runpy.run_path(admin.__file__, run_name="__main__")
            except SystemExit as exc:
                assert "requires interactive stdin and stdout" in str(exc)
            else:
                raise AssertionError("enrollment accepted a redirected stream")
            connect.assert_not_called()
            setup_key.assert_not_called()
            assert stdout.getvalue() == ""


def test_admin_accounts():
    """The only login in the wiki. Readers still have none: there is no signup
    route to find, and the account this uses can only have come from a shell."""
    c = TestClient(main.app)
    email = "keeper@namba.test"
    admin.add_admin(email, "a long enough password")

    # A password is never sufficient, including during the migration from the
    # old account rows. Enrollment is a shell operation, not a public setup UI.
    not_ready = c.post("/api/admin/login",
                       json={"email": email, "password": "a long enough password"})
    assert not_ready.status_code == 403
    assert auth.SESSION_COOKIE not in c.cookies
    assert "totp-enroll" in not_ready.json()["detail"]

    def sign_in():
        """Five attempts a minute is the point of the limiter and a nuisance to a
        test that signs in six times, so the window is cleared rather than
        widened -- the limit itself is asserted at the end."""
        return _totp_login(c, email, "a long enough password")

    # nothing is gated by guesswork -- with no cookie it is 401, not an empty body
    assert c.get("/api/admin/me").status_code == 401

    # there is no route that makes an account, whatever it is called
    for path in ("/api/admin/signup", "/api/admin/register", "/api/admin/admins"):
        assert c.post(path, json={"email": "x@y.test", "password": "z" * 12}
                      ).status_code in (401, 404, 405), path

    assert c.post("/api/admin/login",
                  json={"email": email, "password": "wrong entirely"}
                  ).status_code == 401
    assert c.post("/api/admin/login",
                  json={"email": "nobody@namba.test", "password": "wrong entirely"}
                  ).json()["detail"] == "wrong email or password", \
        "the message told a stranger which addresses exist"

    # each refusal is a row that says whose account and how far it got, with
    # no word of what was typed; a refused sign-in is nobody's decision
    def failed():
        return [(json.loads(e["meta"])["why"], e["target_id"])
                for e in _events(action="LOGIN_FAILED")]
    me = _events(action="LOGIN_FAILED")[-2]["target_id"]
    assert me and failed()[-3:] == [("enrollment", me), ("password", me), ("account", None)]
    for e in _events(action="LOGIN_FAILED"):
        assert e["admin_id"] is None and len(e["ip_hash"]) == 64
        assert "nobody" not in str(e) and "wrong entirely" not in str(e) and email not in str(e)

    # Password success creates an opaque, short-lived challenge and still no
    # session. A wrong code cannot exchange it; a valid unused counter can.
    setup, at = _enroll_totp(email)
    auth._attempts.clear()
    auth._mfa_attempts.clear()
    begun = c.post("/api/admin/login",
                   json={"email": email, "password": "a long enough password"})
    assert begun.status_code == 202, begun.text
    challenge = begun.json()["challenge"]
    assert auth.SESSION_COOKIE not in c.cookies
    con = db.connect()
    try:
        challenge_rows = [dict(r) for r in con.execute(
            "SELECT * FROM admin_login_challenges")]
    finally:
        con.close()
    assert challenge not in [r["token_hash"] for r in challenge_rows]
    assert challenge_rows[-1]["token_hash"] == auth._token_hash(challenge)
    assert c.post("/api/admin/login/totp",
                  json={"challenge": challenge, "code": "000000"}).status_code == 401
    assert failed()[-1] == ("code", me)
    code = auth.totp_code(setup["admin_id"], setup["generation"],
                          at=at + auth.TOTP_STEP)
    got = c.post("/api/admin/login/totp",
                 json={"challenge": challenge, "code": code})
    assert got.status_code == 200, got.text
    assert got.json()["role"] == "SUPER_ADMIN", "the first account has to be able " \
                                               "to create the second"
    assert c.get("/api/admin/me").json()["email"] == email

    # the cookie the browser cannot read, and the token the database does not hold
    token = c.cookies[auth.SESSION_COOKIE]
    jar = got.headers["set-cookie"]
    assert "httponly" in jar.lower() and "samesite=strict" in jar.lower(), jar
    con = db.connect()
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM admin_sessions")]
    finally:
        con.close()
    assert token not in [r["token_hash"] for r in rows], "the token is stored in clear"
    assert rows[-1]["token_hash"] == auth._token_hash(token)
    assert len(rows[-1]["ip_hash"]) == 64

    # signing in is an audit row like any other decision
    assert _events(action="ADMIN_LOGIN")[-1]["admin_id"] == c.get("/api/admin/me").json()["id"]

    # logging out kills the row, not just the browser's copy of it
    assert c.post("/api/admin/logout").status_code == 200
    assert c.get("/api/admin/me").status_code == 401
    c.cookies.set(auth.SESSION_COOKIE, token)
    assert c.get("/api/admin/me").status_code == 401, "the old token still worked"
    c.cookies.clear()

    # A TOTP counter is accepted once even if a fresh password challenge is
    # obtained while the six digits are still on screen.
    auth._attempts.clear()
    auth._mfa_attempts.clear()
    replay = c.post("/api/admin/login",
                    json={"email": email, "password": "a long enough password"})
    assert replay.status_code == 202
    assert c.post("/api/admin/login/totp",
                  json={"challenge": replay.json()["challenge"], "code": code}
                  ).status_code == 401
    assert c.get("/api/admin/me").status_code == 401

    # a revoked account loses its live sessions on the next request, which is
    # the whole reason this is a session table and not a signed token
    sign_in()
    assert c.get("/api/admin/me").status_code == 200
    admin.set_active(email, False)
    assert c.get("/api/admin/me").status_code == 401
    c.cookies.clear()
    assert sign_in().status_code == 401, "a revoked account could still sign in"

    # ...and the join is what does that, not the tidy-up beside it. set_active
    # deletes the live sessions too, which would hide a session lookup that had
    # stopped checking -- so this revokes the column alone and asks again.
    admin.set_active(email, True)
    sign_in()
    assert c.get("/api/admin/me").status_code == 200
    con = db.connect()
    with con:
        con.execute("UPDATE admins SET active = 0 WHERE email = ?", (email,))
    con.close()
    assert c.get("/api/admin/me").status_code == 401, \
        "the session lookup is not checking whether the account is still live"
    con = db.connect()
    with con:
        con.execute("UPDATE admins SET active = 1 WHERE email = ?", (email,))
    con.close()
    c.cookies.clear()

    # a password change does the same: a change that leaves the old cookie
    # working is not a change
    sign_in()
    assert c.get("/api/admin/me").status_code == 200
    admin.set_password(email, "an entirely different one")
    assert c.get("/api/admin/me").status_code == 401
    c.cookies.clear()

    # five attempts a minute, against the write limiter's twenty
    auth._attempts.clear()
    codes = [c.post("/api/admin/login", json={"email": email, "password": "no"}
                    ).status_code for _ in range(auth.LOGIN_LIMIT + 1)]
    assert codes[-1] == 429, codes
    auth._mfa_attempts.clear()

    # and the dict it counts in does not keep every address that ever knocked.
    # Nothing expired a *key* before this, only the timestamps inside one, so a
    # long-lived worker grew one entry per client for good. A live client keeps
    # its count across the sweep; a stale one is rebuilt if it ever comes back.
    #
    # The ceiling is lowered for the check rather than filled up to -- the same
    # move the suite makes with main.WRITE_LIMIT at the top of the file. Filling
    # to it would make this test allocate whatever the constant happens to say,
    # which is a thing somebody would raise one day and not think about.
    # Stale is an hour before now rather than the constant 1.0 that used to sit
    # here: monotonic() counts from boot, and a CI runner fresh from its image
    # read 56 seconds, which put 1.0 inside the sixty-second window and kept it.
    stale = time.monotonic() - 3600
    for mod in (auth, main):
        was, mod.KEEP_CLIENTS = mod.KEEP_CLIENTS, 2
        try:
            seen = auth._attempts if mod is auth else main._writes
            seen.clear()
            seen.update({f"stale{i}": [stale] for i in range(3)})
            if mod is auth:
                auth.limit_login("live")
            else:
                c.post("/api/posts", json={"value": "77", "title": "after a sweep"})
            assert len(seen) == 1, (mod.__name__, dict(seen))
        finally:
            mod.KEEP_CLIENTS = was
            (auth._attempts if mod is auth else main._writes).clear()

    # and the wide-open CORS cannot carry any of this: without credentials a
    # browser will not send the cookie cross-origin, which is the layer under
    # SameSite=Strict. Turning this on would undo both at once.
    cors = next(m for m in main.app.user_middleware
                if m.cls.__name__ == "CORSMiddleware")
    assert not cors.kwargs.get("allow_credentials"), \
        "allow_credentials would hand the admin session to any origin"

    # ...and the JSON content type is not a layer under SameSite for the admin
    # session either way: the preflight below is refused now (see
    # test_cross_site_writes_are_refused), and a refused preflight only stops a
    # browser. What protects the admin cookie is the two lines above.
    pre = c.options("/api/admin/posts/1/status", headers={
        "origin": "https://evil.test",
        "access-control-request-method": "POST",
        "access-control-request-headers": "content-type",
    })
    assert pre.status_code == 400, pre.status_code

    admin.set_active(email, False)


def test_cross_site_writes_are_refused():
    """The API is readable from any origin and writable from this one.

    Every guard on the public half counts per IP hash, which assumes an
    attacker has few addresses. A page on another site that writes to this
    API through its visitors' browsers has every one of their addresses, and a
    block aimed at it lands on the visitors. Two layers close that, because
    a browser has two ways to send a cross-origin write:

    * a JSON body carries a content type that forces a preflight, and CORS
      answers a preflight for anything but a read with 400;
    * a body with no content type, or a multipart form, is a "simple request"
      and never preflights -- so `guard` refuses `Sec-Fetch-Site: cross-site`,
      which every current browser attaches and nothing else does.

    Neither touches a client that is not a browser: curl sends no
    Sec-Fetch-Site and does not preflight, which is what "open, no key" means.
    """
    c = TestClient(main.app)
    origin = {"origin": "https://evil.test"}

    # reads are open to every origin, preflighted or not
    pre = c.options("/api/posts", headers={**origin,
                                           "access-control-request-method": "GET"})
    assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "*"
    got = c.get("/api/posts", headers=origin)
    assert got.status_code == 200 and got.headers["access-control-allow-origin"] == "*"

    # a preflight for a write is refused, whatever the route
    for method, path in (("POST", "/api/posts"), ("PATCH", "/api/posts/1"),
                         ("PUT", "/api/posts/1/translations"),
                         ("DELETE", "/api/posts/1/like"), ("POST", "/api/upload")):
        pre = c.options(path, headers={**origin, "access-control-request-method": method,
                                       "access-control-request-headers": "content-type"})
        # a browser fails the preflight on the status alone; the header says
        # which methods this API will ever grant an origin, and it is reads
        assert pre.status_code == 400, (method, path, pre.status_code)
        assert method not in pre.headers.get("access-control-allow-methods", ""), \
            (method, path, pre.headers.get("access-control-allow-methods"))

    # the simple-request path: a browser says where the request came from,
    # and a write from another site is refused before the limiter counts it
    body = {"value": "5", "title": "from somewhere else"}
    for site in ("cross-site",):
        r = c.post("/api/posts", json=body, headers={"sec-fetch-site": site})
        assert r.status_code == 403, (site, r.status_code, r.text)
    for site in ("same-origin", "same-site", "none"):
        r = c.post("/api/posts", json=body, headers={"sec-fetch-site": site})
        assert r.status_code == 201, (site, r.status_code, r.text)
    # ...and a client that says nothing -- curl, a script -- is still welcome
    assert c.post("/api/posts", json=body).status_code == 201
    # the refusal is the guard's, so it reaches every write the guard does
    up = c.post("/api/upload", files={"file": ("x.png", b"\x89PNG", "image/png")},
                headers={"sec-fetch-site": "cross-site"})
    assert up.status_code == 403, up.status_code
    assert c.get("/api/posts", headers={"sec-fetch-site": "cross-site"}).status_code == 200, \
        "reads are never refused; the wiki is open"


def test_admin_content_and_dashboard():
    """The operator's own reads: the one list in the codebase that shows hidden
    entries, the diff, and the counters over the top of them."""
    c = TestClient(main.app)
    ops = _operator(TestClient(main.app))

    # every one of them is behind the login
    cold = TestClient(main.app)
    for path in ("/api/admin/operations", "/api/admin/stats", "/api/admin/activity", "/api/admin/posts",
                 "/api/admin/posts/1", "/api/admin/posts/1/revisions",
                 "/api/admin/posts/1/diff?a=live", "/api/admin/abuse",
                 "/api/admin/admins", "/api/admin/deployments"):
        assert cold.get(path).status_code == 401, path

    c.get("/api/posts/987654?secret=never-log-this")
    c.get("/assets/app.js")
    metrics = ops.get("/api/admin/operations")
    assert metrics.headers["cache-control"] == "no-store"
    assert "never-log-this" not in metrics.text and "987654" not in str(
        [r["route"] for r in metrics.json()["rows"]])
    asset, missing = metrics.json()["rows"][:2]
    assert asset["route"] == "/assets/*" and "immutable" in asset["cache"]
    assert asset["size"] > 0 and asset["ms"] >= asset["headers_ms"]
    assert missing["status"] == 404 and missing["route"].startswith("/api/posts/")

    # the container's own probe is not traffic; it takes both halves to be one
    def recorded():
        return ops.get("/api/admin/operations").json()["until"]
    probe = {"user-agent": "Python-urllib/3.13"}
    local = TestClient(main.app, client=("127.0.0.1", 50000))
    before = recorded()
    local.get("/api/tags", headers=probe)
    assert recorded() == before, "a health check was recorded as a request"
    local.get("/api/tags")
    c.get("/api/tags", headers=probe)
    assert recorded() == before + 2, "a real request was taken for a health check"
    # both halves can be forged, so looking like the probe hides nothing else
    local.get("/api/admin/stats", headers=probe)
    local.post("/api/tags", headers=probe)
    assert recorded() == before + 4, "a forged health check hid a refused request"

    p = c.post("/api/posts", json={
        "value": "1969", "title": "Moon landing", "body": "One small step.\nTwo.",
        "tags": ["space"], "author": "armstrong"}).json()
    pid = p["id"]
    # the clock is stubbed a minute on, because "edited today" is
    # updated_at <> created_at and now() has second resolution: a create and an
    # edit inside one tick are indistinguishable, which is right in the column
    # and useless in a test
    later = (datetime.now(timezone.utc) + timedelta(minutes=1)
             ).isoformat(timespec="seconds")
    real, main.now = main.now, lambda: later
    try:
        c.patch(f"/api/posts/{pid}", json={
            "title": "Moon landings", "body": "One small step.\nTwo.\nAnd a third.",
            "value": "1970", "grouped": True, "tags": ["space", "history"],
            "in_memoriam": True, "year": 1969, "author": "vandal"})
    finally:
        main.now = real
    assert ops.get("/api/admin/stats").json()["edited_today"] >= 1, \
        "an edit a minute after the create did not count as one"

    # the content table shows hidden entries, which is the point of it
    admin.set_status(pid, "HIDDEN")
    rows = ops.get("/api/admin/posts", params={"q": "Moon"}).json()
    mine = next(r for r in rows["rows"] if r["id"] == pid)
    assert mine["status"] == "HIDDEN" and mine["author"] == "armstrong"
    assert mine["edited_by"] == "vandal"
    assert mine["in_memoriam"] == 1 and mine["on_this_day"] == 0 \
        and mine["year"] == 1969, \
        "the content table cannot say an entry is In Memoriam, or which year"
    assert mine["open_reports"] == 0 and mine["pending_requests"] == 0
    # the operator's search escapes LIKE's wildcards too -- same helper, and
    # this is the box an operator hunts a specific entry in
    assert ops.get("/api/admin/posts", params={"q": "_"}).json()["total"] == 0
    assert not any(r["id"] == pid for r in ops.get(
        "/api/admin/posts", params={"status": "ACTIVE"}).json()["rows"])
    assert ops.get("/api/admin/posts", params={"status": "NONSENSE"}
                   ).status_code == 422

    # ...and so does the detail read, using hidden=True like other admin handlers
    assert c.get(f"/api/posts/{pid}").status_code == 404
    full = ops.get(f"/api/admin/posts/{pid}").json()
    assert full["title"] == "Moon landings" and full["revision_count"] == 1
    assert full["reports"] == [] and full["requests"] == []
    assert full["in_memoriam"] is True and full["on_this_day"] is False \
        and full["year"] == 1969
    admin.set_status(pid, "ACTIVE")

    # FLAGGED is a count and not a column: it moves when the reports do
    _visitor(pid).post(f"/api/posts/{pid}/report", json={"reason": "VANDALISM"})
    flagged = ops.get("/api/admin/posts", params={"flagged": "true"}).json()["rows"]
    assert pid in [r["id"] for r in flagged]
    assert next(r for r in flagged if r["id"] == pid)["open_reports"] == 1
    assert next(r for r in flagged if r["id"] == pid)["status"] == "ACTIVE", \
        "a report changed the entry's stored status"
    ops.post(f"/api/admin/reports/{pid}/decide", json={"decision": "IGNORE"})
    assert pid not in [r["id"] for r in ops.get(
        "/api/admin/posts", params={"flagged": "true"}).json()["rows"]], \
        "the badge outlived the report, which is why it is not a column"

    # every revision, numbered in reading order, with the action beside it and
    # without the snapshots
    revs = ops.get(f"/api/admin/posts/{pid}/revisions").json()
    assert [r["number"] for r in revs] == [1] and revs[0]["action"] == "EDIT"
    assert revs[0]["title"] == "Moon landing", "the snapshot's title, not today's"
    assert len(revs[0]["ip_hash"]) == 64
    assert "snapshot" not in revs[0], "fifty whole entries would come down the wire"

    # the diff answers fields and body apart, which is the readable way round
    d = ops.get(f"/api/admin/posts/{pid}/diff",
                params={"a": revs[0]["id"], "b": "live"}).json()
    changed = {f["name"]: (f["before"], f["after"]) for f in d["fields"]}
    assert changed["value"] == ("1969", "1970"), changed
    assert changed["title"] == ("Moon landing", "Moon landings")
    assert changed["grouped"] == (False, True)
    # the two the fold reads are content, so an operator can see them move
    assert changed["in_memoriam"] == (False, True), changed
    assert changed["year"] == (None, 1969), changed
    assert "body" not in changed, "a body change belongs in the body diff"
    assert "edited_by" not in changed, \
        "every edit changes edited_by, so a row for it says nothing"
    # ...and author is in the field list for the opposite reason: it must never
    # change, so a row for it turning up at all is the tripwire
    assert "author" in admin_api.DIFF_FIELDS, "the byline tripwire went missing"
    assert {"sign": "+", "text": "And a third."} in d["body"]
    assert d["tags"] == {"before": ["space"], "after": ["history", "space"]}
    # A revision from before the dated-fold columns existed carries none of the keys, and
    # the diff has to read it the way apply_snapshot does -- as the column's
    # default -- or every old revision of every entry shows a flag that went
    # from nothing to False, which is a change nobody made.
    con = db.connect()
    try:
        with con:
            elder = json.loads(con.execute(
                "SELECT snapshot FROM revisions WHERE id = ?",
                (revs[0]["id"],)).fetchone()[0])
            for key in ("in_memoriam", "on_this_day", "year"):
                del elder[key]
            elder_id = con.execute(
                "INSERT INTO revisions (post_id, snapshot, author, at) VALUES (?,?,?,?)",
                (pid, json.dumps(elder), "first", db.now())).lastrowid
        same = ops.get(f"/api/admin/posts/{pid}/diff",
                       params={"a": elder_id, "b": revs[0]["id"]}).json()
        assert same["fields"] == [], same["fields"]
        # and gone again, so the numbering below is the entry's own history
        with con:
            con.execute("DELETE FROM revisions WHERE id = ?", (elder_id,))
    finally:
        con.close()
    assert ops.get(f"/api/admin/posts/{pid}/diff",
                   params={"a": "banana"}).status_code == 422
    assert ops.get(f"/api/admin/posts/{pid}/diff",
                   params={"a": "999999"}).status_code == 404

    # status is a route with an audit row, and the same route is the undo
    assert ops.post(f"/api/admin/posts/{pid}/status",
                    json={"status": "SHRUG"}).status_code == 422
    assert ops.post(f"/api/admin/posts/{pid}/status",
                    json={"status": "ACTIVE"}).status_code == 409, "already active"
    hid = ops.post(f"/api/admin/posts/{pid}/status",
                   json={"status": "HIDDEN", "note": "reverting a rewrite"})
    assert hid.json() == {"id": pid, "status": "HIDDEN", "was": "ACTIVE"}
    assert c.get(f"/api/posts/{pid}").status_code == 404
    assert _events(action="CONTENT_HIDE")[-1]["admin_id"]

    # an operator can revert a hidden entry, which the public route cannot reach
    assert c.post(f"/api/posts/{pid}/revisions/{revs[0]['id']}/restore"
                  ).status_code == 404
    # ...and reverting a *hidden* one has to work, or the operator is asked to
    # put the vandalism back on the wiki before they can undo it. snapshot()
    # reads through fetch_one, so hidden has to travel all the way down.
    reverted = ops.post(f"/api/admin/posts/{pid}/revisions/{revs[0]['id']}/restore",
                        json={"note": "the 1969 version was right"})
    assert reverted.status_code == 200, reverted.text
    back = reverted.json()
    assert back["value"] == "1969" and back["title"] == "Moon landing"
    assert back["author"] == "armstrong", "a revert took the byline"
    assert back["edited_by"] == "operator mod@namba.test"
    assert back["status"] == "HIDDEN", "a revert also un-hid it, which is two things"
    assert back["tags"] == ["space"]

    # ...and reverting added a revision rather than overwriting one
    after = ops.get(f"/api/admin/posts/{pid}/revisions").json()
    assert [r["number"] for r in after] == [2, 1]
    assert after[0]["title"] == "Moon landings", "the state it replaced"
    assert after[0]["action"] == "CONTENT_REVERT" and after[0]["by"] == "mod@namba.test"

    ops.post(f"/api/admin/posts/{pid}/status", json={"status": "ACTIVE"})

    # An operator can correct the number, and is the only one who can: the
    # wiki's own form keeps that field read-only, because /n/42 is a query on
    # this column and a stranger retyping it moves the entry to a page about
    # something else. The same edit is allowed here for the reason operators
    # exist at all -- it carries a name, a snapshot and a row in the log.
    assert TestClient(main.app).post(f"/api/admin/posts/{pid}/value",
                                     json={"value": "1971"}).status_code == 401
    ops.post(f"/api/admin/posts/{pid}/status", json={"status": "HIDDEN"})
    fixed = ops.post(f"/api/admin/posts/{pid}/value",
                     json={"value": "1,971", "note": "off by two"})
    assert fixed.status_code == 200, fixed.text
    fixed = fixed.json()
    # a separator never reaches the column, and typing one is still how the
    # display flag is asked for -- the same ungroup() the wiki's writes call
    assert fixed["value"] == "1971" and fixed["grouped"] is True
    assert fixed["format"] == "INTEGER" and fixed["sort_key"] == 1971.0
    assert fixed["author"] == "armstrong", "renumbering took the byline"
    assert fixed["edited_by"] == "operator mod@namba.test"
    assert fixed["status"] == "HIDDEN", \
        "a hidden entry is exactly the one whose number needs fixing"
    logged = _events(action="CONTENT_RENUMBER")[-1]
    assert logged["admin_id"] and json.loads(logged["meta"])["was"] == "1969"
    renumbered = ops.get(f"/api/admin/posts/{pid}/revisions").json()[0]
    assert renumbered["action"] == "CONTENT_RENUMBER"
    assert renumbered["value"] == "1969", \
        "the number it was is only recoverable because the snapshot came first"
    # The renumber is the one route that can move a date forward past a year
    # already on the row, and it asks the same question the two public writes
    # do -- or what it leaves behind is an entry every later public edit is
    # refused for (ADR-0029). The clock is held at midsummer 2000, when that
    # year's Christmas was still to come.
    deceased = c.post("/api/posts", json={"value": "01-01", "format": "CALENDAR",
                                          "title": "a person died", "in_memoriam": True,
                                          "year": 2000}).json()
    real = store.now
    try:
        store.now = lambda: "2000-06-01T00:00:00+00:00"
        moved = ops.post(f"/api/admin/posts/{deceased['id']}/value",
                         json={"value": "12-25", "format": "CALENDAR"})
        assert moved.status_code == 422 and "has not" in moved.text, moved.text
    finally:
        store.now = real
    assert c.get(f"/api/posts/{deceased['id']}").json()["value"] == "01-01", \
        "a refused renumber moved the entry anyway"
    # and once that Christmas has passed, the same move is a move
    moved = ops.post(f"/api/admin/posts/{deceased['id']}/value",
                     json={"value": "12-25", "format": "CALENDAR"}).json()
    assert (moved["value"], moved["year"]) == ("12-25", 2000), moved
    assert c.patch(f"/api/posts/{deceased['id']}",
                   json={"title": "a person's death, edited", "author": "x"}).status_code == 200
    ops.post(f"/api/admin/posts/{deceased['id']}/status", json={"status": "HIDDEN"})
    assert ops.post(f"/api/admin/posts/{pid}/value",
                    json={"value": "1971"}).status_code == 409
    assert ops.post(f"/api/admin/posts/{pid}/value",
                    json={"value": "1971", "format": "SHRUG"}).status_code == 422
    # ABBR and CALENDAR are claims about the value rather than ways of reading
    # it, so both are checked here too -- this route settles the format through
    # resolve_format for exactly that reason
    assert ops.post(f"/api/admin/posts/{pid}/value",
                    json={"value": "1971", "format": "ABBR"}).status_code == 422
    assert ops.post(f"/api/admin/posts/{pid}/value",
                    json={"value": "1971", "format": "CALENDAR"}).status_code == 422
    assert ops.post(f"/api/admin/posts/{pid}/value",
                    json={"value": "1-5", "format": "CALENDAR"}).status_code == 422
    # and so are INTEGER and DECIMAL, which are the claim that the value reads
    # as a number. The operator's route is not the way round that either: a
    # stored Inf is a key no list response can serialize.
    for bad in ("9 3/4", "inf"):
        assert ops.post(f"/api/admin/posts/{pid}/value",
                        json={"value": bad, "format": "INTEGER"}).status_code == 422, bad
    # Re-filing is this route's other job, and the panel is the only place it
    # can be done: an entry filed as a number moves into the calendar section
    # by an operator saying so, and the section follows the format.
    dated = ops.post(f"/api/admin/posts/{pid}/value",
                     json={"value": "12-25", "format": "CALENDAR"})
    assert dated.status_code == 200, dated.text
    assert dated.json()["value"] == "12-25", "a date is stored as the two pairs"
    assert (dated.json()["format"], dated.json()["sort_key"]) == ("CALENDAR", 1225.0)
    # ...and it moves back out, because auto-detect does not guess a date --
    # which is the one way this route can un-file one, and why the panel sends
    # the format it is showing rather than nothing
    back = ops.post(f"/api/admin/posts/{pid}/value", json={"value": "1969"})
    assert back.json()["format"] == "INTEGER", "auto-detect guessed a date"
    ops.post(f"/api/admin/posts/{pid}/status", json={"status": "ACTIVE"})

    # the counters, and the two that must not double-count each other
    st = ops.get("/api/admin/stats").json()
    assert st["entries"] >= 1 and st["numbers"] >= 1
    assert st["numbers"] <= st["entries"], "more numbers than entries filed under them"
    assert st["created_today"] >= 1
    # ...and the two do not double-count: a create is not an edit
    fresh = c.post("/api/posts", json={"value": "70009", "title": "brand new"}).json()
    st2 = ops.get("/api/admin/stats").json()
    assert st2["created_today"] == st["created_today"] + 1
    assert st2["edited_today"] == st["edited_today"], "a create counted as an edit"
    admin.set_status(fresh["id"], "HIDDEN")
    assert st["edits_24h"] >= 1 and st["writes_1h"] >= 1
    assert set(st) == {"numbers", "entries", "hidden", "created_today",
                       "edited_today", "requests_pending", "reports_open", "origin_flags_open",
                       "oldest_request", "oldest_report", "oldest_origin_flag",
                       "edits_24h", "writes_1h", "errors_24h", "failed_logins_24h", "blocked",
                       "comments"}, st
    # the two ages are NULL rather than 0 when nothing is waiting, because the
    # dashboard says "nothing waiting" and not "waiting since never"
    assert (st["oldest_report"] is None) == (st["reports_open"] == 0), st
    assert (st["oldest_request"] is None) == (st["requests_pending"] == 0), st
    assert (st["oldest_origin_flag"] is None) == (st["origin_flags_open"] == 0), st

    # activity and the audit log are the same rows read two ways
    both = ops.get("/api/admin/activity").json()
    mine_only = ops.get("/api/admin/activity", params={"kind": "admin"}).json()
    anon = ops.get("/api/admin/activity", params={"kind": "anon"}).json()
    # A visitor wrote, an operator decided, or neither: a crash and a refused
    # sign-in have no admin_id, and `anon` leaves both out.
    def crowd():
        return [r["writes"] for r in
                ops.get("/api/admin/abuse?least=1").json()["clients"]]
    was, writes = ops.get("/api/admin/stats").json(), crowd()
    auth._attempts.clear()
    for _ in range(2):
        cold.post("/api/admin/login", json={"email": "mod@namba.test", "password": "no"})
    auth._attempts.clear()
    st = ops.get("/api/admin/stats").json()
    assert st["failed_logins_24h"] == was["failed_logins_24h"] + 2
    assert st["writes_1h"] == was["writes_1h"], "a refused sign-in is not a write"
    assert crowd() == writes, "a refused sign-in was counted as abuse of the wiki"
    both = ops.get("/api/admin/activity").json()
    assert both["rows"][0]["target_email"] == "mod@namba.test"
    con = db.connect()
    try:
        errors = con.execute(
            "SELECT COUNT(*) FROM events WHERE action IN ('ERROR', 'LOGIN_FAILED')").fetchone()[0]
    finally:
        con.close()
    assert both["total"] == mine_only["total"] + anon["total"] + errors
    assert all(r["admin_id"] and r["by"] for r in mine_only["rows"])
    assert all(r["admin_id"] is None and r["action"] not in ("ERROR", "LOGIN_FAILED")
               for r in anon["rows"])
    assert ops.get("/api/admin/activity", params={"kind": "sideways"}
                   ).status_code == 422
    assert any(r["title"] for r in both["rows"] if r["target_type"] == "post")

    # ...and the log's five filters, which are what makes it a log rather than
    # a feed you page through until you find the row.
    def feed(**p):
        return ops.get("/api/admin/activity", params=p).json()

    edits = feed(action="EDIT")
    assert edits["total"] and all(r["action"] == "EDIT" for r in edits["rows"])
    # exact, not a substring: DELETE must not drag CONTENT_DELETE in with it
    assert not any(r["action"] == "CONTENT_DELETE" for r in feed(
        action="DELETE_REQUEST")["rows"])
    me = mine_only["rows"][0]["admin_id"]
    mine = feed(kind="admin", admin_id=me)
    assert mine["total"] and all(r["admin_id"] == me for r in mine["rows"])
    # an address, which is the read that turns "four reports" into "one person"
    a_hash = next(r["ip_hash"] for r in anon["rows"] if r["ip_hash"])
    by_ip = feed(ip_hash=a_hash)
    assert by_ip["total"] and all(r["ip_hash"] == a_hash for r in by_ip["rows"])
    assert feed(ip_hash="0" * 64)["total"] == 0
    # one entry's whole timeline, and the pair is asked for together because
    # target_id alone is post 1 and block 1 and admin 1 at once
    mixed = feed(target_id=pid)
    scoped = feed(target_type="post", target_id=pid)
    assert scoped["total"] and scoped["total"] <= mixed["total"]
    assert all(r["target_type"] == "post" and r["target_id"] == pid
               for r in scoped["rows"])
    # a window, and one narrow enough to exclude what a wide one includes
    assert feed(hours=24)["total"] >= feed(hours=24, action="EDIT")["total"]
    assert ops.get("/api/admin/activity", params={"hours": 0}).status_code == 422

    # the abuse view counts; it does not pretend to detect
    ab = ops.get("/api/admin/abuse", params={"minutes": 60, "least": 1}).json()
    assert ab["clients"] and ab["clients"][0]["writes"] >= 1
    top = ab["clients"][0]
    assert len(top["ip_hash"]) == 64 and top["creates"] + top["edits"] >= 1
    assert top["first_at"] <= top["last_at"] and "duplicates" in ab

    # the same paragraph under three numbers is what an advert looks like here
    advert = "Buy cheap watches online at example.test, free shipping worldwide"
    for v in ("70001", "70002", "70003"):
        c.post("/api/posts", json={"value": v, "title": f"watches {v}",
                                   "body": advert})
    dupes = ops.get("/api/admin/abuse", params={"least": 1}).json()["duplicates"]
    ad = next(d for d in dupes if d["said"].startswith("Buy cheap watches"))
    assert ad["entries"] == 3 and ad["titles"] == 3, ad

    # ...and a shared *title* is not evidence at all. Keying this on the title
    # was the first version and it put five entries called "Time" at the top of
    # the real wiki, which is the wiki working. Nobody writes the same forty
    # words about two different numbers by coincidence; plenty of people write
    # the same short title.
    for v in ("70011", "70012", "70013"):
        c.post("/api/posts", json={"value": v, "title": "Innocently Shared Title",
                                   "body": f"a different thing about {v} entirely"})
    said = [d["said"] for d in
            ops.get("/api/admin/abuse", params={"least": 1}).json()["duplicates"]]
    assert not any("different thing" in x for x in said), said

    # ...and neither is a shared *absence* of one. Five entries with no body all
    # share the empty string, which scored as maximum repetition in the second
    # version of this query.
    for v in ("70021", "70022", "70023"):
        c.post("/api/posts", json={"value": v, "title": "Bare"})
    said = ops.get("/api/admin/abuse", params={"least": 1}).json()["duplicates"]
    assert all(len(d["said"].strip()) > 20 for d in said), said

    for v in ("70001", "70002", "70003", "70011", "70012", "70013",
              "70021", "70022", "70023"):
        for x in c.get("/api/posts", params={"value": v}).json():
            admin.set_status(x["id"], "HIDDEN")
    admin.set_status(pid, "HIDDEN")


def test_admin_accounts_from_the_panel():
    """A super admin can make the next operator, and cannot lock the door from
    the inside."""
    plain_email, super_email = "plain@namba.test", "chief@namba.test"
    ops = _operator(TestClient(main.app), super_email, "SUPER_ADMIN")
    assert ops.get("/api/admin/me").json()["role"] == "SUPER_ADMIN"

    assert ops.post("/api/admin/admins",
                    json={"email": "nope", "password": "z" * 12}).status_code == 422
    assert ops.post("/api/admin/admins",
                    json={"email": plain_email, "password": "short"}
                    ).status_code == 422, "a twelve character floor, checked"
    made = ops.post("/api/admin/admins",
                    json={"email": plain_email, "password": "a fine long password"})
    assert made.status_code == 201, made.text
    plain_id = made.json()["id"]
    assert ops.post("/api/admin/admins",
                    json={"email": plain_email, "password": "a fine long password"}
                    ).status_code == 409

    # ...and the account works, without being able to change the list
    lesser = TestClient(main.app)
    auth._attempts.clear()
    assert _totp_login(lesser, plain_email, "a fine long password").json()["role"] == "ADMIN"
    assert lesser.get("/api/admin/admins").status_code == 200, \
        "who else can act here is not a secret from the people who can act here"
    assert lesser.post("/api/admin/admins",
                       json={"email": "third@namba.test", "password": "z" * 12}
                       ).status_code == 403
    assert lesser.post(f"/api/admin/admins/{plain_id}/active",
                       json={"active": False}).status_code == 403

    # the one door that must not close from inside. It is also the only check
    # needed: require_super means whoever is asking is a live super admin, so
    # revoking anybody else always leaves at least them -- there is no reachable
    # way to take the last one out from in here, and a check for it would read
    # as protection and never fire.
    me = ops.get("/api/admin/me").json()["id"]
    second = ops.post("/api/admin/admins",
                      json={"email": "deputy@namba.test", "password": "z" * 14,
                            "role": "SUPER_ADMIN"}).json()
    assert ops.post(f"/api/admin/admins/{me}/active",
                    json={"active": False}).status_code == 409, \
        "revoked itself while another super admin was there to catch it"
    assert ops.post(f"/api/admin/admins/{second['id']}/active",
                    json={"active": False}).status_code == 200
    assert ops.post(f"/api/admin/admins/{me}/active",
                    json={"active": False}).status_code == 409, \
        "revoked itself as the last one standing"
    assert ops.get("/api/admin/me").status_code == 200, "and is still signed in"

    # revoking somebody else kills their live session on the next request
    assert lesser.get("/api/admin/me").status_code == 200
    assert ops.post(f"/api/admin/admins/{plain_id}/active",
                    json={"active": False}).json()["active"] is False
    assert lesser.get("/api/admin/me").status_code == 401
    assert ops.post("/api/admin/admins/999999/active",
                    json={"active": True}).status_code == 404
    assert _events(action="ADMIN_DEACTIVATE")[-1]["admin_id"] == me
    admin.set_active(super_email, False)


def test_blocking():
    """A block is on a browser, not a person, and it stops writing only. There
    is nothing to gain from stopping somebody reading an open wiki."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "666", "title": "the vandal was here"}).json()
    pid = p["id"]
    vandal = _visitor(pid)
    vandal.post(f"/api/posts/{pid}/comments", json={"body": "and again"})
    ops = _operator(TestClient(main.app))

    # the hashes come from the record of something they did, which is the only
    # place an operator can get one -- a block follows from having read the log
    ip = _events(action="COMMENT")[-1]
    assert ip["client_hash"], "the visitor never got a cookie"

    assert ops.post("/api/admin/blocks",
                    json={"type": "carrier-pigeon", "target_hash": ip["ip_hash"]}
                    ).status_code == 422
    made = ops.post("/api/admin/blocks",
                    json={"type": "ip", "target_hash": ip["ip_hash"],
                          "reason": "twelve entries in a minute", "hours": 24})
    assert made.status_code == 201, made.text
    bid = made.json()["id"]
    assert made.json()["expires_at"], "a 24 hour block has to end"

    # writing is refused, and told why
    stopped = vandal.post("/api/posts", json={"value": "667", "title": "again"})
    assert stopped.status_code == 403, stopped.text
    assert "twelve entries" in stopped.json()["detail"]
    assert "Reading is unaffected" in stopped.json()["detail"]
    for call in (lambda: vandal.patch(f"/api/posts/{pid}", json={"title": "x"}),
                 lambda: vandal.post(f"/api/posts/{pid}/comments", json={"body": "hi"}),
                 lambda: vandal.post(f"/api/posts/{pid}/like"),
                 lambda: vandal.post(f"/api/posts/{pid}/report", json={"reason": "SPAM"}),
                 lambda: vandal.post("/api/upload", files={
                     "file": ("x.png", b"\x89PNG", "image/png")})):
        assert call().status_code == 403, "a write got through the block"

    # ...and reading is untouched, all of it
    assert vandal.get(f"/api/posts/{pid}").status_code == 200
    assert vandal.get("/api/numbers").status_code == 200
    assert vandal.get(f"/p/{pid}").status_code == 200

    # the operator's own routes do not go through guard, so blocking your own
    # address does not lock you out of the panel
    assert ops.get("/api/admin/blocks").json()["total"] >= 1

    # lifting is an edit, not a delete: "we blocked this and let it back in" is
    # a thing to be able to read
    assert ops.post("/api/admin/blocks/999999/lift").status_code == 404
    assert ops.post(f"/api/admin/blocks/{bid}/lift").json()["lifted"] is True
    assert ops.post(f"/api/admin/blocks/{bid}/lift").status_code == 404, "lifted twice"
    assert vandal.post(f"/api/posts/{pid}/like").status_code == 200
    lifted = next(b for b in ops.get("/api/admin/blocks",
                                     params={"live": "false"}).json()["rows"]
                  if b["id"] == bid)
    assert lifted["lifted_at"] and lifted["live"] == 0
    assert lifted["by"] == "mod@namba.test", "the block does not say who made it"

    # an expired block does not bite either
    con = db.connect()
    with con:
        con.execute("""INSERT INTO blocks (type, target_hash, reason, created_at,
                           created_by, expires_at) VALUES (?,?,?,?,?,?)""",
                    ("ip", ip["ip_hash"], "yesterday", db.now(), 1,
                     "2020-01-01T00:00:00+00:00"))
    con.close()
    assert vandal.post(f"/api/posts/{pid}/like").status_code == 200, "expired and still biting"

    # a block on the cookie catches the same person on another address, and
    # leaves everybody else alone
    ops.post("/api/admin/blocks", json={"type": "client", "hours": 1,
                                        "target_hash": ip["client_hash"]})
    assert vandal.post(f"/api/posts/{pid}/like").status_code == 403
    assert _visitor(pid).post(f"/api/posts/{pid}/like").status_code == 200, \
        "a cookie block caught somebody else"

    # both halves are audited
    assert _events(action="CLIENT_BLOCK")[-1]["admin_id"]
    assert _events(action="CLIENT_UNBLOCK")[-1]["admin_id"]
    # and the hash is not spelled out in full in the log line
    assert len(json.loads(_events(action="CLIENT_BLOCK")[-1]["meta"])["target"]) == 8

    con = db.connect()
    with con:
        con.execute("UPDATE blocks SET lifted_at = ? WHERE lifted_at IS NULL",
                    (db.now(),))
    con.close()
    admin.set_status(pid, "HIDDEN")


def test_bucket():
    for key, want in [
        (9, "1"), (9.99, "1"), (10, "10"), (99, "10"), (100, "100"),
        (999, "100"), (1000, "1000"), (9999, "1000"), (10000, "10000+"),
        (299792458, "10000+"), (None, None),
    ]:
        assert bucket_of(key) == want, f"bucket_of({key}) = {bucket_of(key)}, want {want}"
    # only integers get banded: 09:41 is 581 minutes, not a three-digit number
    assert bucket_of(581.0, "TIME") is None
    assert bucket_of(3.14, "DECIMAL") is None
    # an abbreviation is banded by its first letter or digit, off the value
    # and not the key it does not have: one band a letter to W, X-Z together,
    # and 0-9 last rather than first where ASCII would put it
    for value, want in [("UFO", "U"), ("ufo", "U"), ("X-ray", "X-Z"), ("Y2K", "X-Z"),
                        ("Zzz", "X-Z"), ("MP3", "M"), ("3M", "0-9"), (".NET", "N"),
                        ("COVID-19", "C"), ("", None)]:
        got = bucket_of(None, "ABBR", value)
        assert got == want, f"bucket_of(ABBR, {value!r}) = {got}, want {want}"
    assert bucket_of(42.0, "ABBR", "UFO") == "U", "the key had a say in a letter band"
    # a date is banded by its month, which comes back out of the key -- two
    # digits, so that no band of this index is spelled like an Integer one
    for raw, want in [("01-01", "01"), ("04-01", "04"), ("09-30", "09"),
                      ("10-04", "10"), ("12-25", "12"), ("02-29", "02")]:
        got = bucket_of(date_key(raw), "CALENDAR")
        assert got == want, f"bucket_of(CALENDAR, {raw!r}) = {got}, want {want}"
    assert bucket_of(None, "CALENDAR", "12-25") is None, "no key, no month"


def test_api_round_trip():
    c = TestClient(main.app)

    a = c.post("/api/posts", json={
        "value": "42", "title": "The Hitchhiker's Guide to the Galaxy",
        "body": "The Answer to Life, the Universe, and Everything.",
        "tags": ["BOOK", "meme"], "author": "ford",
    })
    assert a.status_code == 201, a.text
    a = a.json()
    assert a["format"] == "INTEGER" and a["sort_key"] == 42.0
    assert a["tags"] == ["book", "meme"], a["tags"]   # normalised + sorted
    assert a["bucket"] == "10"
    assert a["author"] == "ford" and a["edited_by"] is None

    b = c.post("/api/posts", json={
        "value": "42", "title": "Jackie Robinson", "tags": ["SPORTS", "PERSON"],
    }).json()

    # an unfamiliar tag is coined, not rejected -- there is no list to be off
    assert c.post("/api/posts", json={"value": "1", "title": "x",
                                      "tags": ["NOPE"]}).json()["tags"] == ["nope"]

    # the poster may override the parser
    t = c.post("/api/posts", json={"value": "11:11", "title": "Us (Jeremiah 11:11)",
                                   "format": "MIXED", "tags": ["MOVIE"]}).json()
    assert t["format"] == "MIXED" and t["sort_key"] is None and t["bucket"] is None
    # ...but not into a number the value is not. test_parse has the table; what
    # is here is that the route answers it and that the list endpoints are
    # still standing afterwards -- `inf` used to be written and then fail to
    # serialize, which left a row that 500'd /api/numbers and /api/posts for
    # everybody until somebody found it.
    for bad in ("9 3/4", "inf", "nan"):
        r = c.post("/api/posts", json={"value": bad, "format": "INTEGER",
                                       "title": "not a number"})
        assert r.status_code == 422 and "has to be one" in r.text, (bad, r.text)
    assert c.get("/api/numbers").status_code == 200, "a refused write reached the table"
    assert c.get("/api/posts").status_code == 200

    # -- the fifth kind. Letters are an abbreviation, they carry no sort key,
    # and the case they were typed in is kept, because case is part of how an
    # abbreviation is spelled rather than a way of typing it: SaaS and IoT are
    # abbreviations too, and dB and DB are a decibel and a database.
    u = c.post("/api/posts", json={"value": "UFO", "title": "Unidentified flying object",
                                   "author": "mulder"}).json()
    assert u["value"] == "UFO", u["value"]
    assert u["format"] == "ABBR" and u["sort_key"] is None and u["bucket"] == "U"
    again = c.post("/api/posts", json={"value": "ufo", "title": "the film"}).json()
    assert again["value"] == "ufo", "a spelling was rewritten"
    # what holds one word to one page is the read, not the stored spelling: /a/
    # compares COLLATE NOCASE, so either spelling asks for both entries
    for asked in ("UFO", "ufo", "Ufo"):
        assert {x["id"] for x in c.get("/api/posts", params={
            "value": asked, "section": "abbr"}).json()} == {u["id"], again["id"]}, asked
    saas = c.post("/api/posts", json={"value": "SaaS", "title": "Software as a service"}).json()
    assert saas["value"] == "SaaS" and saas["format"] == "ABBR", saas
    saas2 = c.post("/api/posts", json={"value": "SAAS", "format": "ABBR", "title": "x"}).json()
    assert saas2["value"] == "SAAS", "a later writer had their spelling taken"
    assert len(c.get("/api/posts", params={"value": "saas", "section": "abbr"}).json()) == 2, \
        "the abbr section is not read case-insensitively"
    # the case that says why: an SI unit's case is the unit. Neither writer
    # can be asked which they meant, so neither is overruled -- and a reader
    # who follows /a/dB still finds both meanings on the one page.
    dec = c.post("/api/posts", json={"value": "DB", "format": "ABBR",
                                     "title": "Database"}).json()
    bel = c.post("/api/posts", json={"value": "dB", "format": "ABBR",
                                     "title": "Decibel"}).json()
    assert (dec["value"], bel["value"]) == ("DB", "dB"), (dec["value"], bel["value"])
    assert {x["id"] for x in c.get("/api/posts", params={
        "value": "dB", "section": "abbr"}).json()} == {dec["id"], bel["id"]}
    # an entry may still correct its own case, and now it may do so with a
    # sibling in the way -- which is the whole of what was broken
    iot = c.post("/api/posts", json={"value": "IOT", "format": "ABBR", "title": "x"}).json()
    assert c.patch(f"/api/posts/{iot['id']}", json={"value": "IoT", "author": "y"}
                   ).json()["value"] == "IoT"
    beside = c.post("/api/posts", json={"value": "IOT", "format": "ABBR", "title": "y"}).json()
    assert c.patch(f"/api/posts/{beside['id']}", json={"value": "IoT", "author": "z"}
                   ).json()["value"] == "IoT", "a sibling still froze the case"
    # a slash is punctuation an abbreviation carries, and the parser guesses it
    io = c.post("/api/posts", json={"value": "I/O", "title": "input/output"}).json()
    assert io["value"] == "I/O" and io["format"] == "ABBR", io
    # -- and this is the one format that is checked rather than taken at its
    # word. Every other one is a way of reading what was typed and cannot be
    # wrong about it; ABBR is a claim about the value, and with no login the
    # claim is a stranger's. Latin letters or it is not this section.
    for bad in ("유에프오", "УФО", "宇宙", "42", "9¾"):
        r = c.post("/api/posts", json={"value": bad, "title": "x", "format": "ABBR"})
        assert r.status_code == 422, (bad, r.status_code, r.text)
        assert "Latin letters" in r.text, r.text
        # ...and nothing of that value reached the section. Asked this way
        # rather than "no entry exists": 42 is already up here as an integer,
        # and what the refusal has to leave untouched is the other section.
        assert c.get("/api/posts",
                     params={"value": bad, "section": "abbr"}).json() == [], bad
    # the same value is fine as what it actually is
    assert c.post("/api/posts", json={"value": "유에프오", "title": "the letters, in Korean"}
                  ).json()["format"] == "MIXED"
    # digits are allowed even though the parser will never guess at them
    mp3 = c.post("/api/posts", json={"value": "mp3", "title": "MPEG-1 Audio Layer III",
                                     "format": "ABBR"}).json()
    assert mp3["value"] == "mp3" and mp3["format"] == "ABBR", mp3

    # a poster who means the letters as a number says so, and it is still a
    # different page -- one value, two sections, one address each
    mixed = c.post("/api/posts", json={"value": "UFO", "format": "MIXED",
                                       "title": "filed as a number on purpose"}).json()
    def section(name):
        return {x["id"] for x in c.get(
            "/api/posts", params={"value": "UFO", "section": name}).json()}
    assert section("abbr") == {u["id"], again["id"]}, section("abbr")
    assert section("number") == {mixed["id"]}, section("number")
    # ?format= is the narrower cut of the same column and had nothing on it
    assert {x["id"] for x in c.get(
        "/api/posts", params={"value": "UFO", "format": "abbr"}).json()
    } == {u["id"], again["id"]}, "?format= is not filtering, or not upper-casing"
    # an unknown section filters nothing rather than 422ing, the same way an
    # unknown sort falls back: a typo either side of the wire shows too much,
    # it does not break the page. Both sections come back -- spelled as asked,
    # because the NOCASE compare belongs to the abbreviation section and a
    # Mixed "gross" and "GROSS" are two values.
    assert section("banana") == {u["id"], mixed["id"]}, section("banana")

    # ...and the open form does not move an entry between them. /a/Ufo is
    # where an abbreviation answers, so re-filing a number as one moves the
    # page -- which this form does not do to a value either, and which the
    # operator's renumber is the route for (ADR-0005).
    later = c.post("/api/posts", json={"value": "Ufo", "format": "MIXED",
                                       "title": "not sure yet"}).json()
    assert later["value"] == "Ufo", "MIXED keeps what was typed"
    stuck = c.patch(f"/api/posts/{later['id']}",
                    json={"format": "ABBR", "author": "scully"})
    assert stuck.status_code == 422 and "stays one" in stuck.text, stuck.text
    held = c.get(f"/api/posts/{later['id']}").json()
    assert held["format"] == "MIXED" and held["edited_by"] is None, held
    # and out of /a/ the same way
    out = c.patch(f"/api/posts/{mp3['id']}", json={"format": "MIXED", "author": "x"})
    assert out.status_code == 422 and "stays one" in out.text, out.text
    # INTEGER is refused one step earlier now, and says the more useful of the
    # two things: mp3 is not a number. That arm is what used to cost the index
    # -- the entry kept its value, lost its sort key, and the Integer tab
    # fills five fixed bands by filtering on one, so it was drawn nowhere.
    num = c.patch(f"/api/posts/{mp3['id']}", json={"format": "INTEGER", "author": "x"})
    assert num.status_code == 422 and "has to be one" in num.text, num.text
    assert c.get(f"/api/posts/{mp3['id']}").json()["format"] == "ABBR"
    # re-filing an existing entry is the other way in, and the number field is
    # read-only on an edit -- so the value the check reads is the stored one.
    # The refusal happens inside the transaction that took the snapshot, so a
    # rejected edit leaves no revision behind either.
    ko = c.post("/api/posts", json={"value": "국정원", "title": "in Korean"}).json()
    before = len(c.get(f"/api/posts/{ko['id']}/revisions").json())
    r = c.patch(f"/api/posts/{ko['id']}", json={"format": "ABBR", "author": "x"})
    assert r.status_code == 422 and "Latin letters" in r.text, r.text
    assert c.get(f"/api/posts/{ko['id']}").json()["format"] == "MIXED"
    assert len(c.get(f"/api/posts/{ko['id']}/revisions").json()) == before, \
        "a refused edit left a snapshot behind"

    for pid in (u["id"], again["id"], mixed["id"], later["id"], mp3["id"], ko["id"],
                saas["id"], saas2["id"], iot["id"], io["id"]):
        admin.set_status(pid, "HIDDEN")

    # A date is the other claim about what a value is, and the third section.
    # The triple it
    # comes back with is the whole of it: the format that was picked, the key
    # the check handed over, and the month band that comes back out of the key.
    xmas = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                      "title": "Christmas Day"})
    assert xmas.status_code == 201, xmas.text
    xmas = xmas.json()
    assert xmas["format"] == "CALENDAR" and xmas["value"] == "12-25", xmas
    assert xmas["sort_key"] == 1225.0 and xmas["bucket"] == "12", xmas
    # the padding is part of the spelling, so every other way of writing it is
    # refused rather than folded: one day has one address (ADR-0005)
    for bad in ("1-5", "01-5", "12-32", "02-30", "13-01", "2026-12-25", "12/25",
                "9¾", "١٢-٢٥", "１２-２５"):
        r = c.post("/api/posts", json={"value": bad, "format": "CALENDAR",
                                       "title": "not a date"})
        assert r.status_code == 422 and "month and day" in r.text, (bad, r.text)
    # auto-detect does not reach for it -- 12-25 is Christmas and 80-20 is a
    # ratio, and nothing in either string says which
    guessed = c.post("/api/posts", json={"value": "04-01", "title": "a guess"}).json()
    assert guessed["format"] == "MIXED" and guessed["sort_key"] is None, guessed
    # ...so re-filing is the other way in, and since the number field is
    # read-only on an edit the check reads the value that is stored
    fools = c.patch(f"/api/posts/{guessed['id']}",
                    json={"format": "CALENDAR", "author": "hoaxer"}).json()
    assert fools["value"] == "04-01" and fools["format"] == "CALENDAR", fools
    assert fools["sort_key"] == 401.0 and fools["bucket"] == "04", fools
    assert fools["author"] == guessed["author"], "re-filing took the byline over"
    # and each of the three sections answers for its own and for nothing else
    wrote = c.post("/api/posts", json={"value": "12-25", "format": "MIXED",
                                       "title": "a score somebody wrote 12-25"}).json()
    def dated(name):
        return {x["id"] for x in c.get(
            "/api/posts", params={"value": "12-25", "section": name}).json()}
    assert dated("calendar") == {xmas["id"]}, dated("calendar")
    assert dated("number") == {wrote["id"]}, dated("number")
    assert dated("abbr") == set(), dated("abbr")
    assert dated("banana") == {xmas["id"], wrote["id"]}, dated("banana")
    # the Calendar tab of the index: sorted by month * 100 + day, banded by
    # the month that comes back out of the key, and the Mixed 12-25 filed
    # above is not on it -- the tab groups by (value, format), so a value in
    # two sections is two rows and only one of them is here
    leap = c.post("/api/posts", json={"value": "02-29", "format": "CALENDAR",
                                      "title": "the leap day"}).json()
    rows = c.get("/api/numbers", params={"format": "CALENDAR"}).json()
    assert [r["value"] for r in rows] == ["02-29", "04-01", "12-25"], rows
    assert [r["bucket"] for r in rows] == ["02", "04", "12"], rows
    assert all(len(r["entries"]) == 1 for r in rows), "a Mixed row reached the tab"
    # In Memoriam is a flag on the entry, not a seventh format and not
    # a section: this is still a CALENDAR date at /c/12-25 with the same key
    # and the same band. What it changes is where the Calendar tab draws it,
    # and the tab reads it off the *entry* rather than off the row -- 12-25
    # carries Christmas in December's list and this in its fold (ADR-0029).
    memorial = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                          "title": "A person died",
                                          "in_memoriam": True, "year": 1642})
    assert memorial.status_code == 201, memorial.text
    memorial = memorial.json()
    assert memorial["in_memoriam"] is True, memorial
    assert (memorial["format"], memorial["sort_key"], memorial["bucket"]) \
        == ("CALENDAR", 1225.0, "12"), "the flag moved the entry"
    dec = next(r for r in c.get("/api/numbers", params={"format": "CALENDAR"}).json()
               if r["value"] == "12-25")
    assert {e["title"]: e["in_memoriam"] for e in dec["entries"]} \
        == {"Christmas Day": False, "A person died": True}, dec
    # The year rides along as an annotation, never as part of the address:
    # /c/12-25 is the day of the year and `value` carries no year, so two
    # deaths on one day are two entries at one address (ADR-0026).
    assert memorial["year"] == 1642 and memorial["value"] == "12-25", memorial
    assert next(e for e in dec["entries"] if e["in_memoriam"])["year"] == 1642
    # Historical events use a separate fold on the same date and share the
    # year annotation, but can never also be memorial entries.
    historical = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                             "title": "A historical event",
                                             "on_this_day": True, "year": 800})
    assert historical.status_code == 201, historical.text
    historical = historical.json()
    assert historical["on_this_day"] is True and historical["in_memoriam"] is False
    dec = next(r for r in c.get("/api/numbers", params={"format": "CALENDAR"}).json()
               if r["value"] == "12-25")
    event = next(e for e in dec["entries"] if e["title"] == "A historical event")
    assert event["on_this_day"] is True and event["year"] == 800, event
    both = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                      "title": "Both", "on_this_day": True,
                                      "in_memoriam": True, "year": 800})
    assert both.status_code == 422 and "mutually exclusive" in both.text
    path = f"/api/posts/{historical['id']}"
    entry_before = c.get(path).json()
    revisions_before = c.get(f"{path}/revisions").json()
    # All three flags are NOT NULL columns, so a null is not a value any of
    # them takes and the type says so: a 422 off the model rather than an
    # int(None) and a 500 out of the UPDATE. All three and not just the one
    # this fold added, because guarding only the flag somebody noticed is how
    # the other two came to be a crash on an open route.
    for flag in ("grouped", "in_memoriam", "on_this_day"):
        invalid = c.patch(path, json={flag: None, "title": "Changed"})
        assert invalid.status_code == 422, (flag, invalid.text)
        assert any(e["loc"] == ["body", flag]
                   for e in invalid.json()["detail"]), (flag, invalid.text)
    assert c.get(path).json() == entry_before, "a rejected null changed the entry"
    assert c.get(f"{path}/revisions").json() == revisions_before
    omitted = c.patch(path, json={"title": "Updated historical event"})
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["on_this_day"] is True and omitted.json()["year"] == 800
    cleared_event = c.patch(path, json={"on_this_day": False})
    assert cleared_event.status_code == 200, cleared_event.text
    assert cleared_event.json()["on_this_day"] is False
    assert cleared_event.json()["year"] is None
    enabled_event = c.patch(path, json={"on_this_day": True, "year": 800})
    assert enabled_event.status_code == 200, enabled_event.text
    assert enabled_event.json()["on_this_day"] is True
    # The exclusion is a rule about the entry and not about the create route:
    # an edit arrives with one flag while the other is already on the row, and
    # the merge with `current` is where it has to be caught -- a client that
    # sends only `in_memoriam` never mentions the second flag at all.
    clash = c.patch(path, json={"in_memoriam": True})
    assert clash.status_code == 422 and "mutually exclusive" in clash.text, clash.text
    held = c.get(path).json()
    assert (held["in_memoriam"], held["on_this_day"]) == (False, True), \
        "a refused pair of flags was written anyway"
    pair = c.patch(path, json={"in_memoriam": True, "on_this_day": True,
                               "year": 800})
    assert pair.status_code == 422 and "mutually exclusive" in pair.text, pair.text
    # ...and saying which one it now is, which the form does on every save, is
    # the request that moves an entry between the two folds
    swapped = c.patch(path, json={"in_memoriam": True, "on_this_day": False,
                                  "year": 800})
    assert swapped.status_code == 200, swapped.text
    assert (swapped.json()["in_memoriam"], swapped.json()["on_this_day"]) \
        == (True, False), swapped.json()
    admin.set_status(historical["id"], "HIDDEN")
    # In Memoriam is a dated memorial, not a loose classification: the year of
    # death is required on both public write routes.
    missing_year = c.post("/api/posts", json={"value": "10-05", "format": "CALENDAR",
                                              "title": "No year",
                                              "in_memoriam": True})
    assert missing_year.status_code == 422 and "requires a year" in missing_year.text
    # ...and it rides on *either* dated flag, so the historical fold is held to
    # the same rule rather than to `in_memoriam` alone
    event_no_year = c.post("/api/posts", json={"value": "10-05",
                                               "format": "CALENDAR",
                                               "title": "No year",
                                               "on_this_day": True})
    assert event_no_year.status_code == 422 \
        and "requires a year" in event_no_year.text, event_no_year.text
    # ...and a death that has not happened is refused. The whole date and not
    # the year alone: in September this year's Christmas is still to come, and
    # a year-only test waves it through until it arrives. Off the clock rather
    # than hard-wired to Christmas, though: 12-25 in this year is a date to
    # come for fifty-one weeks and a date that has passed for the other one,
    # and a suite that goes red from the 25th to the 31st of December is a
    # suite nobody runs that week. Tomorrow is always exactly one day ahead,
    # and on the 31st it is 01-01 of next year, still refused. Today as the
    # API counts it: UTC and the fourteen hours to the earliest clock on Earth.
    today = (datetime.fromisoformat(db.now()) + timedelta(hours=14)).date()
    tomorrow = today + timedelta(days=1)
    soon = c.post("/api/posts", json={"value": f"{tomorrow:%m-%d}",
                                      "format": "CALENDAR", "title": "not yet",
                                      "in_memoriam": True, "year": tomorrow.year})
    assert soon.status_code == 422 and "has not" in soon.text, soon.text
    # the same clock and the same refusal for an event that has not happened
    soon_event = c.post("/api/posts", json={"value": f"{tomorrow:%m-%d}",
                                            "format": "CALENDAR",
                                            "title": "not yet",
                                            "on_this_day": True,
                                            "year": tomorrow.year})
    assert soon_event.status_code == 422 and "has not" in soon_event.text, \
        soon_event.text
    # the boundary is `>`: a death today has happened
    here = c.post("/api/posts", json={"value": f"{today:%m-%d}",
                                      "format": "CALENDAR", "title": "today",
                                      "in_memoriam": True, "year": today.year})
    assert here.status_code == 201, here.text
    admin.set_status(here.json()["id"], "HIDDEN")
    # and a date that never happened at all: 02-29 is a fixed date only while
    # there is no year beside it, and 1900 had no 29th of February
    never = c.post("/api/posts", json={"value": "02-29", "format": "CALENDAR",
                                       "title": "never", "in_memoriam": True,
                                       "year": 1900})
    assert never.status_code == 422 and "leap" in never.text, never.text
    once = c.post("/api/posts", json={"value": "02-29", "format": "CALENDAR",
                                      "title": "a leap year", "in_memoriam": True,
                                      "year": 2000})
    assert once.status_code == 201, once.text
    admin.set_status(once.json()["id"], "HIDDEN")
    # The clock the rule reads is fourteen hours ahead of UTC -- today is the
    # latest date it is anywhere -- so a reader's own `max`, drawn from a local
    # clock, can never allow what the API refuses. Pinned with the clock held,
    # since a live one only shows it after 10:00 UTC.
    real = store.now
    try:
        store.now = lambda: "2026-09-14T11:00:00+00:00"   # 01:00 on the 15th, UTC+14
        store.refuse_a_future_year("09-15", "CALENDAR", 2026)
        for when, value in (("2026-09-14T11:00:00+00:00", "09-16"),
                            ("2026-09-14T09:00:00+00:00", "09-15")):
            store.now = lambda when=when: when
            try:
                store.refuse_a_future_year(value, "CALENDAR", 2026)
            except HTTPException as e:
                assert e.status_code == 422 and "has not" in e.detail, e.detail
            else:
                assert False, (when, value, "was let through")
    finally:
        store.now = real
    ahead = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                       "title": "not yet", "in_memoriam": True,
                                       "year": 9999})
    assert ahead.status_code == 422 and "has not" in ahead.text, ahead.text
    # a year with no death beside it is dropped rather than refused: the form
    # never sends the pair, and an API client that only unticks the box must
    # not be held for the year it left behind
    alone = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                       "title": "no flag", "year": 1642}).json()
    assert alone["year"] is None and alone["in_memoriam"] is False, alone
    admin.set_status(alone["id"], "HIDDEN")
    # a year is a year, and ge=1 on the field is the model's end of it: zero
    # and a negative are refused before the route sees them, typed as a number
    # or as a string -- a numeric string is read as its number, which is the
    # coercion a form posting JSON wants
    for bad in (0, -1, "-3"):
        r = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                       "title": "not a year", "year": bad})
        assert r.status_code == 422, (bad, r.text)
    # a value with no month and day in it is tested on the year alone: this
    # year came round on the 1st of January and next year has not
    plain = c.post("/api/posts", json={"value": "1066", "title": "Hastings",
                                       "in_memoriam": True, "year": today.year})
    assert plain.status_code == 201, plain.text
    admin.set_status(plain.json()["id"], "HIDDEN")
    assert c.post("/api/posts", json={"value": "1066", "title": "Hastings",
                                      "in_memoriam": True,
                                      "year": today.year + 1}).status_code == 422
    # the same rule on an edit, and read off the *settled* value -- the year
    # field alone arrives with no value at all
    late = c.patch(f"/api/posts/{memorial['id']}", json={"year": 9999})
    assert late.status_code == 422 and "has not" in late.text, late.text
    assert c.get(f"/api/posts/{memorial['id']}").json()["year"] == 1642, \
        "a refused year was written anyway"
    # An explicit null cannot clear a required memorial year. Unticking the
    # flag below is the one operation that removes the pair.
    none = c.patch(f"/api/posts/{memorial['id']}",
                   json={"year": None, "author": "editor"})
    assert none.status_code == 422 and "requires a year" in none.text, none.text
    assert c.get(f"/api/posts/{memorial['id']}").json()["year"] == 1642
    # an edit that says nothing about the flag leaves it alone
    quiet = c.patch(f"/api/posts/{memorial['id']}",
                    json={"title": "A person died here", "author": "editor"}).json()
    assert quiet["in_memoriam"] is True, quiet
    # and an explicit false takes it off: `in sent` and not `is not None`, or
    # the default would read as "unchanged" and the box could never be cleared
    cleared = c.patch(f"/api/posts/{memorial['id']}",
                      json={"in_memoriam": False, "author": "editor"}).json()
    assert cleared["in_memoriam"] is False, cleared
    assert cleared["year"] is None, "unticking the box left its year behind"
    # it is content, so a revision keeps it and a restore brings it back --
    # which is what holds SNAPSHOT_FIELDS and apply_snapshot together
    prior = c.get(f"/api/posts/{memorial['id']}/revisions").json()[0]
    restored = c.post(f"/api/posts/{memorial['id']}/revisions/{prior['id']}/restore",
                      json={"author": "editor"})
    assert restored.status_code == 200, restored.text
    assert restored.json()["in_memoriam"] is True, \
        "a restore dropped the flag; a version that cannot say an entry was a " \
        "death is a worse record"
    assert restored.json()["year"] == 1642, "a restore dropped the year"
    # The historical fold rides the same pair of SNAPSHOT_FIELDS and
    # apply_snapshot, and it needs saying separately: the restore is public,
    # unauthenticated and the third write that reaches this column, so the two
    # above cannot stand in for it.
    crowned = c.post("/api/posts", json={"value": "08-15", "format": "CALENDAR",
                                         "title": "an emperor was crowned",
                                         "on_this_day": True, "year": 800}).json()
    c.patch(f"/api/posts/{crowned['id']}",
            json={"on_this_day": False, "author": "editor"})
    was = c.get(f"/api/posts/{crowned['id']}/revisions").json()[0]
    back = c.post(f"/api/posts/{crowned['id']}/revisions/{was['id']}/restore",
                  json={"author": "editor"})
    assert back.status_code == 200, back.text
    assert back.json()["on_this_day"] is True, \
        "a restore dropped the historical fold; a version that cannot say an " \
        "entry was an event is a worse record"
    assert back.json()["year"] == 800, "a restore dropped the year beside it"
    # A snapshot taken before the year was required carries a flag with no
    # year, which is a pair both write routes refuse. Put back as it stands it
    # leaves an entry every later public edit answers 422 to, for a field the
    # editor never sent -- so the flag goes rather than the restore.
    con = db.connect()
    try:
        with con:
            elder = json.loads(con.execute(
                "SELECT snapshot FROM revisions WHERE id = ?",
                (was["id"],)).fetchone()[0])
            del elder["year"]
            elder_id = con.execute(
                "INSERT INTO revisions (post_id, snapshot, author, at) VALUES (?,?,?,?)",
                (crowned["id"], json.dumps(elder), "editor", db.now())).lastrowid
    finally:
        con.close()
    yearless = c.post(
        f"/api/posts/{crowned['id']}/revisions/{elder_id}/restore",
        json={"author": "editor"})
    assert yearless.status_code == 200, yearless.text
    assert yearless.json()["on_this_day"] is False \
        and yearless.json()["year"] is None, yearless.json()
    typo = c.patch(f"/api/posts/{crowned['id']}",
                   json={"title": "an emperor was crowned here",
                         "author": "reader"})
    assert typo.status_code == 200, \
        "a restored entry refused an edit that never mentioned the flag"
    admin.set_status(crowned["id"], "HIDDEN")
    # a history line reads the value through the format the way the hero does,
    # so the label carries it: 12-25 under an entry whose hero says 25 December
    # is the format gone missing from the label, not a different date
    c.patch(f"/api/posts/{xmas['id']}", json={"title": "Christmas", "author": "elf"})
    rev = c.get(f"/api/posts/{xmas['id']}/revisions").json()[0]
    assert (rev["value"], rev["format"], rev["grouped"]) == ("12-25", "CALENDAR", False), rev
    # Re-filing into the section is a way in and not a way back out. /c/04-01
    # is the entry's address, so moving its format moves the page -- which the
    # open form may no more do than retype the number, and which the
    # operator's renumber is the route for (ADR-0002, ADR-0026). Left open,
    # one PATCH puts the entry at /n/04-01 with no sort key, and since the
    # Integer tab fills five fixed bands from that key it is then on the wiki
    # and on no page.
    was = len(c.get(f"/api/posts/{fools['id']}/revisions").json())
    stuck = c.patch(f"/api/posts/{fools['id']}",
                    json={"format": "MIXED", "author": "vandal"})
    assert stuck.status_code == 422 and "stays one" in stuck.text, stuck.text
    # INTEGER is refused one step earlier and says why more usefully: 04-01 is
    # not a number. That arm is the one that used to strand the entry off the
    # index rather than merely move it.
    num = c.patch(f"/api/posts/{fools['id']}",
                  json={"format": "INTEGER", "author": "vandal"})
    assert num.status_code == 422 and "has to be one" in num.text, num.text
    # and the same refusal with no format at all: a value on its own re-derives
    # the format, and 04-01 does not re-derive as a date (ADR-0026), so reading
    # the settled format rather than what was sent is what closes both
    slipped = c.patch(f"/api/posts/{fools['id']}",
                      json={"value": "04-01", "author": "vandal"})
    assert slipped.status_code == 422, slipped.text
    held = c.get(f"/api/posts/{fools['id']}").json()
    assert (held["format"], held["sort_key"], held["bucket"]) \
        == ("CALENDAR", 401.0, "04"), held
    assert held["edited_by"] == "hoaxer", "a refused edit signed the entry"
    assert len(c.get(f"/api/posts/{fools['id']}/revisions").json()) == was, \
        "a refused edit left a revision saying somebody replaced the entry"
    # The door takes the format and not the value with it. An entry somebody
    # noticed was a date already reads as one, so {"format": "CALENDAR"} is
    # the whole of the move -- while the same request carrying a value is
    # 42's page becoming Christmas's, and the refusal above then holds it
    # there, since every later edit re-derives a number and reads as a move
    # back out. One request, a page somewhere else, and no way back that does
    # not take an operator.
    plain = c.post("/api/posts", json={"value": "42", "title": "not a date"}).json()
    moved = c.patch(f"/api/posts/{plain['id']}",
                    json={"value": "12-25", "format": "CALENDAR", "author": "vandal"})
    assert moved.status_code == 422 and "stays one" in moved.text, moved.text
    still = c.get(f"/api/posts/{plain['id']}").json()
    assert (still["value"], still["format"]) == ("42", "INTEGER"), still
    assert c.patch(f"/api/posts/{plain['id']}",
                   json={"value": "43", "author": "x"}).status_code == 200, \
        "the refusal trapped an entry that never left /n/"
    admin.set_status(plain["id"], "HIDDEN")
    # And a restore is not the way round either. `apply_snapshot` writes the
    # format straight out of the snapshot, so without a check here the open
    # half puts an entry back at /n/ that answers at /c/ -- and undoes an
    # operator's renumber, which carries a name, a snapshot and an audit row,
    # with one unauthenticated POST carrying none of the three.
    before = next(v for v in c.get(f"/api/posts/{fools['id']}/revisions").json()
                  if v["format"] == "MIXED")
    back = c.post(f"/api/posts/{fools['id']}/revisions/{before['id']}/restore",
                  json={"author": "vandal"})
    assert back.status_code == 422 and "another section" in back.text, back.text
    kept = c.get(f"/api/posts/{fools['id']}").json()
    assert (kept["format"], kept["bucket"]) == ("CALENDAR", "04"), kept
    # a restore inside the section is what the route is for and still works
    same = c.get(f"/api/posts/{xmas['id']}/revisions").json()[0]
    put = c.post(f"/api/posts/{xmas['id']}/revisions/{same['id']}/restore",
                 json={"author": "elf"})
    assert put.status_code == 200 and put.json()["format"] == "CALENDAR", put.text
    # A key no response can carry does not go back on the row either. SQLite
    # keeps Inf in the column and json.dumps writes it into a snapshot without
    # complaint, so a revision taken before resolve_format checked for one
    # still holds it -- and restoring that 500s every list endpoint for every
    # reader. It comes back with no band instead of with no index.
    con = db.connect()
    with con:
        raw = json.loads(con.execute(
            "SELECT snapshot FROM revisions WHERE id = ?", (same["id"],)).fetchone()[0])
        raw["sort_key"] = float("inf")
        con.execute("UPDATE revisions SET snapshot = ? WHERE id = ?",
                    (json.dumps(raw), same["id"]))
    healed = c.post(f"/api/posts/{xmas['id']}/revisions/{same['id']}/restore",
                    json={"author": "elf"})
    assert healed.status_code == 200 and healed.json()["sort_key"] is None, healed.text
    assert c.get("/api/numbers").status_code == 200, "an Inf key reached a response"
    assert c.get("/api/posts").status_code == 200, "an Inf key reached a response"
    for pid in (xmas["id"], fools["id"], wrote["id"], leap["id"], memorial["id"]):
        admin.set_status(pid, "HIDDEN")

    clock = c.post("/api/posts", json={"value": "09:41", "title": "iPhone keynote",
                                       "tags": ["BRAND"]}).json()
    assert clock["format"] == "TIME" and clock["sort_key"] == 581 and clock["bucket"] is None

    # index groups by number
    nums = c.get("/api/numbers", params={"format": "INTEGER"}).json()
    forty_two = next(x for x in nums if x["value"] == "42")
    assert forty_two["bucket"] == "10"
    # the index carries each number's entries so the list view can link straight
    # to them, in the same order the number page shows
    assert [e["title"] for e in forty_two["entries"]] == [a["title"], b["title"]]
    assert [e["id"] for e in forty_two["entries"]] == [a["id"], b["id"]]
    # ...and enough of each entry to read the list without opening a post
    assert forty_two["entries"][0]["body"] == a["body"]
    assert forty_two["entries"][0]["image"] is False
    assert forty_two["entries"][1]["body"] == ""

    # a long body is cut, not shipped whole -- the index is a list, not a mirror
    c.post("/api/posts", json={"value": "42", "title": "long one", "body": "x" * 500})
    nums = c.get("/api/numbers", params={"format": "INTEGER"}).json()
    blurb = next(x for x in nums if x["value"] == "42")["entries"][2]["body"]
    assert len(blurb) == main.BLURB + 1 and blurb.endswith("\u2026"), blurb

    # a number containing a slash survives the round trip as a query param
    slash = c.post("/api/posts", json={"value": "11/22/63", "title": "11/22/63",
                                       "tags": ["BOOK"]}).json()
    assert slash["format"] == "MIXED"
    assert len(c.get("/api/posts", params={"value": "11/22/63"}).json()) == 1

    # a tag is whatever people call it, normalised so one idea is one tag --
    # Music and MUSIC collapse, which is what keeps this inside the cap of two
    coined = c.post("/api/posts", json={
        "value": "808", "title": "808 drum machine",
        "tags": ["  Drum  Machine ", "Music", "MUSIC"],
    }).json()
    assert coined["tags"] == ["drum machine", "music"], coined["tags"]

    # two is the cap, and it is the widest an entry honestly is
    assert c.post("/api/posts", json={"value": "1", "title": "x",
                                      "tags": ["a", "b", "c"]}).status_code == 422
    assert c.post("/api/posts", json={"value": "1", "title": "x",
                                      "tags": ["a", "b"]}).status_code == 201

    # shape is checked, membership is not
    for bad in (["hip/hop"], ["   "], ["x" * 25], list("abcdef")):
        assert c.post("/api/posts", json={"value": "1", "title": "x", "tags": bad}
                      ).status_code == 422, bad

    # A tag of spaces is refused above, and so are the two fields that make the
    # page. min_length passes three spaces and the insert stores value.strip(),
    # so this used to be a 201 holding an empty title under an empty number:
    # a blank row on the index linking to /n/, which matches no route, on a
    # wiki where nothing takes an entry away again.
    for blank in ({"value": "  ", "title": "x"}, {"value": "1", "title": "   "}):
        assert c.post("/api/posts", json=blank).status_code == 422, blank
    # an edit cannot empty them either, and absent still means unchanged
    keep = c.post("/api/posts", json={"value": "606", "title": "kept"}).json()
    for blank in ({"title": " "}, {"value": "\t"}):
        assert c.patch(f"/api/posts/{keep['id']}", json=blank).status_code == 422, blank
    assert c.patch(f"/api/posts/{keep['id']}", json={"body": "b"}).status_code == 200
    assert c.get(f"/api/posts/{keep['id']}").json()["title"] == "kept"

    # A search is for the characters somebody typed, wildcards and all. "%" and
    # "_" are LIKE's own, so searching for "100%" used to match everything
    # beginning 100 and searching for "_" matched the entire wiki -- which on an
    # unlimited read is also the cheapest way to make the server work hard.
    c.post("/api/posts", json={"value": "990", "title": "battery at 100%"})
    c.post("/api/posts", json={"value": "991", "title": "battery at 1000 mAh"})
    hits = [h["title"] for h in c.get("/api/posts", params={"q": "100%"}).json()]
    assert hits == ["battery at 100%"], hits
    assert c.get("/api/posts", params={"q": "_"}).json() == []
    assert len(c.get("/api/posts", params={"q": "battery"}).json()) == 2

    # Several words may appear in a different order, and the compact search
    # menu must reserve its first places for a value or title over body prose.
    body = c.post("/api/posts", json={"value": "992", "title": "Elsewhere",
                                       "body": "moon landing mentioned here"}).json()
    title = c.post("/api/posts", json={"value": "993", "title": "Moon landing"}).json()
    value = c.post("/api/posts", json={"value": "moon landing", "title": "A value"}).json()
    reversed_words = c.get("/api/posts", params={"q": "landing moon"}).json()
    assert {hit["id"] for hit in reversed_words} >= {body["id"], title["id"], value["id"]}
    ranked = c.get("/api/posts", params={"q": "moon landing", "sort": "relevance"}).json()
    assert [hit["id"] for hit in ranked[:3]] == [value["id"], title["id"], body["id"]]

    # and the coined one joins the wiki's vocabulary, which is read off the
    # posts rather than a list in main.py
    vocab = {t["tag"]: t["count"] for t in c.get("/api/tags").json()}
    assert vocab["drum machine"] == 1, vocab
    assert "unit" not in vocab, "an unused tag is not part of the vocabulary"
    assert list(vocab) == sorted(vocab, key=lambda t: (-vocab[t], t)), "not by count"
    assert c.get("/api/tags", params={"format": "integer"}).json()[0]["count"] >= 1
    assert "drum machine" not in {t["tag"] for t in
                                  c.get("/api/tags", params={"format": "ABBR"}).json()}, \
        "an index tab counted tags from another tab's entries"
    bare = {e["id"] for n in c.get("/api/numbers", params={"untagged": 1}).json()
            for e in n["entries"]}
    assert coined["id"] not in bare and bare, "untagged let a tagged entry in"
    assert [p["id"] for p in c.get("/api/posts", params={"tag": "DRUM Machine"}).json()] \
        == [coined["id"]], "the filter is case-insensitive on the way in"
    admin.set_status(coined["id"], "HIDDEN")
    assert "drum machine" not in {t["tag"] for t in c.get("/api/tags").json()}, \
        "a hidden entry was still speaking for the vocabulary"

    # tag filter
    movies = c.get("/api/posts", params={"tag": "MOVIE"}).json()  # any case in
    assert [p["title"] for p in movies] == ["Us (Jeremiah 11:11)"]

    # sort=random actually reorders. An unknown sort falls back to p.id rather
    # than 422ing, so a typo on either side of the wire would leave a Random
    # button that works and always lands on the same entry.
    ids = sorted(p["id"] for p in c.get("/api/posts").json())
    assert len(ids) > 4, ids
    draws = {c.get("/api/posts", params={"sort": "random", "limit": 1}).json()[0]["id"]
             for _ in range(40)}
    assert len(draws) > 1, draws
    assert draws <= set(ids), draws
    # ...and draws a format before a row, so the format the wiki holds most of
    # does not take nearly every click: each format in the set turns up.
    import random as _random
    _random.seed(0)
    fmts = {p["format"] for p in c.get("/api/posts").json()}
    drawn = {c.get("/api/posts", params={"sort": "random", "limit": 1}).json()[0]["format"]
             for _ in range(60)}
    assert len(fmts) > 2 and drawn == fmts, (drawn, fmts)

    # likes
    assert c.post(f"/api/posts/{a['id']}/like").json()["likes"] == 1
    assert c.delete(f"/api/posts/{a['id']}/like").json()["likes"] == 0
    assert c.delete(f"/api/posts/{a['id']}/like").json()["likes"] == 0  # never negative

    # manual link, visible from both sides
    c.post(f"/api/posts/{a['id']}/links", json={"other_id": b["id"]})
    assert [r["id"] for r in c.get(f"/api/posts/{a['id']}").json()["related"]] == [b["id"]]
    assert [r["id"] for r in c.get(f"/api/posts/{b['id']}").json()["related"]] == [a["id"]]
    assert c.post(f"/api/posts/{a['id']}/links",
                  json={"other_id": a["id"]}).status_code == 400
    c.delete(f"/api/posts/{a['id']}/links/{b['id']}")
    assert c.get(f"/api/posts/{a['id']}").json()["related"] == []

    # another language sits beside the entry rather than on top of it
    tid = b["id"]
    tr = c.put(f"/api/posts/{tid}/translations", json={
        "lang": "Korean", "title": "재키 로빈슨", "body": "42번", "author": "오",
    }).json()
    assert tr["title"] == "Jackie Robinson", "the translation replaced the entry"
    assert [t["lang"] for t in tr["translations"]] == ["Korean"]
    assert tr["translations"][0]["author"] == "오"
    assert tr["translations"][0]["edited_by"] is None

    # the same language again is an edit, whatever the casing, and the first
    # translator keeps the byline
    same = c.put(f"/api/posts/{tid}/translations", json={
        "lang": "korean", "title": "재키 로빈슨 (야구)", "author": "vogon",
    }).json()
    assert len(same["translations"]) == 1, "korean and Korean became two tabs"
    assert same["translations"][0]["title"] == "재키 로빈슨 (야구)"
    assert same["translations"][0]["author"] == "오", "the first translator was overwritten"
    assert same["translations"][0]["edited_by"] == "vogon"

    assert c.put(f"/api/posts/{tid}/translations",
                 json={"lang": "   ", "title": "x"}).status_code == 422

    # an edit can clear the image, and an edit that never mentions it leaves
    # it alone. PATCH treats an absent field as "unchanged", so those two have
    # to be told apart or the form's Remove button is a no-op.
    shot = c.post("/api/posts", json={"value": "77", "title": "with a picture",
                                      "image": "/uploads/x.png"}).json()
    assert shot["image"] == "/uploads/x.png"
    c.patch(f"/api/posts/{shot['id']}", json={"image": None, "author": "ed"})
    assert c.get(f"/api/posts/{shot['id']}").json()["image"] is None
    c.patch(f"/api/posts/{shot['id']}", json={"image": "/uploads/y.png"})
    c.patch(f"/api/posts/{shot['id']}", json={"title": "renamed"})
    assert c.get(f"/api/posts/{shot['id']}").json()["image"] == "/uploads/y.png"

    # an entry records the language it is itself written in, free-form like a
    # translation label. Blank is NULL, not "", so there is one kind of empty.
    ko = c.post("/api/posts", json={"value": "88", "title": "피아노",
                                    "lang": " 한국어 ", "author": "seed"}).json()
    assert ko["lang"] == "한국어"
    assert c.post("/api/posts", json={"value": "89", "title": "x",
                                      "lang": "  "}).json()["lang"] is None

    # an edit that does not mention it leaves it; null clears it
    c.patch(f"/api/posts/{ko['id']}", json={"title": "피아노 건반", "author": "ed"})
    assert c.get(f"/api/posts/{ko['id']}").json()["lang"] == "한국어"
    c.patch(f"/api/posts/{ko['id']}", json={"lang": None, "author": "ed"})
    assert c.get(f"/api/posts/{ko['id']}").json()["lang"] is None

    # and it rides in the snapshot, so a restore puts it back
    rev = c.get(f"/api/posts/{ko['id']}/revisions").json()[0]
    assert c.post(f"/api/posts/{ko['id']}/revisions/{rev['id']}/restore",
                  json={"author": "arthur"}).json()["lang"] == "한국어"

    # a list reads in the language the reader asked for, and falls back to the
    # entry as written wherever nobody has written that language yet
    assert c.get("/api/languages").json() == [{"lang": "Korean", "count": 1}]
    ko = c.get("/api/posts", params={"value": "42", "lang": "korean"}).json()
    by_id = {p["id"]: p["title"] for p in ko}
    assert by_id[tid] == "재키 로빈슨 (야구)", "the Korean translation was not used"
    assert by_id[a["id"]] == a["title"], "an untranslated entry lost its original"
    # an empty page still has to build valid SQL -- "post_id IN ()" is a syntax
    # error, so the id filter has to notice it has nothing to filter on
    assert c.get("/api/posts", params={"q": "zznothing", "lang": "Korean"}).json() == []

    # no language asked for is no substitution, not a default one
    plain = {p["id"]: p["title"] for p in c.get("/api/posts",
                                                params={"value": "42"}).json()}
    assert plain[tid] == "Jackie Robinson", plain[tid]
    # and the index goes through the same lookup
    nums = c.get("/api/numbers", params={"format": "INTEGER", "lang": "Korean"}).json()
    titles = [e["title"] for x in nums if x["value"] == "42" for e in x["entries"]]
    assert "재키 로빈슨 (야구)" in titles, titles

    # one language, one tab. A translation into the language the entry is
    # already written in is the entry twice, and so is the entry's own language
    # moving onto a tab that already exists -- 422 from both sides, and folded
    # for case the way the translations table itself is. The form has kept both
    # off its menus for longer; this is the half an open API can be told.
    dup = c.post("/api/posts", json={"value": "99", "title": "twice over",
                                     "lang": "English"}).json()
    assert c.put(f"/api/posts/{dup['id']}/translations",
                 json={"lang": "english", "title": "x"}).status_code == 422
    assert c.get(f"/api/posts/{dup['id']}").json()["translations"] == []
    assert c.get(f"/api/posts/{dup['id']}/revisions").json() == [], \
        "a refused write left a revision saying somebody replaced the entry"
    c.put(f"/api/posts/{dup['id']}/translations", json={"lang": "한국어", "title": "두 번"})
    assert c.patch(f"/api/posts/{dup['id']}", json={"lang": " 한국어 "}).status_code == 422
    assert c.get(f"/api/posts/{dup['id']}").json()["lang"] == "English", \
        "the entry moved onto its own translation's language anyway"
    # a language nothing is written in yet is still free
    assert c.patch(f"/api/posts/{dup['id']}", json={"lang": "Español"}).status_code == 200

    # a removed translation is recoverable, same as any other edit
    gone = c.delete(f"/api/posts/{tid}/translations/{same['translations'][0]['id']}",
                    params={"author": "zaphod"}).json()
    assert gone["translations"] == []
    last = c.get(f"/api/posts/{tid}/revisions").json()[0]
    back = c.post(f"/api/posts/{tid}/revisions/{last['id']}/restore",
                  json={"author": "arthur"}).json()
    assert [t["title"] for t in back["translations"]] == ["재키 로빈슨 (야구)"]

    # the index stays out of it -- translations are a post-page concern
    assert "translations" not in c.get("/api/posts", params={"value": "42"}).json()[0]

    # ...but search does look inside them, or an English title on a Korean
    # entry would be unfindable in the language the site is written in
    c.put(f"/api/posts/{tid}/translations", json={
        "lang": "English", "title": "Jackie Robinson, number 42", "body": "Brooklyn Dodgers",
    })
    assert [p["id"] for p in c.get("/api/posts", params={"q": "Dodgers"}).json()] == [tid]
    assert len(c.get("/api/posts", params={"q": "Jackie"}).json()) == 1, "matched twice"

    # and the English version is what the index shows a reader who asked for
    # English. That used to be hardcoded here; it is the reader's setting now,
    # and the front end still defaults it to English so this is what most see.
    def index_entry(**params):
        return next(
            e for n in c.get("/api/numbers", params={"format": "INTEGER", **params}).json()
            if n["value"] == "42" for e in n["entries"] if e["id"] == tid
        )

    entry = index_entry(lang="English")
    assert entry["title"] == "Jackie Robinson, number 42"
    assert entry["body"] == "Brooklyn Dodgers"
    assert entry["likes"] == 0, "the count is the post's, not the translation's"

    # asking for nothing substitutes nothing -- the endpoint carries no policy
    # about which language a reader wants
    assert index_entry()["title"] == "Jackie Robinson"
    # nor does a language nobody has written this entry in
    assert index_entry(lang="Volapük")["title"] == "Jackie Robinson"

    # a stranger may edit, and doing so must not erase who wrote it
    edited = c.patch(f"/api/posts/{a['id']}",
                     json={"title": "VANDALISED", "author": "vogon"}).json()
    assert edited["title"] == "VANDALISED"
    assert edited["author"] == "ford", "the original author was overwritten"
    assert edited["edited_by"] == "vogon"
    assert edited["updated_at"] >= edited["created_at"]
    assert edited["tags"] == ["book", "meme"]        # untouched fields survive

    # the previous version, and who replaced it, are both recoverable
    revs = c.get(f"/api/posts/{a['id']}/revisions").json()
    assert len(revs) == 1 and revs[0]["title"].startswith("The Hitch")
    assert revs[0]["author"] == "vogon"
    assert "snapshot" not in revs[0], "fifty whole entries would come down the wire"
    restored = c.post(f"/api/posts/{a['id']}/revisions/{revs[0]['id']}/restore",
                      json={"author": "arthur"}).json()
    assert restored["title"] == "The Hitchhiker's Guide to the Galaxy"
    assert restored["tags"] == ["book", "meme"]
    assert restored["author"] == "ford" and restored["edited_by"] == "arthur"

    # restoring is itself an edit, so it too can be undone
    assert len(c.get(f"/api/posts/{a['id']}/revisions").json()) == 2

    # taking an entry off the wiki needs no snapshot and loses nothing: the row
    # stays, so the history stays whole and showing it again is one column
    admin.set_status(slash["id"], "HIDDEN")
    assert c.get(f"/api/posts/{slash['id']}").status_code == 404
    assert c.get(f"/api/posts/{slash['id']}/revisions").status_code == 404, \
        "a hidden entry's history was readable"
    admin.set_status(slash["id"], "ACTIVE")
    assert c.get(f"/api/posts/{slash['id']}").json()["value"] == "11/22/63"

    # The branch in restore_revision that puts back a post whose *row* is gone
    # is legacy: no route removes a row any more. But the rows the DELETE route
    # that used to exist took away are still out there, and their snapshots are
    # the only copy left of them -- so it stays, and stays covered. Reaching
    # that state now takes the database directly, which is the point.
    c.patch(f"/api/posts/{slash['id']}",
            json={"title": "November 22", "author": "oswald"})
    # said beside the entry and linked to another, so what a resurrection can
    # and cannot give back is on the record here rather than only in a comment
    c.post(f"/api/posts/{slash['id']}/comments", json={"body": "a Tuesday, in fact"})
    beside = c.post("/api/posts", json={"value": "11/23/63",
                                        "title": "the day after"}).json()
    c.post(f"/api/posts/{slash['id']}/links", json={"other_id": beside["id"]})
    # both really there first, or the two assertions after the restore pass by
    # asserting nothing
    assert len(c.get(f"/api/posts/{slash['id']}/comments").json()) == 1
    assert [r["id"] for r in
            c.get(f"/api/posts/{slash['id']}").json()["related"]] == [beside["id"]]
    con = db.connect()
    with con:
        con.execute("DELETE FROM posts WHERE id = ?", (slash["id"],))
    con.close()
    assert c.get(f"/api/posts/{slash['id']}").status_code == 404
    dead = c.get(f"/api/posts/{slash['id']}/revisions").json()[0]
    assert dead["title"] == "11/22/63"
    alive = c.post(f"/api/posts/{slash['id']}/revisions/{dead['id']}/restore",
                   json={"author": "arthur"}).json()
    assert alive["id"] == slash["id"] and alive["value"] == "11/22/63"
    assert alive["author"] == slash["author"], "the original writer was lost"
    assert alive["edited_by"] == "arthur"
    assert alive["tags"] == ["book"], "the tags cascaded away and were not rebuilt"
    assert c.get(f"/api/posts/{slash['id']}").status_code == 200

    # The entry, its tags and its translations come back because a snapshot is
    # what fetch_one shapes. The talk and the links do not and cannot: neither
    # is in there -- a comment is not part of the entry, which is why it is not
    # on fetch_one -- and both tables cascade on posts(id), so the delete took
    # them. A recovery that looks whole and is not is worth an assertion.
    assert c.get(f"/api/posts/{slash['id']}/comments").json() == [], \
        "the talk came back from a snapshot that never held it"
    assert c.get(f"/api/posts/{slash['id']}").json()["related"] == [], \
        "the links came back from a snapshot that never held them"

    # uploads: extension allowlist, server-generated filename
    assert c.post("/api/upload", files={"file": ("evil.svg", b"<svg/>",
                                                 "image/svg+xml")}).status_code == 400
    up = c.post("/api/upload", files={"file": ("../../etc/passwd.png", b"\x89PNG",
                                               "image/png")})
    assert up.status_code == 200 and up.json()["url"].startswith("/uploads/")
    assert ".." not in up.json()["url"]

    # and a ceiling on the directory as a whole: the per-file cap alone still
    # lets one IP push 100 MB a minute onto the disk holding the database
    was, main.UPLOAD_TOTAL_MAX = main.UPLOAD_TOTAL_MAX, main.uploads_bytes()
    try:
        full = c.post("/api/upload", files={"file": ("one.png", b"\x89PNG", "image/png")})
        assert full.status_code == 507, full.status_code
    finally:
        main.UPLOAD_TOTAL_MAX = was

    # the vocabulary is what is in use, so an unused tag is simply not in it
    tags = {t["tag"]: t["count"] for t in c.get("/api/tags").json()}
    assert tags["movie"] == 1 and "anime" not in tags, tags

    # Text is stored in one Unicode normal form. macOS hands over Korean typed
    # in some apps, and every file name, as decomposed jamo; the same word in
    # composed form is a different string to SQLite, so without this "한국어"
    # was two tags, two languages and a search that missed. Every string a
    # write takes -- tags, values, titles, bodies, languages, nicknames -- and
    # every query parameter a read filters on goes through the same fold.
    import unicodedata
    nfc, nfd = "한국어", unicodedata.normalize("NFD", "한국어")
    assert nfc != nfd, "the test needs two spellings to start from"
    ko1 = c.post("/api/posts", json={"value": "3", "title": "세", "tags": [nfc]}).json()
    ko2 = c.post("/api/posts", json={"value": "4", "title": unicodedata.normalize("NFD", "네"),
                                     "tags": [nfd]}).json()
    assert ko2["title"] == "네" and unicodedata.is_normalized("NFC", ko2["title"]), ko2["title"]
    korean = [t for t in c.get("/api/tags").json()
              if unicodedata.normalize("NFC", t["tag"]) == nfc]
    assert korean == [{"tag": nfc, "count": 2}], korean
    assert len(c.get("/api/posts", params={"tag": nfd}).json()) == 2, "a decomposed filter"
    assert len(c.get("/api/posts", params={"q": unicodedata.normalize("NFD", "네")}).json()) >= 1, \
        "a decomposed search misses a composed title"
    def korean_rows():
        return [l for l in c.get("/api/languages").json()
                if unicodedata.normalize("NFC", l["lang"]) == nfc]
    before = sum(l["count"] for l in korean_rows())
    c.put(f"/api/posts/{ko1['id']}/translations", json={"lang": nfc, "title": "k"})
    c.put(f"/api/posts/{ko2['id']}/translations", json={"lang": nfd, "title": "k"})
    assert korean_rows() == [{"lang": nfc, "count": before + 2}], korean_rows()
    # a value too: /n/ is a query on the column, and two spellings are two pages
    v = c.post("/api/posts", json={"value": unicodedata.normalize("NFD", "1960년"),
                                   "title": "x"}).json()
    assert v["value"] == "1960년" and unicodedata.is_normalized("NFC", v["value"])
    assert len(c.get("/api/posts", params={"value": unicodedata.normalize("NFD", "1960년"),
                                           "section": "number"}).json()) == 1
    # and a post carrying the word both ways keeps one row, since
    # (post_id, tag) is the primary key. Rows written before the rule are
    # folded by a migration rather than by every start --
    # `test_the_schema_moves_forward_once` is where that half lives.
    both = c.patch(f"/api/posts/{ko1['id']}",
                   json={"tags": [nfc, nfd], "author": "ed"}).json()
    assert both["tags"] == [nfc], both["tags"]


def test_contributors_count_live_entries_and_edits():
    """A nickname's line is entries it wrote first / revisions it filed, and
    hiding an entry takes both its entry and its edits out of the count."""
    c = TestClient(main.app)
    a = c.post("/api/posts", json={"value": "8128", "title": "perfect",
                                   "author": "tally"}).json()
    b = c.post("/api/posts", json={"value": "8129", "title": "one past",
                                   "author": "tally"}).json()
    c.patch(f"/api/posts/{a['id']}", json={"title": "a perfect number", "author": "tally"})

    def line(name="tally"):
        return next(((x["entries"], x["edits"]) for x in c.get("/api/contributors").json()
                     if x["nickname"] == name), (0, 0))

    assert line() == (2, 1), line()
    # An operator's snapshot is filed under "operator {email}", which a reader
    # could type as a nickname too -- so it is left out by its event row, and
    # renumbering puts nothing on the label's line.
    label = "operator mod@namba.test"
    before = line(label)
    ops = _operator(TestClient(main.app))
    assert ops.post(f"/api/admin/posts/{b['id']}/value",
                    json={"value": "8130", "note": "test"}).status_code == 200
    assert line(label) == before, line(label)
    assert line() == (2, 1), line()
    admin.set_status(a["id"], "HIDDEN")
    assert line() == (1, 0), line()
    admin.set_status(a["id"], "ACTIVE")


def drawn(r):
    """A card og_image drew, as against the static fallback /og/ answers with
    when there is nothing to draw -- which is also a PNG, so the header is
    what tells them apart."""
    return (r.status_code == 200
            and r.headers.get("cache-control") == main.OG_CACHE["Cache-Control"])


def test_hidden_is_invisible():
    """Hiding an entry takes it off the wiki, not out of one view of it.

    Seventeen public reads carry the status condition and missing one leaks the
    body of something an operator took down, so this walks all seventeen: the
    index, the list endpoint the feed and the search share, the entry itself,
    the two vocabularies, its row among another entry's related entries, its
    history, the talk beside it, the contributors' tally, the <head> written server-side for /p/{id},
    the four written for the list pages it appears on, the sitemap handed
    to crawlers, and the two share cards that draw its title into a picture.

    It moves the column through admin.py because that is the only thing that
    can -- the operator's endpoints arrive with the admin router, and this is
    the layer underneath them.
    """
    c = TestClient(main.app)
    p = c.post("/api/posts", json={
        "value": "6174", "title": "Kaprekar's constant",
        "body": "Four digits, four steps, and it is always this.",
        "tags": ["kaprekar"], "lang": "English", "author": "kaprekar",
    }).json()
    pid = p["id"]
    other = c.post("/api/posts", json={"value": "6175", "title": "one along"}).json()
    # the other section, so that /a/{value} is walked too. No tag, no
    # translation and a value of its own: anything it shared with the entry
    # above would keep that row's read alive and the assertion would pass
    # without the condition doing anything.
    ab = c.post("/api/posts", json={"value": "KAP", "format": "ABBR",
                                    "title": "Kaprekar, for short"}).json()
    # and the date section, so /c/{value} is walked as well. Same argument as
    # the abbreviation above: its own value, no tag, no translation.
    cal = c.post("/api/posts", json={"value": "09-17", "format": "CALENDAR",
                                     "title": "Kaprekar, on a day"}).json()
    c.put(f"/api/posts/{pid}/translations",
          json={"lang": "Klingon", "title": "loSmaH", "body": "loS", "author": "worf"})
    c.post(f"/api/posts/{pid}/comments", json={"body": "It really is every time."})
    c.post(f"/api/posts/{pid}/links", json={"other_id": other["id"]})
    c.patch(f"/api/posts/{pid}", json={"title": "Kaprekar constant", "author": "d.r."})

    def move(status):
        """Both entries at once. They are hidden together so that a read which
        forgot LIVE has nowhere to keep the word alive from."""
        admin.set_status(pid, status)
        admin.set_status(ab["id"], status)
        admin.set_status(cal["id"], status)

    def seen():
        """Every way a reader could reach this entry. Unique tag and language on
        purpose: a shared one would be kept alive by somebody else's entry and
        the assertion would pass without the join doing anything."""
        return {
            "index": any(e["id"] == pid for n in c.get("/api/numbers").json()
                         for e in n["entries"]),
            "list": any(x["id"] == pid for x in c.get("/api/posts").json()),
            "search": any(x["id"] == pid for x in
                          c.get("/api/posts", params={"q": "Kaprekar"}).json()),
            "one": c.get(f"/api/posts/{pid}").status_code == 200,
            "tags": any(t["tag"] == "kaprekar" for t in c.get("/api/tags").json()),
            "langs": any(x["lang"] == "Klingon" for x in c.get("/api/languages").json()),
            "related": any(r["id"] == pid for r in
                           c.get(f"/api/posts/{other['id']}").json()["related"]),
            "history": c.get(f"/api/posts/{pid}/revisions").status_code == 200,
            "talk": c.get(f"/api/posts/{pid}/comments").status_code == 200,
            "contributors": any(x["nickname"] == "kaprekar"
                                for x in c.get("/api/contributors").json()),
            "head": "Kaprekar" in c.get(f"/p/{pid}").text,
            # the list pages name their entries in the description and in the
            # JSON-LD ItemList, which is a copy of the title outside the app
            "n-head": "Kaprekar" in c.get("/n/6174").text,
            "a-head": "Kaprekar" in c.get("/a/KAP").text,
            "c-head": "Kaprekar" in c.get("/c/09-17").text,
            "t-head": "Kaprekar" in c.get("/t/kaprekar").text,
            # and the sitemap is a list of every address a crawler should ask
            # for -- a hidden entry's is not one of them
            "sitemap": f"/p/{pid}</loc>" in c.get("/sitemap.xml").text,
            # and the share cards, which draw the title into a picture: a
            # hidden entry's card is the site's static one, not a copy of the
            # words in pixels. One read for the entry, one for the three value
            # sections, walked in all three for the reason the heads are.
            "p-card": drawn(c.get(f"/og/p/{pid}.png")),
            "n-card": drawn(c.get("/og/n.png", params={"v": "6174"})),
            "a-card": drawn(c.get("/og/a.png", params={"v": "kap"})),
            "c-card": drawn(c.get("/og/c.png", params={"v": "09-17"})),
        }

    assert len(seen()) == 17 + 1 + 2, (
        "seventeen reads; search is the second on /api/posts, and the value card"
        " is one read walked in three sections")
    assert all(seen().values()), seen()

    move("HIDDEN")
    assert not any(seen().values()), {k: v for k, v in seen().items() if v}

    # ...and it all comes back, because hiding changed one column and nothing else
    move("ACTIVE")
    assert all(seen().values()), {k: v for k, v in seen().items() if not v}
    revs = c.get(f"/api/posts/{pid}/revisions").json()
    assert len(revs) == 2, "the translation and the edit, both still there"
    assert c.get(f"/api/posts/{pid}").json()["translations"][0]["lang"] == "Klingon"

    # DELETED is as invisible as HIDDEN. The two are kept apart for the operator
    # -- "taken down" against "removed on request" -- not for the reader.
    move("DELETED")
    assert not any(seen().values()), {k: v for k, v in seen().items() if v}
    move("HIDDEN")

    # a write cannot reach a hidden entry either: every one of them asks
    # fetch_one first, and the three that used to ask it afterwards now do not
    assert c.patch(f"/api/posts/{pid}", json={"title": "x"}).status_code == 404
    assert c.post(f"/api/posts/{pid}/like").status_code == 404
    assert c.delete(f"/api/posts/{pid}/like").status_code == 404
    assert c.post(f"/api/posts/{pid}/comments", json={"body": "hi"}).status_code == 404
    assert c.delete(f"/api/posts/{pid}/links/{other['id']}").status_code == 404
    assert c.post(f"/api/posts/{pid}/revisions/{revs[0]['id']}/restore"
                  ).status_code == 404
    assert c.get(f"/api/posts/{pid}").status_code == 404, "a failed write showed it"


def test_no_public_delete():
    """Removing an entry is not a stranger's button any more. The route is gone,
    so the path answers 405 rather than 404 -- GET and PATCH still live there,
    which is how a client can tell "not allowed" from "not found"."""
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "410", "title": "Gone"}).json()
    assert c.delete(f"/api/posts/{p['id']}").status_code == 405
    assert c.get(f"/api/posts/{p['id']}").status_code == 200, "and it is still there"
    admin.set_status(p["id"], "HIDDEN")


def test_likes_are_rate_limited():
    """Every write is limited; like and unlike were the two that were not, so a
    curl loop could farm a count and hammer the database for free. Lowered here
    rather than exercising 20 writes, and put back for the rest of the suite."""
    c = TestClient(main.app)
    a = c.post("/api/posts", json={"value": "7", "title": "Lucky"}).json()
    main._writes.clear()
    main.WRITE_LIMIT = 2
    try:
        assert c.post(f"/api/posts/{a['id']}/like").status_code == 200
        assert c.delete(f"/api/posts/{a['id']}/like").status_code == 200
        assert c.post(f"/api/posts/{a['id']}/like").status_code == 429
    finally:
        main.WRITE_LIMIT = 10_000
        main._writes.clear()


def test_comments():
    """A comment lands beside an entry and not in it: it takes no snapshot, so
    it is not an edit, and it is nowhere on the entry itself -- if it were on
    fetch_one it would ride into every revision taken afterwards. What it does
    share with the entry is the ending: the foreign key here cascades, which is
    the opposite of what the one on revisions deliberately does not do.
    """
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "451", "title": "Fahrenheit 451"}).json()
    pid = p["id"]

    first = c.post(f"/api/posts/{pid}/comments",
                   json={"body": "Paper burns at 451F, or so the title says.",
                         "author": "montag"})
    assert first.status_code == 201, first.text
    assert [x["author"] for x in first.json()] == ["montag"]

    # newest first, and the answer is the whole list, so the client needs no
    # second request to draw what it just wrote
    said = c.post(f"/api/posts/{pid}/comments", json={"body": "233C, really."}).json()
    assert [x["body"] for x in said] == [
        "233C, really.", "Paper burns at 451F, or so the title says."
    ]
    assert said[0]["author"] == "test-nickname"  # the browser supplied its drawn name

    # the shape is checked the way a tag's is: blank is not a remark, and the
    # cap is the cap. COMMENT_MAX is read off main so the two cannot drift here.
    assert c.post(f"/api/posts/{pid}/comments", json={"body": "   "}).status_code == 422
    assert c.post(f"/api/posts/{pid}/comments",
                  json={"body": "x" * (main.COMMENT_MAX + 1)}).status_code == 422
    assert c.post(f"/api/posts/{pid}/comments",
                  json={"body": "x" * main.COMMENT_MAX}).status_code == 201
    assert c.post("/api/posts/999999/comments", json={"body": "hi"}).status_code == 404

    # said beside the entry, so: not on the entry, and not an edit to it
    assert "comments" not in c.get(f"/api/posts/{pid}").json()
    assert c.get(f"/api/posts/{pid}/revisions").json() == []

    # ...and not in the snapshot the next edit takes either. Read out of the
    # column rather than off the wire, because the wire no longer carries a
    # snapshot at all -- and it is the stored one that a restore reads back.
    c.patch(f"/api/posts/{pid}", json={"title": "Fahrenheit 451 (1953)",
                                       "author": "clarisse"})
    rev_id = c.get(f"/api/posts/{pid}/revisions").json()[0]["id"]
    con = db.connect()
    stored = json.loads(con.execute("SELECT snapshot FROM revisions WHERE id = ?",
                                    (rev_id,)).fetchone()["snapshot"])
    con.close()
    assert "comments" not in stored

    # hiding the entry hides the talk with it and gives it all back: the row
    # stays, so the foreign key never fires
    admin.set_status(pid, "HIDDEN")
    assert c.get(f"/api/posts/{pid}/comments").status_code == 404
    admin.set_status(pid, "ACTIVE")
    assert len(c.get(f"/api/posts/{pid}/comments").json()) == 3

    # a purge is the other decision, and the one the cascade is for: the entry,
    # the talk beside it, and the snapshots no foreign key holds
    admin.purge(pid)
    assert c.get(f"/api/posts/{pid}").status_code == 404
    con = db.connect()
    try:
        left = {t: con.execute(
            f"SELECT COUNT(*) FROM {t} WHERE post_id = ?", (pid,)).fetchone()[0]
            for t in ("comments", "revisions", "translations", "post_tags")}
    finally:
        con.close()
    assert left == {"comments": 0, "revisions": 0, "translations": 0,
                    "post_tags": 0}, left


def test_an_operator_hides_a_comment():
    """One remark comes off the wiki and goes back, beside an entry and beside
    a link, and nobody but an operator can do either."""
    c, ops = TestClient(main.app), _operator(TestClient(main.app))
    pid = c.post("/api/posts", json={"value": "452", "title": "One past"}).json()["id"]
    oid = c.post("/api/origins", json={"name": "hc-name", "origin": "hc-origin",
                                       "body": "a story", "author": "ada"}).json()["id"]
    for kind, parent, route in (("posts", pid, "comments"),
                                ("origins", oid, "origin-comments")):
        talk = f"/api/{kind}/{parent}/comments"
        c.post(talk, json={"body": "stays", "author": "ada"})
        bad = c.post(talk, json={"body": "buy pills", "author": "bot"}).json()[0]
        assert set(bad) == {"id", "author", "body", "created_at"}, bad
        url = f"/api/admin/{route}/{bad['id']}/status"

        def set_to(status, who=ops):
            return who.post(url, json={"status": status, "note": "an advert"})

        def public():
            return [x["body"] for x in c.get(talk).json()]

        def seen():
            got = ops.get(f"/api/admin/{kind}/{parent}" + ("/comments" if kind == "origins" else ""))
            rows = got.json() if kind == "origins" else got.json()["comments"]
            return [(x["body"], x["status"]) for x in rows]

        assert set_to("HIDDEN", c).status_code == 401
        assert set_to("DELETED").status_code == 422
        assert set_to("ACTIVE").status_code == 409
        assert set_to("HIDDEN").status_code == 200
        assert public() == ["stays"], public()
        # answered by the write as well as by the read
        said = c.post(talk, json={"body": "new", "author": "ada"}).json()
        assert [x["body"] for x in said] == ["new", "stays"], said
        assert ("buy pills", "HIDDEN") in seen(), seen()
        assert set_to("HIDDEN").status_code == 409
        assert set_to("ACTIVE").status_code == 200
        assert public() == ["new", "buy pills", "stays"], public()
        assert ops.post(f"/api/admin/{route}/999999/status",
                        json={"status": "HIDDEN"}).status_code == 404

        log = [e for e in _events() if e["target_id"] == parent
               and e["target_type"] == kind[:-1] and e["admin_id"]]
        assert sorted(e["action"] for e in log) == ["COMMENT_HIDE", "COMMENT_RESTORE"], log
        assert not any("pills" in (e["meta"] or "") for e in log), "the words are in the log"
    row = next(o for o in ops.get("/api/admin/origins", params={"q": "hc-name"}).json()["rows"])
    assert row["comments"] == 3, row


def test_every_comment_is_in_one_list():
    """Remarks from both tables, newest first, each saying what it is beside."""
    c, ops = TestClient(main.app), _operator(TestClient(main.app))
    pid = c.post("/api/posts", json={"value": "453", "title": "Two past"}).json()["id"]
    oid = c.post("/api/origins", json={"name": "ec-name", "origin": "ec-origin",
                                       "body": "a story", "author": "ada"}).json()["id"]
    ids = {}
    for kind, parent in (("posts", pid), ("origins", oid)):
        for body in ("zq first", "zq 100%"):
            ids[kind, body] = c.post(f"/api/{kind}/{parent}/comments",
                                     json={"body": body, "author": "zed"}).json()[0]["id"]
    con = db.connect()
    with con:  # one second for all four otherwise; the link's come out newest
        con.execute("UPDATE comments SET created_at = '2020-01-01T00:00:00Z' WHERE post_id = ?", (pid,))
        con.execute("UPDATE origin_comments SET created_at = '2020-01-02T00:00:00Z' WHERE origin_id = ?", (oid,))
    con.close()

    def listed(**p):
        got = ops.get("/api/admin/comments", params=p)
        assert got.status_code == 200, got.text
        return got.json()

    assert c.get("/api/admin/comments").status_code == 401
    assert ops.get("/api/admin/comments", params={"status": "DELETED"}).status_code == 422
    got = listed(q="zq")
    assert got["total"] == 4, got
    assert [(r["kind"], r["body"]) for r in got["rows"]] == [
        ("origin", "zq 100%"), ("origin", "zq first"),
        ("post", "zq 100%"), ("post", "zq first")], got
    link, entry = got["rows"][0], got["rows"][2]
    assert (link["parent_id"], link["name"], link["origin"]) == (oid, "ec-name", "ec-origin"), link
    assert (entry["parent_id"], entry["value"], entry["title"]) == (pid, "453", "Two past"), entry
    assert listed(q="zed")["total"] == 4, "a nickname is searched too"
    assert listed(q="100%")["total"] == 2, "% is a character, not a wildcard"
    assert [r["body"] for r in listed(q="zq", limit=1, offset=3)["rows"]] == ["zq first"]

    ops.post(f"/api/admin/comments/{ids['posts', 'zq first']}/status", json={"status": "HIDDEN"})
    assert [(r["kind"], r["body"]) for r in listed(q="zq", status="HIDDEN")["rows"]] == [
        ("post", "zq first")]
    assert listed(q="zq", status="ACTIVE")["total"] == 3
    ops.post(f"/api/admin/posts/{pid}/status", json={"status": "HIDDEN"})
    assert [r["parent_status"] for r in listed(q="zq")["rows"]] == [
        "ACTIVE", "ACTIVE", "HIDDEN", "HIDDEN"]


def test_purge_takes_the_words_that_asked_for_it():
    """A removal request restates what it wants removed -- the number, the
    address, the name -- so `purge` blanks the two free-text columns and keeps
    their rows. The row is the record that somebody asked and an operator
    agreed, which is why the schema leaves the foreign key off in the first
    place; the prose is the thing the purge was for.

    The sweep at the end is the assertion worth having. `detail` is the only
    place either sentence lives -- both write routes hand `reason` to events and
    never this -- so a copy turning up in any column of any table is a purge
    that stopped short, and this notices without being told where to look.
    """
    c = TestClient(main.app)
    pid = c.post("/api/posts",
                 json={"value": "0117", "title": "A telephone number"}).json()["id"]

    asked = "take this down, 0117-33-5-244 is my house"
    said = "that is my address in the body, flat four Lammermoor Terrace"
    assert c.post(f"/api/posts/{pid}/delete-request",
                  json={"reason": "OTHER", "detail": asked,
                        "author": "thom"}).status_code == 201
    assert c.post(f"/api/posts/{pid}/report",
                  json={"reason": "ABUSE", "detail": said}).status_code == 201

    admin.purge(pid)

    con = db.connect()
    try:
        req = con.execute("SELECT * FROM delete_requests WHERE post_id = ?",
                          (pid,)).fetchone()
        rep = con.execute("SELECT * FROM reports WHERE post_id = ?",
                          (pid,)).fetchone()
        assert req is not None and rep is not None, "both rows outlive the entry"
        assert (req["detail"], rep["detail"]) == ("", ""), \
            (req["detail"], rep["detail"])

        # what is left is still a decision to read: who asked, for what reason,
        # about which entry, and where it stood when the entry went
        assert (req["post_id"], req["reason"], req["requested_by"],
                req["status"]) == (pid, "OTHER", "thom", "PENDING")
        assert (rep["post_id"], rep["reason"], rep["status"]) == (pid, "ABUSE", "OPEN")

        tables = [r["name"] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")]
        for table in tables:
            for row in con.execute(f"SELECT * FROM {table}"):
                for col, val in dict(row).items():
                    for needle in (asked, said):
                        assert needle not in str(val), (table, col, needle)
    finally:
        con.close()


def test_every_write_decides_inside_the_lock():
    """One rule for the nineteen public writes that decide: the read a route
    decides on runs with the write lock already held.

    Nineteen of twenty, because a create decides nothing about another row --
    `resolve_format` is pure, and an entry under a value that already has ten
    is normal here. So it is not probed: there is no read to catch it holding,
    and a probe that fired on a pure call would report the rule as kept by a
    route that has nothing to keep.

    The rule needs stating because `with con:` is not it. Python's sqlite3 in
    legacy isolation mode issues its BEGIN before the first *write*, so a SELECT
    earlier in the block holds nothing -- and in WAL that never fails, it just
    answers about the database as it was. `db.writing` takes the lock up front.

    Probed rather than reasoned about, and probed from *outside*: at the moment
    of the deciding read a second connection tries to take the write lock with
    no timeout, and being refused is the whole assertion. `con.in_transaction`
    cannot say this -- it is true of a deferred transaction as well, which is
    the transaction that holds nothing. Only another writer being turned away
    proves the lock is there.

    The *first* probed call in each request is that route's deciding read. A
    later `fetch_one` runs after the commit to build the response, which is why
    it is the first call that is checked and not all of them.
    """
    seen, log = set(), []

    def held():
        """Whether somebody is holding the write lock at this instant."""
        spy = sqlite3.connect(db.DB_PATH, timeout=0)
        try:
            spy.execute("BEGIN IMMEDIATE")
            spy.rollback()
            return False
        except sqlite3.OperationalError:
            return True
        finally:
            spy.close()

    def watch(name, fn):
        def probe(*a, **k):
            seen.add(name)
            log.append((name, held()))
            return fn(*a, **k)
        return probe

    where = [(main, "fetch_one"), (store, "fetch_one"),
             (main, "_already_open"), (main, "guard_public"),
             (main, "leads_back"), (main, "live_origin")]
    real = [(mod, name, getattr(mod, name)) for mod, name in where]
    for mod, name in where:
        setattr(mod, name, watch(name, dict((n, f) for _, n, f in real)[name]))

    c = TestClient(main.app)
    try:
        def locked(what, call):
            """Run one write and report where its first deciding read ran."""
            log.clear()
            res = call()
            assert log, f"{what} decided on nothing -- the probe saw no read"
            assert log[0][1] is True, (what, log[:3])
            return res

        # two entries for eleven of the writes below to decide about. Not through
        # locked(): a create is the write with nothing to decide, and the probe
        # would see no read at all.
        a = c.post("/api/posts", json={
            "value": "1123", "title": "A fig tree", "tags": ["plants"]}).json()
        b = c.post("/api/posts", json={
            "value": "1124", "title": "The one beside it"}).json()
        pid, other = a["id"], b["id"]

        locked("edit", lambda: c.patch(f"/api/posts/{pid}",
                                      json={"body": "figs", "author": "hesse"}))
        locked("translate", lambda: c.put(f"/api/posts/{pid}/translations", json={
            "lang": "Korean", "title": "무화과", "body": "나무"}))
        tr = c.get(f"/api/posts/{pid}").json()["translations"][0]["id"]
        locked("untranslate",
               lambda: c.delete(f"/api/posts/{pid}/translations/{tr}"))
        locked("like", lambda: c.post(f"/api/posts/{pid}/like"))
        locked("unlike", lambda: c.delete(f"/api/posts/{pid}/like"))
        locked("comment", lambda: c.post(f"/api/posts/{pid}/comments",
                                        json={"body": "it is a fig"}))
        locked("link", lambda: c.post(f"/api/posts/{pid}/links",
                                     json={"other_id": other}))
        locked("unlink", lambda: c.delete(f"/api/posts/{pid}/links/{other}"))
        locked("delete-request", lambda: c.post(
            f"/api/posts/{pid}/delete-request", json={"reason": "OTHER"}))
        locked("report", lambda: c.post(f"/api/posts/{pid}/report",
                                       json={"reason": "SPAM"}))
        rev = c.get(f"/api/posts/{pid}/revisions").json()[0]["id"]
        locked("restore", lambda: c.post(
            f"/api/posts/{pid}/revisions/{rev}/restore", json={"author": "hesse"}))
        # the twelfth is not about an entry: an Origins link decides whether
        # it would close a loop, and two halves of one filed together must
        # not both read a table that holds neither
        locked("origin", lambda: c.post("/api/origins", json={
            "name": "lock-fig", "origin": "lock-ficus", "body": "its Latin name",
            "author": "hesse"}))
        oid = c.get("/api/origins").json()[-1]["id"]
        locked("edit an origin", lambda: c.patch(
            f"/api/origins/{oid}", json={"body": "ficus", "author": "hesse"}))
        orev = c.get(f"/api/origins/{oid}/revisions").json()[0]["id"]
        locked("restore an origin", lambda: c.post(
            f"/api/origins/{oid}/revisions/{orev}/restore", json={"author": "hesse"}))
        locked("comment on an origin", lambda: c.post(
            f"/api/origins/{oid}/comments", json={"body": "a fig", "author": "hesse"}))
        locked("report an origin", lambda: c.post(
            f"/api/origins/{oid}/report", json={"reason": "SPAM"}))
        locked("ask for an origin to go", lambda: c.post(
            f"/api/origins/{oid}/delete-request",
            json={"reason": "OTHER", "author": "hesse"}))
        locked("like an origin", lambda: c.post(f"/api/origins/{oid}/like"))
        locked("unlike an origin", lambda: c.delete(f"/api/origins/{oid}/like"))
    finally:
        for mod, name, fn in real:
            setattr(mod, name, fn)

    # ...and the probe reached every kind of deciding read there is, so none of
    # the nineteen passed by touching nothing
    assert seen == {"fetch_one", "_already_open", "guard_public", "leads_back",
                    "live_origin"}, seen


def test_linking_a_pair_twice_is_one_event():
    """`INSERT OR IGNORE` makes a second Link on the same pair a no-op, and an
    append-only log must not carry a row for a no-op.

    `remove_link`'s comment named this asymmetry from the other side -- "the
    sibling routes here already guard on rowcount; this one did not" -- and by
    then it was `add_link` that did not. It counts: /api/admin/abuse totals a
    client's writes, and that total is what a block gets decided on.
    """
    c = TestClient(main.app)
    x = c.post("/api/posts", json={"value": "8001", "title": "one end"}).json()
    y = c.post("/api/posts", json={"value": "8002", "title": "the other"}).json()

    def links():
        con = db.connect()
        try:
            return con.execute(
                """SELECT COUNT(*) FROM events
                   WHERE action = 'LINK' AND target_id = ?""", (x["id"],)
            ).fetchone()[0]
        finally:
            con.close()

    assert c.post(f"/api/posts/{x['id']}/links",
                  json={"other_id": y["id"], "author": "maestr.oh"}).status_code == 201
    assert links() == 1
    assert _events(action="LINK")[-1]["actor"] == "maestr.oh"
    # same pair, same answer, and the caller cannot tell -- which is the point:
    # it is already linked, so 201 is true
    assert c.post(f"/api/posts/{x['id']}/links",
                  json={"other_id": y["id"]}).status_code == 201
    assert links() == 1, "a link that was already there wrote a second row"
    assert [r["id"] for r in
            c.get(f"/api/posts/{x['id']}").json()["related"]] == [y["id"]]


def test_saving_an_unchanged_entry_is_not_an_edit():
    """Side panels save immediately. Pressing the form's Save afterwards must
    not invent a revision or a second activity row for unchanged content.
    """
    c = TestClient(main.app)
    post = c.post("/api/posts", json={
        "value": "8003", "title": "unchanged", "author": "first",
    }).json()
    before_events = len(_events(target_id=post["id"]))
    before_revisions = len(c.get(f"/api/posts/{post['id']}/revisions").json())

    saved = c.patch(f"/api/posts/{post['id']}", json={
        "value": post["value"], "format": post["format"],
        "title": post["title"], "body": post["body"],
        "image": post["image"], "lang": post["lang"],
        "grouped": post["grouped"], "in_memoriam": post["in_memoriam"],
        "on_this_day": post["on_this_day"],
        "year": post["year"], "tags": post["tags"],
        "base_updated_at": post["updated_at"], "author": "maestr.oh",
    })

    assert saved.status_code == 200
    assert len(_events(target_id=post["id"])) == before_events
    assert len(c.get(f"/api/posts/{post['id']}/revisions").json()) == before_revisions


def test_a_public_write_requires_a_nickname():
    """The browser offers an English generated name, but the open API must
    still refuse to turn a missing, blank or old generic name into a byline.
    """
    c = _TestClient(main.app)
    for body in (
        {"value": "8004", "title": "missing"},
        {"value": "8004", "title": "blank", "author": "   "},
        {"value": "8004", "title": "generic", "author": "anonymous"},
    ):
        assert c.post("/api/posts", json=body).status_code == 422
    made = c.post("/api/posts", json={
        "value": "8004", "title": "named", "author": "bright-otter",
    })
    assert made.status_code == 201
    assert made.json()["author"] == "bright-otter"


def test_a_500_leaves_a_row_in_the_log():
    """The one log this repo has is where a crash belongs, and the dashboard
    already draws it.

    `raise_server_exceptions=False` because Starlette re-raises after calling
    the handler so the server can still log it -- which is also why the stdout
    traceback is untouched by this. The stand-in break is `seo.index_html`,
    since the real one this closes was exactly there: a backslash in a title
    reaching `re.sub` as a replacement string.
    """
    broken = TestClient(main.app, raise_server_exceptions=False)
    real = seo.index_html
    seo.index_html = lambda *a, **k: (_ for _ in ()).throw(ValueError("boom"))
    try:
        res = broken.get("/")
    finally:
        seo.index_html = real
    assert res.status_code == 500, res.status_code
    assert "nothing you sent was saved" in res.json()["detail"], res.text

    con = db.connect()
    try:
        row = con.execute(
            "SELECT * FROM events WHERE action = 'ERROR' ORDER BY id DESC"
        ).fetchone()
        assert row is not None, "the crash went nowhere"
        # nobody decided this, and it is about no entry
        assert row["admin_id"] is None and row["target_type"] is None
        assert row["ip_hash"], "an error still says which client hit it"
        meta = json.loads(row["meta"])
        assert meta["error"] == "ValueError", meta
        # the route's *pattern*, never the path as typed: a crash on a path a
        # stranger composed would otherwise sit forever in the one table
        # `purge` cannot reach
        assert meta["route"] == "GET /{path:path}", meta
        assert meta["where"].startswith("test_namba.py:"), meta
        # and never the message, for the same reason
        assert "boom" not in row["meta"], row["meta"]
    finally:
        con.close()

    # The two back-office queries, called as functions rather than over a signed-in
    # client: creating an operator here would make this test the *first* account
    # in the process, and being first is what test_admin_accounts asserts about
    # its own. What is being checked is the SQL either way.
    con = db.connect()
    try:
        feed = lambda k: {e["action"] for e in admin_api.activity(  # noqa: E731
            kind=k, limit=50, offset=0, _=None, con=con)["rows"]}
        assert "ERROR" in feed("all"), "the dashboard's own feed has to show it"
        assert "ERROR" not in feed("anon"), "a 500 is not a change to the wiki"

        # a write is a write and a crash is not one, or the single number that
        # says whether a spam wave is happening counts the server falling over
        before = admin_api.stats(_=None, con=con)["writes_1h"]
    finally:
        con.close()
    seo.index_html = lambda *a, **k: (_ for _ in ()).throw(KeyError("k"))
    try:
        assert TestClient(main.app, raise_server_exceptions=False
                          ).get("/").status_code == 500
    finally:
        seo.index_html = real
    con = db.connect()
    try:
        assert admin_api.stats(_=None, con=con)["writes_1h"] == before
    finally:
        con.close()

    # the case this runs in is the case where the database is what broke, so
    # the handler failing must still answer the request
    dead, events.record = events.record, lambda *a, **k: 1 / 0
    seo.index_html = lambda *a, **k: (_ for _ in ()).throw(ValueError("boom"))
    try:
        again = TestClient(main.app, raise_server_exceptions=False).get("/")
    finally:
        seo.index_html, events.record = real, dead
    assert again.status_code == 500, "a handler that raises answers nothing"


def test_upload_gc_keeps_what_history_points_at():
    """A picture is not orphaned just because no live entry shows it: a revision
    snapshot holds the path a restore hands back, a body can carry one in
    markdown, and a fresh upload may be sitting in a form nobody has saved yet.
    Only the last of the five below is really rubbish.
    """
    import time

    import gc_uploads

    c = TestClient(main.app)

    def put(name, days_old=0):
        path = os.path.join(main.UPLOAD_DIR, name)
        with open(path, "wb") as fh:
            fh.write(b"x" * 32)
        aged = time.time() - days_old * 86400
        os.utime(path, (aged, aged))
        return path

    shown, replaced, in_body, fresh, rubbish = (
        put("shown.png", 9), put("replaced.png", 9), put("inbody.png", 9),
        put("fresh.png"), put("rubbish.png", 9))

    # /uploads is the one place a stranger's bytes come back off our own
    # origin, and the upload route never looks inside the file -- so the type
    # StaticFiles guesses from the name has to be binding rather than a hint
    served = c.get("/uploads/shown.png")
    assert served.headers["x-content-type-options"] == "nosniff", served.headers
    assert c.get("/api/tags").headers["x-content-type-options"] == "nosniff"

    p = c.post("/api/posts", json={"value": "8", "title": "with a picture",
                                   "image": "/uploads/replaced.png"}).json()
    c.patch(f"/api/posts/{p['id']}", json={"image": "/uploads/shown.png"})
    c.post("/api/posts", json={"value": "9", "title": "in the prose",
                               "body": "look at it: ![](/uploads/inbody.png)"})

    gc_uploads.sweep(delete=True)
    assert os.path.exists(shown), "the live entry's picture"
    assert os.path.exists(replaced), "a revision still hands this path back"
    assert os.path.exists(in_body), "referenced from a body, not from the column"
    assert os.path.exists(fresh), "may be in a form nobody has saved yet"
    assert not os.path.exists(rubbish), "nothing points at it and it is not new"


def test_upload_does_not_hold_the_event_loop():
    """`upload` is a plain `def`, so Starlette runs it in the threadpool.

    It is the heaviest route here and every part of it is blocking: it stats
    every file in the uploads directory, writes up to 5 MB, and opens a
    transaction. In an `async def` all three run *on* the event loop, and
    every other request waits behind them -- which on this wiki is every page
    load, since /p/42 reads the database for its own <head>.

    Asserted on the function rather than by timing two requests: TestClient
    funnels everything through one portal thread, so the timing test that
    would show it cannot be written here.
    """
    import inspect

    assert not inspect.iscoroutinefunction(main.upload), \
        "upload runs its blocking I/O on the event loop"
    # and it still works, which is the half the assertion above cannot see
    c = TestClient(main.app)
    r = c.post("/api/upload", files={"file": ("x.png", b"\x89PNG" * 20, "image/png")})
    assert r.status_code == 200, r.text
    name = r.json()["url"]
    assert name.startswith("/uploads/") and name.endswith(".png"), name
    assert os.path.getsize(os.path.join(main.UPLOAD_DIR, os.path.basename(name))) == 80
    # the cap still bites, which is the read that has to happen before the write
    big = c.post("/api/upload", files={"file": ("b.png", b"x" * (main.MAX_UPLOAD + 1),
                                                "image/png")})
    assert big.status_code == 413, big.status_code



def test_the_database_has_one_timestamp_format():
    """Every date column is written by `db.now()`, seeded rows included.

    Two spellings of one instant sort against each other, because these are
    TEXT columns compared as text: "…T06:00:00Z" and "…T06:00:00+00:00" are
    the same second, and 'Z' sorts after '+', so a seeded entry and a written
    one interleave by their punctuation rather than by their time.
    """
    import re

    import seed

    con = db.connect()
    try:
        before = {r[0] for r in con.execute("SELECT id FROM posts")}
        seed.load([{"value": "58", "format": "INTEGER", "sort_key": 58.0,
                    "title": "seeded", "body": "", "tags": ["book"]}])
        rows = con.execute(
            "SELECT created_at, updated_at FROM posts WHERE id NOT IN (%s)"
            % (",".join("?" * len(before)) or "0"), tuple(before)).fetchall()
    finally:
        con.close()
    assert rows, "the seeder wrote nothing"
    stamp = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
    for row in rows:
        assert stamp.match(row["created_at"]), row["created_at"]
        assert row["updated_at"] == row["created_at"], dict(row)
    # the shape db.now() answers with, so the two cannot drift apart
    assert stamp.match(db.now()), db.now()



def test_a_session_that_expired_does_not_stay_in_the_table():
    """Signing in sweeps the sessions that have run out.

    Nothing else does. `end_session` takes the one being signed out of and
    `admin.py` takes an account's when it is revoked, so without this every
    session ever issued stays for the life of the database -- rows that
    cannot authenticate anything (the join carries `expires_at > ?`) and are
    only a list of when somebody was signed in. Swept on login because that is
    the write that adds one and it is rare.
    """
    con = db.connect()
    try:
        with con:
            # straight in, rather than through admin.add_admin: that makes the
            # first account a SUPER_ADMIN, and this test wants an id to hang a
            # session on rather than to be the wiki's first operator
            who = con.execute(
                """INSERT INTO admins (email, password_hash, created_at)
                   VALUES ('sweeper@x.test', 'x', ?)""", (db.now(),)).lastrowid
            con.execute("DELETE FROM admin_sessions")
            con.execute(
                """INSERT INTO admin_sessions (token_hash, admin_id, created_at,
                                               expires_at, ip_hash)
                   VALUES ('deadhash', ?, '2026-01-01T00:00:00+00:00',
                           '2026-01-02T00:00:00+00:00', 'x')""", (who,))
        assert con.execute("SELECT COUNT(*) FROM admin_sessions").fetchone()[0] == 1
        with con:
            auth.start_session(con, who, "live")
        left = [r[0] for r in con.execute("SELECT token_hash FROM admin_sessions")]
        assert "deadhash" not in left, left
        assert len(left) == 1, left
    finally:
        # and out again, because the whole suite shares one database and
        # `add_admin` makes the *first* account a SUPER_ADMIN -- an operator
        # left here by this test is one `test_admin_accounts` would not be.
        # The session goes with it: admin_sessions cascades on admins(id).
        with con:
            con.execute("DELETE FROM admins WHERE email = 'sweeper@x.test'")
        con.close()




def test_the_shell_commands_do_not_build_the_app():
    """`admin.py` and `gc_uploads.py` import no app.

    Both run from a shell and a cron and never serve a request, so neither
    should have to construct every route -- and run `db.init()` as a side
    effect -- to find out where the uploads directory is. That is `db.py`'s
    to answer, beside where the database is.

    In a subprocess, because this suite imports `main` at the top: sys.modules
    in here has it whatever those two files do.
    """
    import subprocess
    import sys as _sys

    out = subprocess.run(
        [_sys.executable, "-c",
         "import sys, admin, gc_uploads; print('main' in sys.modules)"],
        cwd=db.DIR, capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "False", out.stdout or out.stderr



def test_the_schema_moves_forward_once():
    """`db.init()` runs the steps a database has not seen, and does not ask
    again.

    Two of them are data passes -- the lower-case tag rule and the NFC fold --
    and both scan every row of six tables. Asked on every start, as they were,
    that is a full scan per process on a file that only ever grows. Numbered,
    they are a line drawn under a database once, recorded in the file itself
    (`PRAGMA user_version`).

    Its own database, not the suite's: this calls `init()` several times and
    stamps the version back by hand, which is not a thing to do to the file
    every other test is reading.
    """
    import unicodedata

    was = db.DB_PATH
    db.DB_PATH = os.path.join(_tmp, "migrations.db")
    try:
        # a new file has every column SCHEMA declares and no rows, so it is
        # stamped at the end of the list rather than walked through it
        db.init()
        con = db.connect()
        latest = len(db.MIGRATIONS)
        assert latest, "there are no migrations to number"
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest
        columns = {r["name"] for r in con.execute("PRAGMA table_info(posts)")}
        assert {"edited_by", "lang", "grouped", "in_memoriam", "on_this_day", "year",
                "status"} <= columns, columns

        # a database from before the list was numbered: version 0, and rows in
        # the shapes the passes exist to fix
        with con:
            con.execute("PRAGMA user_version = 0")
            con.execute(
                """INSERT INTO posts (id, value, format, title, created_at, updated_at)
                   VALUES (1, '7', 'INTEGER', 'seven', ?, ?)""", (db.now(), db.now()))
            con.execute("INSERT INTO post_tags (post_id, tag) VALUES (1, 'BOOK')")
            con.execute("UPDATE posts SET title = ? WHERE id = 1",
                        (unicodedata.normalize("NFD", "한국어"),))
        db.init()
        assert [r[0] for r in con.execute("SELECT tag FROM post_tags")] == ["book"]
        assert con.execute("SELECT title FROM posts WHERE id = 1").fetchone()[0] == "한국어"
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest

        # ...and it is not asked a third time. Nothing can write an unfolded
        # row through the app any more -- every request model and `write_tags`
        # fold on the way in -- so the only way to see this is to go behind it,
        # which is what the next two lines do.
        with con:
            con.execute("INSERT INTO post_tags (post_id, tag) VALUES (1, 'FILM')")
        db.init()
        assert "FILM" in [r[0] for r in con.execute("SELECT tag FROM post_tags")], \
            "the pass ran again on a database that had already had it"

        # The ALTER arms, which nothing else in this suite walks: every
        # database a test makes takes its columns from SCHEMA, so a step that
        # adds one to a database that already exists is always a no-op here and
        # only ever runs for real on the deployed file. Dropping the columns and
        # standing the version back to just before the first of their steps is
        # the one way to watch them happen. Off `.index()` rather than a
        # literal, so appending a step later does not quietly stop testing
        # these.
        #
        # The column added here is `birth_death`, because that is the name
        # step 4 adds it under; the rename at the foot of the list is what
        # leaves the database spelling it `in_memoriam`, and the assertion
        # below is therefore also the assertion that the rename ran.
        with con:
            con.execute("ALTER TABLE posts DROP COLUMN in_memoriam")
            con.execute("ALTER TABLE posts DROP COLUMN on_this_day")
            con.execute("ALTER TABLE posts DROP COLUMN year")
            con.execute("PRAGMA user_version = %d"
                        % db.MIGRATIONS.index(db._birth_death_column))
        db.init()
        columns = {r["name"] for r in con.execute("PRAGMA table_info(posts)")}
        assert {"in_memoriam", "on_this_day", "year"} <= columns, columns
        row = con.execute(
            "SELECT in_memoriam, on_this_day, year FROM posts WHERE id = 1").fetchone()
        assert row["in_memoriam"] == 0 and row["on_this_day"] == 0, \
            "an entry written before the fold existed was put in it"
        assert row["year"] is None, "a year nobody wrote was invented"
        assert "birth_death" not in columns, \
            "the flag was copied to its new name rather than renamed"
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest

        # ...and the rename on its own, which is the one step that has to
        # carry a value rather than write a default. Standing the table back
        # into the shape it had before it -- the old column, with the flag set
        # on a row -- is the only way to see that the value came across.
        with con:
            con.execute("ALTER TABLE posts DROP COLUMN in_memoriam")
            con.execute("ALTER TABLE posts ADD COLUMN birth_death "
                        "INTEGER NOT NULL DEFAULT 0")
            con.execute("UPDATE posts SET birth_death = 1 WHERE id = 1")
            con.execute("PRAGMA user_version = %d"
                        % db.MIGRATIONS.index(db._birth_death_is_now_in_memoriam))
        db.init()
        columns = {r["name"] for r in con.execute("PRAGMA table_info(posts)")}
        assert "in_memoriam" in columns and "birth_death" not in columns, columns
        assert con.execute(
            "SELECT in_memoriam FROM posts WHERE id = 1").fetchone()[0] == 1, \
            "the rename dropped the flag the row was carrying"
        assert con.execute("PRAGMA user_version").fetchone()[0] == latest

        # a remark made before one could be hidden is still on the wiki
        with con:
            con.execute("ALTER TABLE comments DROP COLUMN status")
            con.execute("ALTER TABLE origin_comments DROP COLUMN status")
            con.execute("INSERT INTO comments (post_id, body, created_at) VALUES (1, 'x', ?)",
                        (db.now(),))
            con.execute("PRAGMA user_version = %d"
                        % db.MIGRATIONS.index(db._comment_status_columns))
        db.init()
        assert con.execute("SELECT status FROM comments").fetchone()[0] == "ACTIVE"
        assert "status" in {r["name"] for r in con.execute("PRAGMA table_info(origin_comments)")}
        con.close()
    finally:
        db.DB_PATH = was



def test_a_snapshot_is_its_own_shape():
    """What a revision stores is a named list of fields, not whatever
    `fetch_one` answers with.

    The two were one dict, so a key added to the single-post view landed in
    every snapshot taken from then on -- silently, for good, in the one table
    nothing rewrites. That is the trap `CLAUDE.md` warns about for comments,
    and the warning was the only thing holding it.

    The set is asserted literally on purpose: a key added to `fetch_one` must
    not change it, and a key added to `store.SNAPSHOT_FIELDS` has to be
    somebody's decision rather than a side effect of one.
    """
    c = TestClient(main.app)
    made = c.post("/api/posts", json={"value": "1123", "title": "before",
                                      "body": "b", "tags": ["myth"]}).json()
    c.put(f"/api/posts/{made['id']}/translations",
          json={"lang": "한국어", "title": "제목"})
    c.patch(f"/api/posts/{made['id']}", json={"title": "after", "author": "ed"})

    con = db.connect()
    try:
        snap = json.loads(con.execute(
            "SELECT snapshot FROM revisions WHERE post_id = ? ORDER BY id DESC LIMIT 1",
            (made["id"],)).fetchone()[0])
        # and out again. The suite shares one database, and a translation left
        # here is a language in `/api/languages` that `test_api_round_trip`
        # asserts the whole of. The cascade takes the translation and the tags;
        # `revisions` has no foreign key, which is the point of it, so those go
        # by hand -- the same two statements `admin.py purge` runs.
        with con:
            con.execute("DELETE FROM revisions WHERE post_id = ?", (made["id"],))
            con.execute("DELETE FROM posts WHERE id = ?", (made["id"],))
    finally:
        con.close()
    assert set(snap) == {
        "value", "format", "sort_key", "title", "body", "image", "lang",
        "grouped", "in_memoriam", "on_this_day", "year", "author", "edited_by", "likes",
        "created_at", "updated_at", "tags", "translations",
    }, sorted(snap)
    # `id` is not one: `revisions.post_id` is the column that says which entry
    # this was. `status` is not content -- hiding takes no snapshot and a
    # restore must not put a hidden entry back on the wiki. `bucket` is
    # computed from the format and the sort key sitting beside it.
    assert not {"id", "status", "bucket"} & set(snap), sorted(snap)
    assert snap["title"] == "before" and [t["lang"] for t in snap["translations"]] == ["한국어"]


def test_a_snapshot_written_by_an_older_version_still_restores():
    """A revision from before the shape was named is still a revision.

    Every snapshot in every database today carries `id`, `status` and
    `bucket`, because it was `fetch_one`'s dict. A restore reads the fields it
    needs by name and ignores the rest, so the extra keys are inert -- and
    this is the test that says so, since nothing else in the suite can write
    one of those rows any more.
    """
    c = TestClient(main.app)
    live = c.post("/api/posts", json={"value": "1124", "title": "as it stands",
                                      "author": "first", "in_memoriam": True,
                                      "year": 1124}).json()
    old = {
        "id": live["id"], "value": "1124", "format": "INTEGER", "sort_key": 1124.0,
        "title": "as it was", "body": "the old body", "image": None, "lang": None,
        "grouped": 0, "author": "first", "edited_by": None, "likes": 3,
        "status": "ACTIVE", "bucket": "1000", "tags": ["book"],
        "translations": [], "created_at": live["created_at"],
        "updated_at": live["updated_at"],
    }
    con = db.connect()
    try:
        with con:
            rev = con.execute(
                "INSERT INTO revisions (post_id, snapshot, author, at) VALUES (?,?,?,?)",
                (live["id"], json.dumps(old), "first", db.now())).lastrowid
    finally:
        con.close()

    back = c.post(f"/api/posts/{live['id']}/revisions/{rev}/restore",
                  json={"author": "arthur"}).json()
    assert back["title"] == "as it was", back["title"]
    assert back["body"] == "the old body" and back["tags"] == ["book"]
    assert back["author"] == "first", "the first writer is not the restorer"
    assert back["edited_by"] == "arthur"
    # the dated-fold columns that came after this shape: a snapshot that says nothing
    # about them puts the defaults back, not the live row's values
    assert back["in_memoriam"] is False, "a snapshot from before the fold put the entry in it"
    assert back["on_this_day"] is False, "an old snapshot invented a historical event"
    assert back["year"] is None, "a snapshot from before the year invented one"

    con = db.connect()
    try:
        with con:
            con.execute("DELETE FROM revisions WHERE post_id = ?", (live["id"],))
            con.execute("DELETE FROM posts WHERE id = ?", (live["id"],))
    finally:
        con.close()



def test_a_snapshot_that_spells_the_flag_the_old_way_still_restores():
    """`in_memoriam` was stored as `birth_death`, and revisions were not rewritten.

    The column took the name of the fold it draws; `revisions` is the one
    table nothing here rewrites, so every snapshot older than that rename
    still spells the key the other way. Read as absent, the flag is false: a
    restore would quietly take an entry out of the In Memoriam fold it was
    being restored into, and answer 200 doing it, and the operator's diff
    would report a death that stopped being one.

    `store.load_snapshot` is the one reader both go through, so it is tested
    here directly as well as through the route -- a second caller added later
    that parses the JSON itself is the way this comes back.
    """
    read = store.load_snapshot(json.dumps({"birth_death": 1, "on_this_day": 0}))
    assert read["in_memoriam"] == 1, read
    assert "birth_death" not in read, "both spellings reached the caller"
    # a snapshot older than the column still reads as the column's default
    assert store.load_snapshot("{}")["in_memoriam"] is False

    c = TestClient(main.app)
    live = c.post("/api/posts", json={"value": "12-25", "format": "CALENDAR",
                                      "title": "an ordinary christmas",
                                      "body": "", "author": "first"}).json()
    assert live["in_memoriam"] is False, live
    old = {
        "value": "12-25", "format": "CALENDAR", "sort_key": 1225.0,
        "title": "a death", "body": "", "image": None, "lang": None,
        "grouped": 0, "birth_death": 1, "year": 800, "author": "first",
        "edited_by": None, "likes": 0, "tags": [], "translations": [],
        "created_at": live["created_at"], "updated_at": live["updated_at"],
    }
    con = db.connect()
    try:
        with con:
            rev = con.execute(
                "INSERT INTO revisions (post_id, snapshot, author, at) VALUES (?,?,?,?)",
                (live["id"], json.dumps(old), "first", db.now())).lastrowid
    finally:
        con.close()

    back = c.post(f"/api/posts/{live['id']}/revisions/{rev}/restore",
                  json={"author": "arthur"}).json()
    assert back["in_memoriam"] is True, \
        "a revision older than the rename came back out of the fold"
    assert back["year"] == 800, back["year"]
    assert back["on_this_day"] is False, back["on_this_day"]

    con = db.connect()
    try:
        with con:
            con.execute("DELETE FROM revisions WHERE post_id = ?", (live["id"],))
            con.execute("DELETE FROM posts WHERE id = ?", (live["id"],))
    finally:
        con.close()


def test_a_value_is_stored_as_it_was_typed():
    """Two spellings of one quantity are two entries at two addresses.

    `007` is not `7`: it is a licence to kill, an area code, a flight number.
    `9:41` is not `09:41`: one is how a keynote writes it. `10:04pm` is not
    `10:04PM`, and `3.10` is not `3.1`, for the weaker version of the same
    reason -- the wiki does not get to decide how somebody writes the number
    they are writing about (ADR-0005).

    That is not in tension with the two values this wiki *does* fold. A
    grouping separator comes out because `posts.grouped` keeps it and puts it
    back; a second writer's `ufo` becomes `UFO` because the first writer's
    spelling is what is stored and the word is not changed by having one. The
    line is that nothing is taken from a value unless something keeps it, and
    nothing here would keep a leading zero.

    So this is a test about addresses, not about parsing: each of these is its
    own page, and the sort key they share is what puts them next to each other
    on the index rather than on top of each other.
    """
    c = TestClient(main.app)
    pairs = [
        ("INTEGER", ["7000007", "07000007", "007000007"]),
        ("TIME", ["04:53", "4:53"]),
        ("TIME", ["10:04PM", "10:04pm", "10:04 PM"]),
        ("DECIMAL", ["3.170", "3.17"]),
    ]
    made = {}
    for fmt, spellings in pairs:
        for typed in spellings:
            got = c.post("/api/posts", json={"value": typed, "title": f"about {typed}"})
            assert got.status_code == 201, (typed, got.text)
            entry = got.json()
            assert entry["value"] == typed, (typed, entry["value"])
            assert entry["format"] == fmt, (typed, entry["format"])
            made[typed] = entry

    for fmt, spellings in pairs:
        # one sort key between them, which is what files them together
        keys = {made[t]["sort_key"] for t in spellings}
        assert len(keys) == 1, (spellings, keys)
        # and one page each, which is what keeps them apart
        for typed in spellings:
            here = c.get("/api/posts", params={"value": typed, "section": "number"}).json()
            assert [p["id"] for p in here] == [made[typed]["id"]], (typed, here)

    # the index bands them as separate numbers, adjacent and not merged
    rows = c.get("/api/numbers", params={"format": "TIME"}).json()
    at = [r["value"] for r in rows if r["value"] in ("10:04PM", "10:04pm", "10:04 PM")]
    assert sorted(at) == ["10:04 PM", "10:04PM", "10:04pm"], at



def test_an_entry_that_never_existed_is_a_404():
    """404 means there is nothing here and nothing was; 200 means there is
    something, or something recoverable.

    `guard_public` let *any* absent row pass, and the recovery path needs part
    of that: a snapshot outliving its entry is the only copy left of it, and
    `/revisions` is where the recovery view reads it. But "absent" also covers
    an id nobody ever used, and for those the two routes answered `200 []` --
    "this entry exists and has no history", about an entry that does not
    exist.

    So the rule asks the second question rather than dropping the first: a row
    that is hidden is a 404, a row that is absent with nothing behind it is a
    404, and a row that is absent with snapshots behind it is exactly the
    entry the recovery path is for.
    """
    c = TestClient(main.app)

    # an id nobody has ever been given
    for path in ("", "/revisions", "/comments"):
        got = c.get(f"/api/posts/999999{path}")
        assert got.status_code == 404, (path, got.status_code, got.text)
    gone = c.post("/api/posts/999999/revisions/1/restore", json={"author": "x"})
    assert gone.status_code == 404, gone.status_code

    # a hidden entry: the row is there, and it is nobody's business
    hidden = c.post("/api/posts", json={"value": "1131", "title": "taken down"}).json()
    admin.set_status(hidden["id"], "HIDDEN")
    for path in ("", "/revisions", "/comments"):
        got = c.get(f"/api/posts/{hidden['id']}{path}")
        assert got.status_code == 404, (path, got.status_code)
    admin.set_status(hidden["id"], "ACTIVE")

    # and the one the recovery path is for: the row is gone, the snapshots are
    # not. Reaching that state takes the database directly, which is the point
    # -- no route removes a row.
    orphan = c.post("/api/posts", json={"value": "1132", "title": "before"}).json()
    c.patch(f"/api/posts/{orphan['id']}", json={"title": "after", "author": "ed"})
    c.post(f"/api/posts/{orphan['id']}/comments", json={"body": "said beside it"})
    con = db.connect()
    try:
        with con:
            con.execute("DELETE FROM posts WHERE id = ?", (orphan["id"],))

        assert c.get(f"/api/posts/{orphan['id']}").status_code == 404
        revs = c.get(f"/api/posts/{orphan['id']}/revisions")
        assert revs.status_code == 200 and revs.json(), \
            "the recovery view cannot read what it is offering to restore"
        assert revs.json()[0]["title"] == "before"
        # the talk cascaded away with the row, and saying so is not the same
        # as saying the entry never existed
        talk = c.get(f"/api/posts/{orphan['id']}/comments")
        assert talk.status_code == 200 and talk.json() == [], talk.text

        back = c.post(f"/api/posts/{orphan['id']}/revisions/{revs.json()[0]['id']}/restore",
                      json={"author": "arthur"})
        assert back.status_code == 200, back.text
        assert back.json()["title"] == "before"
    finally:
        with con:
            con.execute("DELETE FROM revisions WHERE post_id = ?", (orphan["id"],))
            con.execute("DELETE FROM posts WHERE id = ?", (orphan["id"],))
        con.close()



def test_connection_crosses_threads():
    """FastAPI opens the connection on one threadpool thread and runs the
    endpoint on another. TestClient funnels everything through a single portal
    thread and so cannot reproduce that -- assert the property directly."""
    import threading

    con = db.connect()
    err = []
    t = threading.Thread(target=lambda: err.append(
        None if con.execute("SELECT 1").fetchone() else "no row"))
    t.start()
    t.join()
    assert err == [None], err
    con.close()



def test_the_share_card_is_a_real_png():
    """`Namba-frontend/public/og.png` exists and is 1200x630.

    The one asset in this repo, and the head points every page at it by name --
    so a missing or resized file is a broken card on every share, and nothing
    else would notice. The size is not decoration: Facebook, Slack and Twitter
    all crop from 1.91:1, and a card that is not that shape gets cut somewhere
    nobody chose.

    Read by hand out of the IHDR chunk rather than with Pillow, which is not a
    dependency of this app and is not worth becoming one for eight bytes.
    """
    path = os.path.join(db.DIR, os.pardir, "Namba-frontend", "public", seo.OG_CARD)
    assert os.path.isfile(path), f"{path} is gone; every share card is a 404"
    with open(path, "rb") as fh:
        head = fh.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG, and a scraper will not guess"
    width, height = struct.unpack(">II", head[16:24])
    assert (width, height) == (1200, 630), (width, height)


def test_every_entry_draws_its_own_card():
    """/og/ draws a 1200x630 sRGB PNG from the live row, the same picture
    every time for the same entry, and a new address the moment it changes.

    The determinism is the point of seeding from the value: a card that
    differed per request would be a different image in every cache that ever
    fetched it, and two scrapes of one page would disagree.
    """
    from PIL import Image
    c = TestClient(main.app)
    p = c.post("/api/posts", json={"value": "299792458", "title": "빛의 속도",
                                   "tags": ["science"]}).json()
    url = lambda: re.search(r'property="og:image" content="http://testserver(/og/[^"]+)"',
                            c.get(f"/p/{p['id']}").text).group(1).replace("&amp;", "&")
    first = url()
    r = c.get(first)
    assert drawn(r) and r.headers["content-type"] == "image/png", r.headers
    img = Image.open(io.BytesIO(r.content))
    assert img.size == (1200, 630) and img.mode == "RGB", (img.size, img.mode)
    assert img.info.get("icc_profile"), "tagged sRGB, so no viewer guesses"
    assert len(r.content) < 600 * 1024, len(r.content)
    og_image.render.cache_clear()
    assert c.get(first).content == r.content, "same entry, same picture"

    # the Host header is the client's, so it draws nothing: a forged one gets
    # the same card at the same digest, and no render the cache has not seen
    forged = c.get(f"/p/{p['id']}", headers={"host": "evil.test"}).text
    assert first.split("h=")[1] in forged, "the digest moved with the Host header"
    assert c.get(first, headers={"host": "evil.test"}).content == r.content

    # an edit is a new address, so a scraper's cached copy is not reused
    c.patch(f"/api/posts/{p['id']}", json={"title": "Speed of light"})
    assert url() != first

    # the value page draws too, and an empty one keeps the static card
    page = c.get("/n/299792458").text
    assert 'content="http://testserver/og/n.png?v=299792458&amp;' in page
    assert "/og/n.png" not in c.get("/n/31415926535").text

    # the longest a value may be still fits: wrapped, never cut
    long = c.post("/api/posts", json={"value": "1" * 32, "title": "x"}).json()
    assert drawn(c.get(f"/og/p/{long['id']}.png"))
    lines = og_image.hero("1" * 32)
    assert "".join(ch for run, _, _ in lines for _, ch, _ in run) == "1" * 32
    assert all(x + run[-1][0] < og_image.W * og_image.S for run, x, _ in lines)

    # what a stranger can put in the URL: a locale nobody offers reads as
    # English, an overlong value is refused before a query, an unknown section
    # is not a section, and markup in a value is a value nobody filed
    assert c.get(first.replace("l=en", "l=<script>")).status_code == 200
    assert c.get("/og/n.png", params={"v": "9" * 33}).status_code == 422
    assert c.get("/og/x.png", params={"v": "42"}).status_code == 404
    assert not drawn(c.get("/og/n.png", params={"v": "<img src=x>"}))
    assert not drawn(c.get("/og/p/99999999.png"))


def test_the_plugin_is_counted_and_is_never_a_write():
    """The one read in this codebase that is written down, and the four places
    it must not turn up in.

    Counting a read at all is a departure -- `guard` says reading this wiki
    costs nothing and records nothing -- so the departure is kept to requests
    that asked for it by naming themselves, and kept out of `events`. That
    second half is what this test is mostly about: an install polling politely
    every half hour is 48 calls a day, and as event rows they would land in
    the writes-per-hour figure that says whether a spam wave is on, in the
    operator's recent-changes feed, and at the top of the abuse page -- where
    the plugin's own users would look exactly like somebody hammering the
    wiki. The abuse page reads `events` and nothing else, so "no event row"
    is what clears all of them at once.
    """
    c = TestClient(main.app)
    ops = _operator(TestClient(main.app))

    assert TestClient(main.app).get("/api/admin/plugin").status_code == 401
    # the window is a day count and not a free number: a "year" is the ceiling
    for bad in (0, 367):
        assert ops.get("/api/admin/plugin", params={"days": bad}).status_code == 422

    today = datetime.now(timezone.utc).date().isoformat()

    def day_row(answer, day=today):
        return next((r for r in answer["rows"] if r["day"] == day), None)

    before = ops.get("/api/admin/plugin").json()
    was = day_row(before)
    writes = ops.get("/api/admin/stats").json()["writes_1h"]

    # a browser reading the wiki is not counted, which is every other read
    assert c.get("/api/posts", params={"limit": 1}).status_code == 200
    assert ops.get("/api/admin/plugin").json() == before, \
        "an ordinary read was counted; only a caller that names itself is"

    con = db.connect()
    try:
        logged = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        con.close()

    # The third signs itself with a version, because `is_plugin` matches on a
    # prefix so that a later release still counts -- a rule an exact-match
    # rewrite would pass every other assertion here.
    for ua in ("namba-plugin", "namba-plugin", "namba-plugin/9.9 (curl)"):
        r = c.get("/api/posts", params={"sort": "random", "limit": 5},
                  headers={"user-agent": ua})
        assert r.status_code == 200, r.text
        assert len(r.json()) <= 5, "the counter changed what the route answers"

    got = ops.get("/api/admin/plugin").json()
    mine = day_row(got)
    assert mine is not None, "the plugin asked three times and the day is missing"
    # Three calls, one write. The first lands at once, so a client that runs
    # the plugin once is a client the panel knows about; the two inside the
    # minute after it are carried in memory. What is counted is every call --
    # what is bounded is how often the write lock is taken for them.
    base = was["calls"] if was else 0
    assert mine["calls"] == base + 1, \
        "the first call of a window was not written straight away"
    assert mine["clients"] == 1, "one address is one client, however often it asks"
    assert mine["new"] == 1, "its first call ever was not counted as a first"

    # Close the window and ask once more: the two carried calls arrive with it,
    # so the four calls are four and only two of them took the lock.
    flush = events.PLUGIN_FLUSH
    events.PLUGIN_FLUSH = 0
    try:
        assert c.get("/api/posts", params={"limit": 1},
                     headers={"user-agent": "namba-plugin"}).status_code == 200
    finally:
        events.PLUGIN_FLUSH = flush
    mine = day_row(ops.get("/api/admin/plugin").json())
    assert mine["calls"] == base + 4, \
        "the calls carried inside the window were lost rather than flushed"

    # The promise the `try` in `list_posts` makes: a counter that cannot write
    # must not become a 500 on the route every page of the wiki reads from.
    # Without this the guard can be lifted out and nothing goes red.
    counter = events.count_plugin
    events.count_plugin = lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("the disk is full"))
    try:
        r = c.get("/api/posts", params={"limit": 1},
                  headers={"user-agent": "namba-plugin"})
        assert r.status_code == 200, r.text
    finally:
        events.count_plugin = counter
    assert day_row(ops.get("/api/admin/plugin").json())["calls"] == mine["calls"], \
        "a counter that raised still moved the count"

    con = db.connect()
    try:
        assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == logged, \
            "a plugin read left a row in the audit log"
    finally:
        con.close()
    assert ops.get("/api/admin/stats").json()["writes_1h"] == writes, \
        "a plugin read counted as a write on the dashboard"
    feed = ops.get("/api/admin/activity", params={"kind": "all", "limit": 100}).json()
    assert not [e for e in feed["rows"] if "PLUGIN" in (e["action"] or "")], \
        "the recent-changes feed is showing polling"

    # An install from before the window: still counted in `ever`, because that
    # is the question `ever` answers, and out of every row and every
    # window-scoped figure, because that is the question those answer.
    old_day = (datetime.now(timezone.utc).date() - timedelta(days=40)).isoformat()
    con = db.connect()
    try:
        with con:
            con.execute(
                """INSERT INTO plugin_days (day, ip_hash, calls, first_at, last_at)
                   VALUES (?,?,?,?,?)""",
                (old_day, "an-install-from-before", 5,
                 old_day + "T00:00:00+00:00", old_day + "T00:00:00+00:00"))
            # and asking again today, so that today holds two clients and
            # one first-timer: with one client a day, `new` and `clients`
            # are the same column twice and neither is really being read.
            con.execute(
                """INSERT INTO plugin_days (day, ip_hash, calls, first_at, last_at)
                   VALUES (?,?,?,?,?)""",
                (today, "an-install-from-before", 2,
                 today + "T00:00:00+00:00", today + "T00:00:00+00:00"))
    finally:
        con.close()

    month = ops.get("/api/admin/plugin", params={"days": 30}).json()
    year = ops.get("/api/admin/plugin", params={"days": 365}).json()
    assert month["ever"] == year["ever"] == got["ever"] + 1, \
        "`ever` is every client there has ever been, whatever the window is set to"
    assert day_row(month, old_day) is None, "a 40-day-old day inside a 30-day window"
    assert day_row(year, old_day)["new"] == 1, "first seen is first seen"
    assert day_row(year)["new"] == 1, "the old install made today's client stale"
    # `born` is over the whole table: inside a 30-day window the client first
    # seen 40 days ago is not a first-timer, so today reads two clients and one
    # `new`. A window-scoped `born` answers 2 here and passes everything else.
    assert (day_row(month)["clients"], day_row(month)["new"]) == (2, 1), \
        "`new` is first-seen-ever, not first-seen-inside-the-window"
    assert (month["clients"], year["clients"]) == (2, 2), \
        "clients is DISTINCT over the window, not a sum of the days"
    assert [r["day"] for r in year["rows"]] == \
        sorted([r["day"] for r in year["rows"]], reverse=True), \
        "the table reads newest first, like every other one in the panel"

    # Every figure this endpoint returns is cumulative over the whole table, so
    # the fabricated client does not get to be somebody else's baseline.
    con = db.connect()
    try:
        with con:
            con.execute("DELETE FROM plugin_days WHERE ip_hash = ?",
                        ("an-install-from-before",))
    finally:
        con.close()


def test_the_plugin_still_names_itself():
    """Every `curl` in the plugin's SKILL.md sends a User-Agent `is_plugin` counts.

    Change one side alone and `plugin_days` goes quietly to zero -- no error,
    just a page that looks like nobody using the plugin (ADR-0028). Missing
    file is a failure for the same reason as in the test above.
    """
    path = os.path.join(db.DIR, os.pardir, "Namba-plugin", "plugins", "namba",
                        "skills", "random-entry", "SKILL.md")
    assert os.path.isfile(path), f"the plugin is not at {path}"
    src = open(path, encoding="utf-8").read()
    agents = re.findall(r"-A '([^']*)'", src)
    assert agents and src.count("curl -") == len(agents), \
        "a curl in SKILL.md sends no -A, and curl's default is not counted"
    for ua in agents:
        assert ua.startswith(events.PLUGIN_UA), (ua, events.PLUGIN_UA)



def test_the_api_reference_draws_under_the_sites_policy():
    """/docs is the only list of endpoints the README points at, and the
    site's CSP is script-src 'self': every script it loads is this origin's
    and none is inline, or the footer's API link is a blank page again."""
    import re
    c = TestClient(main.app)
    page = c.get("/docs")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    srcs = re.findall(r'<script src="([^"]+)"', page.text)
    assert srcs and all(s.startswith("/docs/") for s in srcs), srcs
    assert "<script>" not in page.text and "https://" not in page.text
    for s in srcs + re.findall(r'<link rel="stylesheet" href="([^"]+)"', page.text):
        assert c.get(s).status_code == 200, s
    assert "/docs" not in c.get("/openapi.json").json()["paths"]


def test_an_unknown_format_is_refused_not_empty():
    """A typo'd ?format= used to answer 200 with nothing, which reads as
    "no entries"; the three reads that filter on it now name the six."""
    c = TestClient(main.app)
    for path in ("/api/numbers", "/api/posts", "/api/tags"):
        bad = c.get(path, params={"format": "BOGUS"})
        assert bad.status_code == 422, (path, bad.status_code)
        assert "INTEGER" in bad.text, path
        assert c.get(path, params={"format": "ABBR"}).status_code == 200, path
        assert c.get(path, params={"format": "abbr"}).status_code == 200, path


def test_deployment_identity():
    from unittest.mock import patch
    import httpx
    import operations

    c = TestClient(main.app)
    url = "/api/admin/deployments/123/status"
    assert c.get(url).status_code == 401
    ops = _operator(TestClient(main.app))
    result = httpx.Response(200, request=httpx.Request("GET", "https://api.github.com/"), json=[
        {"state": "success", "log_url": "https://github.com/Dodant/Namba/actions/runs/42/job/5"}])
    with patch.dict(os.environ, NAMBA_REVISION="a"*40, NAMBA_RUN_ID="42"), \
         patch.object(operations, "_cache", {}), \
         patch.object(operations, "deployments", return_value=[{"id": 123, "sha": "a"*40}]), \
         patch.object(httpx, "get", return_value=result) as get:
        assert ops.get(url).json() == {"state": "success", "serving": True, "run": "42"}
        os.environ["NAMBA_RUN_ID"] = "43"
        assert not ops.get(url).json()["serving"]
        os.environ["NAMBA_RUN_ID"] = "42"
        os.environ["NAMBA_REVISION"] = "b"*40
        assert not ops.get(url).json()["serving"]
        assert get.call_count == 1


def test_operations_history():
    import operations as history
    from unittest.mock import patch

    ops = _operator(TestClient(main.app))
    assert TestClient(main.app).get("/api/admin/runtime").status_code == 401
    with patch.dict(os.environ, NAMBA_REVISION="a" * 40, NAMBA_RUN_ID="42"):
        live = ops.get("/api/release")
        assert live.headers["cache-control"] == "no-store"
        assert live.json() == {"run": "42", "revision": "a" * 40}
        assert ops.get("/api/admin/runtime").json()["revision"] == live.json()["revision"]

    with patch.object(history, "_HISTORY", os.path.join(_tmp, "sample.sqlite")), \
         patch.object(history, "_writer", None):
        def add(status, cache="", route="/sample", age=0):
            history._save(dict(method="GET", route=route, at=int(time.time()*1000)-age,
                               status=status, headers_ms=1, ms=status, size=1, cache=cache))

        add(500, age=8*86400000)
        add(500)
        add(403)
        add(429)
        add(200, "immutable")
        add(500, route="/other")
        history._writer.close()
        history._writer = None
        assert history.snapshot()["total"]["count"] == 5
        assert history.snapshot(status="429")["total"]["count"] == 1
        assert history.snapshot("errors")["total"]["count"] == 4
        assert history.snapshot("slow")["rows"][0]["ms"] == 500
        assert [(g["label"], g["count"]) for g in history.snapshot("overview")["groups"]] == [
            ("GET /sample", 4), ("GET /other", 1)]
        api = "/api/admin/operations"
        summary = ops.get(api, params={"view": "overview", "q": "sample", "status": 500}).json()
        assert len(summary["groups"]) == 1 and summary["groups"][0]["count"] == 1
        add(500)
        args = {"until": summary["until"], "q": "GET /sample", "exact": 1}
        assert ops.get(api, params={**args, "status": 500}).json()["total"]["count"] == 1
        with patch.object(history, "_LIMIT", 3):
            add(200)
            assert history.snapshot()["total"]["count"] == 3
        history._writer.close()
    stats = history._summary([{"ms": n, "status": 500 if n == 1 else 404, "size": 10}
                              for n in range(1, 21)])
    assert stats == {"count": 20, "errors": 1, "bytes": 200, "median": 10, "p95": 19}


def test_entry_views():
    was = db.DB_PATH
    db.DB_PATH = os.path.join(_tmp, "entry-views.db")
    try:
        db.init()
        con = db.connect()
        def ago(minutes):
            return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat(timespec="seconds")

        with con:
            con.execute("ALTER TABLE posts DROP COLUMN views")
            con.execute(f"PRAGMA user_version = {db.MIGRATIONS.index(db._entry_views)}")
            con.executemany("""INSERT INTO posts(id,value,format,title,created_at,updated_at)
                               VALUES (?, '1', 'INTEGER', 'Example', ?, ?)""",
                            [(i, ago(160), ago(160)) for i in (1, 2)])
            con.executemany("""INSERT INTO web_views(at,visitor,page,source,country,device,browser,os)
                               VALUES (?,?,'/p/1','Direct','KR','Mobile','Safari','iOS')""",
                            [(ago(n), 'a') for n in (200, 120, 105, 90, 60)] + [(ago(60), 'b')])
        db.init()
        c = TestClient(main.app)
        def read():
            return c.get("/api/posts/1").json()["views"]

        def view(path="/p/1", **headers):
            return c.post("/api/page-view", json={"path": path},
                          headers=headers).headers.get("X-Entry-Views")

        assert read() == 3
        assert view(DNT="1") is None and view(**{"user-agent": "Googlebot"}) is None
        assert view("/p/1/edit") is None and view("/p/999") is None
        assert read() == 3
        c.cookies.set(events.COOKIE, "reader")
        assert view() == view() == "4"
        assert view("/p/2") == "1"
        with con:
            con.execute("UPDATE web_views SET at=?", (ago(31),))
        assert view() == "5"
        c.cookies.set(events.COOKIE, "another")
        assert view() == "6"
        assert c.get("/api/posts?sort=views").json()[0]["id"] == 1
        with con:
            con.execute("DELETE FROM web_views")
            con.execute("UPDATE posts SET status='HIDDEN' WHERE id=1")
        db.init()
        assert view() is None
        assert [p["id"] for p in c.get("/api/posts?sort=views").json()] == [2]
        ops = _operator(TestClient(main.app))
        rows = ops.get("/api/admin/posts?sort=views").json()["rows"]
        assert [(r["id"], r["views"]) for r in rows] == [(1, 6), (2, 1)]
        con.close()
    finally:
        db.DB_PATH = was


def test_web_analytics():
    import web_analytics as analytics
    assert analytics.country("168.126.63.1") == "KR"
    assert analytics.country("127.0.0.1") == "Unknown"
    assert analytics.environment("Macintosh Safari/604", True) == ("Tablet", "Safari", "iPadOS")
    assert analytics.environment("Windows Chrome/120 Edg/120", False) == ("Desktop", "Edge", "Windows")
    assert analytics.environment("Android Mobile SamsungBrowser/16 Chrome/90", False) == (
        "Mobile", "Samsung Internet", "Android")
    c = TestClient(main.app)
    assert c.get("/api/admin/analytics").status_code == 401
    ops = _operator(TestClient(main.app))
    assert ops.get("/api/admin/analytics?days=61").status_code == 422
    body = {"path": "/p/42", "source": "google.com"}
    url = "/api/page-view"
    assert c.post(url, json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    for headers in ({"DNT": "1"}, {"user-agent": "Googlebot"}, {"Sec-GPC": "1"}):
        assert c.post(url, json=body, headers=headers).status_code == 204
    c.post(url, json={"path": "/admin"})
    c.post(url, json={"path": "/search?q=private"})
    c.cookies.set(events.COOKIE, "first")
    for path in ("/p/42", "/t/personal"):
        assert c.post(url, json={**body, "path": path},
                      headers={"user-agent": "iPhone Mobile Safari/605"}).status_code == 204
    c.cookies.set(events.COOKIE, "second")
    c.post(url, json={"path": "/", "source": "https://private.example/path"})
    r = ops.get("/api/admin/analytics")
    data = r.json()
    assert data["current"]["views"] == 3 and data["current"]["visitors"] == 2, data
    assert data["active"] == 2 and data["current"]["bounce"] == 50
    assert len(data["trend"]) == 7 and data["trend"][-1]["views"] == 3
    assert "private" not in r.text and "personal" not in r.text and "Safari/" not in r.text
    assert {"label": "iOS", "visitors": 1, "views": 2} in data["groups"]["os"]
    assert len(data["groups"]["source"]) == 2
    con = db.connect()
    with con:
        con.execute("UPDATE web_views SET at=? WHERE page='/'",
                    ((datetime.now(timezone.utc)-timedelta(days=8)).isoformat(timespec="seconds"),))
    assert analytics.report(con, 7)["previous"]["visitors"] == 1
    # Top 100 by visitors must not narrow the candidates for top 100 by views.
    with con:
        con.executemany("""INSERT INTO web_views(at,visitor,page,source,country,device,browser,os)
                         VALUES (?,?,?,'Direct','KR','Mobile','Safari','iOS')""",
                        [(db.now(), str(j), f"/p/{i}") for i in range(1000,1100) for j in range(2)]
                        + [(db.now(), "single", "/p/999")]*30)
    assert "/p/999" not in {r["label"] for r in analytics.report(con, 7)["groups"]["page"]}
    top = ops.get("/api/admin/analytics?by=views").json()["groups"]["page"][0]
    assert top == {"label": "/p/999", "visitors": 1, "views": 30}
    con.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all good")
