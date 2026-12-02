#!/usr/bin/env python3
"""piapro_items.py - the seeder half of a two-stage ArchiveTeam project.

`piapro-grab`'s `pipeline.py` is stage two: it consumes `content:<id>`
items a tracker hands it. This is stage one.

Discovery vector: piapro.jp exposes each of its four content types (music,
illustrations, text, 3D models) as its own section with simple,
page-numbered browsing -- confirmed live:

    GET /music/?page=N      GET /illust/?page=N
    GET /text/?page=N       GET /3dm/?page=N

Each section's own pager states a real last-page number, confirmed live:
music 8,545 pages, illust 15,362 pages, text 8,511 pages, 3dm 11 pages
(all at 30 items/page as observed) -- the 3D model section is a real,
small, nearly-complete-to-walk corpus; the other three are considerably
larger. A page past the real last one returns a clean HTTP 404 (confirmed
live), not an empty-but-200 page -- a reliable, simple stop condition with
no self-referential-link risk, since this is a plain numbered page
parameter, not a content-comparison heuristic.

One real quirk, confirmed live and worth recording so it isn't
rediscovered the hard way: `/illust/`'s own pager links carry a
`?follow=0&ai=1&page=N` query string that silently DROPS any other filter
query param that might have been present (e.g. a mistaken `?3dm=1`, which
is not actually a real content-type filter at all despite looking like
one from a 3D model page's own "category" link -- that parameter means
something else entirely, a character-category filter, not a type filter).
This seeder never relies on following a pager's own href -- it always
constructs `?page=N` directly against the real section path, which is
unaffected by this quirk (confirmed live: `/3dm/?page=2` and
`/3dm/?follow=0&ai=1&page=2` return byte-identical listings).

Because each section's listing is presumably live and newest-first (not
independently reconfirmed per section the way tstorage.info's catalogue
was, since piapro.jp's own listings carry no explicit "newest first"
heading to check against -- treated as an assumption, not a confirmed
fact), two walk modes exist, mirroring this warrior family's other
catalogue-walking seeders:

    --mode full          walk every page from 1 to the current last page --
                          the one-time (or occasional) complete backfill.
    --mode incremental    (default once --state exists) walk forward from
                          page 1 only until the first ALREADY-SEEDED id is
                          seen, then stop.

Item names are emitted in the format `grab/pipeline.py`'s `ResolveItem`
accepts:

    content:<id>

Examples:
  python3 piapro_items.py --survey
  python3 piapro_items.py --kind 3dm --mode full --out items.txt --state state.json
  python3 piapro_items.py --kind music --out items.txt --state state.json --limit 5000
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
     "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
BASE = "https://piapro.jp"
KINDS = {"music": "/music/", "illust": "/illust/", "text": "/text/",
        "3dm": "/3dm/"}
ID_RE = re.compile(r'href="/t/([A-Za-z0-9_\-]+)"')
LAST_PAGE_RE = re.compile(r"page=(\d+)[^>]*>\d+</a>")


def fetch_page(kind, page, retries=4, timeout=30, backoff=3.0, log=print):
    """Returns (status, html_text). A real HTTP 404 past the last page is
    a normal, expected outcome, not retried as an error."""
    url = "%s%s?page=%d" % (BASE, KINDS[kind], page)
    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.code, resp.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return 404, ""
                raise
        except Exception as exc:                            # noqa: BLE001
            last_exc = exc
            log("retrying %s page %d after %s" % (kind, page, exc))
            if attempt + 1 < retries:
                time.sleep(backoff * (attempt + 1))
    raise RuntimeError("fetch failed for %s page %d: %s" % (kind, page, last_exc))


def parse_page(html_text):
    """(content_ids_in_display_order, last_page_number_or_None)."""
    ids = ID_RE.findall(html_text)
    pages = [int(p) for p in LAST_PAGE_RE.findall(html_text)]
    last_page = max(pages) if pages else None
    return ids, last_page


def load_state(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_state(path, state):
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def walk_kind(kind, mode, state, limit, delay, log=print):
    """Yields content ids in display order for one content-type section.
    `mode` "full" walks every page through the detected last page;
    "incremental" stops at the first id already recorded in
    `state[kind]["newest_seen_id"]`."""
    kind_state = state.setdefault(kind, {"newest_seen_id": None})
    target = kind_state.get("newest_seen_id") if mode == "incremental" else None

    page = 1
    last_page = None
    newest_this_run = None
    emitted = 0

    while True:
        status, html_text = fetch_page(kind, page, log=log)
        if status == 404:
            log("%s: page %d is past the end (HTTP 404); stopping" % (kind, page))
            break
        ids, lp = parse_page(html_text)
        if last_page is None:
            last_page = lp
        if not ids:
            log("%s: page %d had no content ids; stopping" % (kind, page))
            break
        if newest_this_run is None:
            newest_this_run = ids[0]
        for cid in ids:
            if target and cid == target:
                log("%s: reached previously-seeded id %r on page %d; "
                    "incremental walk complete" % (kind, target, page))
                kind_state["newest_seen_id"] = newest_this_run
                return
            yield cid
            emitted += 1
            if limit and emitted >= limit:
                log("%s: hit --limit %d mid-walk; resume point not "
                    "advanced past what was actually emitted" % (kind, limit))
                return
        if mode == "full" and last_page and page >= last_page:
            log("%s: reached last page (%d of %d)" % (kind, page, last_page))
            break
        page += 1
        if delay:
            time.sleep(delay)

    if newest_this_run:
        kind_state["newest_seen_id"] = newest_this_run


def item_name(content_id):
    return "content:%s" % content_id


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=list(KINDS) + ["all"], default="all",
                    help="which content-type section(s) to walk "
                    "(default: all four)")
    ap.add_argument("--mode", choices=["full", "incremental"], default=None,
                    help="default: incremental if --state already has a "
                    "resume point for a kind, else full")
    ap.add_argument("--out", help="append content:<id> lines here")
    ap.add_argument("--state", help="JSON file tracking the newest id "
                    "seen per kind, so a re-run only emits what's new")
    ap.add_argument("--limit", type=int, default=0,
                    help="stop after this many ids PER KIND (0 = no limit)")
    ap.add_argument("--delay", type=float, default=1.0,
                    help="seconds between section page fetches")
    ap.add_argument("--survey", action="store_true",
                    help="report each section's current size, write nothing")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    log = (lambda *a: None) if args.quiet else (lambda m: print(m, file=sys.stderr))
    kinds = list(KINDS) if args.kind == "all" else [args.kind]
    state = load_state(args.state)

    if args.survey:
        total_est = 0
        for kind in kinds:
            status, html_text = fetch_page(kind, 1, log=log)
            ids, last_page = parse_page(html_text)
            per_page = len(ids) or 1
            est = (last_page or 0) * per_page
            total_est += est
            print("%s: %s page(s), ~%d item(s)/page, ~%d item(s) total"
                  % (kind, last_page, per_page, est))
        print("piapro: ~%d item(s) total across %d section(s) -- an "
              "order-of-magnitude estimate from page counts, not an exact "
              "figure" % (total_est, len(kinds)))
        return 0

    all_ids = []
    for kind in kinds:
        mode = args.mode or (
            "incremental" if state.get(kind, {}).get("newest_seen_id")
            else "full")
        for cid in walk_kind(kind, mode, state, args.limit, args.delay, log=log):
            all_ids.append(cid)

    if not all_ids:
        log("nothing new to seed")
        save_state(args.state, state)
        return 0

    if args.out:
        with open(args.out, "a", encoding="utf-8") as fh:
            for cid in all_ids:
                fh.write(item_name(cid) + "\n")
    else:
        for cid in all_ids:
            print(item_name(cid))

    save_state(args.state, state)
    log("seeded %d content id(s) across %d kind(s)" % (len(all_ids), len(kinds)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
