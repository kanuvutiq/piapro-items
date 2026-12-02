#!/usr/bin/env python3
"""Unit tests for piapro_items.py (no network needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import piapro_items as PI


def _fake_page(ids, last_page=11):
    rows = "".join('<a href="/t/%s">x</a>' % i for i in ids)
    pager = ('<div class="pager_list"><li class="now"><p>1</p></li>'
            + "".join("<li><a href='?page=%d'>%d</a></li>" % (n, n)
                     for n in range(2, last_page + 1))
            + "</div>")
    return rows + pager


def test_parse_page():
    html = _fake_page(["aaaa", "bbbb"], last_page=11)
    ids, last_page = PI.parse_page(html)
    assert ids == ["aaaa", "bbbb"]
    assert last_page == 11
    print("test_items: parse_page reads content ids and the real last "
          "page number off the real section-listing markup shape")


def test_walk_kind_full_mode_stops_at_404():
    pages = {
        1: (200, _fake_page(["m01", "m02"])),
        2: (200, _fake_page(["m03", "m04"])),
        3: (404, ""),
    }
    real = PI.fetch_page
    PI.fetch_page = lambda kind, page, **kw: pages.get(page, (404, ""))
    try:
        state = {}
        ids = list(PI.walk_kind("music", "full", state, limit=0, delay=0,
                                log=lambda *_: None))
        assert ids == ["m01", "m02", "m03", "m04"]
        assert state["music"]["newest_seen_id"] == "m01"
    finally:
        PI.fetch_page = real
    print("test_items: walk_kind (full mode) walks every page and stops "
          "cleanly on a real HTTP 404 past the end")


def test_walk_kind_incremental_mode_stops_at_known_id():
    pages = {
        1: (200, _fake_page(["new1", "new2"])),
        2: (200, _fake_page(["old1", "old2"])),   # old1 already seeded
    }
    real = PI.fetch_page
    PI.fetch_page = lambda kind, page, **kw: pages.get(page, (404, ""))
    try:
        state = {"music": {"newest_seen_id": "old1"}}
        ids = list(PI.walk_kind("music", "incremental", state, limit=0,
                                delay=0, log=lambda *_: None))
        assert ids == ["new1", "new2"]
        assert state["music"]["newest_seen_id"] == "new1"
    finally:
        PI.fetch_page = real
    print("test_items: walk_kind (incremental mode) stops at the first "
          "previously-seeded id, emitting only what's genuinely new")


def test_walk_kind_limit_does_not_advance_resume_point():
    pages = {1: (200, _fake_page(["x1", "x2", "x3"]))}
    real = PI.fetch_page
    PI.fetch_page = lambda kind, page, **kw: pages.get(page, (404, ""))
    try:
        state = {}
        ids = list(PI.walk_kind("illust", "full", state, limit=2, delay=0,
                                log=lambda *_: None))
        assert ids == ["x1", "x2"]
        # Stopping mid-page via --limit must NOT advance newest_seen_id --
        # the next run has to re-walk from the top, or it would silently
        # skip x3 and anything after it forever.
        assert "illust" not in state or state["illust"].get("newest_seen_id") is None
    finally:
        PI.fetch_page = real
    print("test_items: hitting --limit mid-walk does not advance the "
          "resume point, so a later run can't silently skip anything")


def test_main_seeds_across_multiple_kinds():
    real = PI.fetch_page

    def fake_fetch_page(kind, page, **kw):
        if page > 1:
            return 404, ""
        if kind == "music":
            return 200, _fake_page(["mus1"])
        if kind == "3dm":
            return 200, _fake_page(["3dm1"])
        return 404, ""

    PI.fetch_page = fake_fetch_page
    tmp = tempfile.mkdtemp()
    out_path = os.path.join(tmp, "items.txt")
    state_path = os.path.join(tmp, "state.json")
    try:
        rc = PI.main(["--kind", "music", "--out", out_path,
                     "--state", state_path, "--delay", "0", "--quiet"])
        assert rc == 0
        rc = PI.main(["--kind", "3dm", "--out", out_path,
                     "--state", state_path, "--delay", "0", "--quiet"])
        assert rc == 0
        with open(out_path) as fh:
            lines = fh.read().splitlines()
        assert lines == ["content:mus1", "content:3dm1"]
    finally:
        PI.fetch_page = real
    print("test_items: main() seeds content:<id> items correctly across "
          "more than one content-type section, appending to the same "
          "output file")


def main():
    test_parse_page()
    test_walk_kind_full_mode_stops_at_404()
    test_walk_kind_incremental_mode_stops_at_known_id()
    test_walk_kind_limit_does_not_advance_resume_point()
    test_main_seeds_across_multiple_kinds()
    print("test_items: all passed")


if __name__ == "__main__":
    main()
