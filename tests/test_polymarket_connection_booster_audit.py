from __future__ import annotations

from scripts.polymarket_connection_booster_audit import parse_book, verdict


def test_parse_book_reads_best_ask_and_depth() -> None:
    ok, best_ask, depth = parse_book('{"asks":[{"price":"0.12","size":"100"},{"price":"0.15","size":"50"}]}')

    assert ok is True
    assert best_ask == 0.12
    assert depth == 19.5


def test_fallback_visible_allows_paper_but_blocks_live_when_not_fresh_direct() -> None:
    result = verdict(
        channel_rows=[{"ok": False}],
        clob_rows=[{"ok": False}],
        cache={
            "quote_rows": 1342,
            "open_child_markets": 876,
            "topology_last_good_used": True,
            "fallback_age_sec": 240,
        },
    )

    assert result["trust_level"] == "fallback_visible"
    assert result["paper_permission"] == "ok"
    assert result["live_permission"] == "blocked_until_direct_fresh"


def test_direct_fresh_with_clob_allows_review() -> None:
    result = verdict(
        channel_rows=[{"ok": True}],
        clob_rows=[{"ok": True}],
        cache={
            "quote_rows": 1342,
            "open_child_markets": 876,
            "topology_last_good_used": False,
            "fallback_age_sec": None,
        },
    )

    assert result["trust_level"] == "direct_fresh"
    assert result["live_permission"] == "review_allowed"
