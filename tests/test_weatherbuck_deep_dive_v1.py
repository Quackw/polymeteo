from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "work" / "audit_weatherbuck_deep_dive_v1.py"
SPEC = importlib.util.spec_from_file_location("weatherbuck_deep_dive_v1", MODULE_PATH)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def position(position_id: str, *, hit: bool = False, token: str | None = None) -> dict:
    lane = {"status": "open", "target_return": 0.25}
    if hit:
        lane = {
            "status": "closed_simulated",
            "target_return": 0.25,
            "closed_at_utc": "2026-08-01T10:05:00Z",
            "exit": {
                "average_exit_price": 0.17,
                "depth_shares": 100,
                "executable": True,
                "exit_fee_usd": 0.085,
                "pnl_usd": 0.565,
                "return": 0.53809524,
            },
        }
    return {
        "position_id": position_id,
        "source_opportunity_id": f"opp-{position_id}",
        "settlement_station": "KAAA",
        "city": "Audit City",
        "market_date": "2026-08-01",
        "bucket": 30,
        "direction": "early_model_value",
        "token_id": token or f"token-{position_id}",
        "status": "open",
        "entry": {
            "entry_price": 0.10,
            "shares": 10,
            "entry_cash_usd": 1.0,
            "entry_fee_usd": 0.05,
            "total_cost_usd": 1.05,
            "executable": True,
            "book_evidence": {
                "token_id": token or f"token-{position_id}",
                "ask_depth": 100,
                "asks": [{"price": 0.10, "size": 100}],
            },
        },
        "hold": {"status": "official_pending"},
        "execution_timeline": [
            {
                "captured_at_utc": "2026-08-01T10:05:00Z",
                "best_bid": 0.17 if hit else 0.09,
                "best_ask": 0.18 if hit else 0.10,
            }
        ],
        "exit_lanes": {
            "quick": {"status": "open", "target_return": 0.0},
            "profit_25": lane,
            "profit_75": {"status": "open", "target_return": 0.75},
        },
    }


def journal(tmp_path: Path, *, stale: bool = False) -> dict:
    path = tmp_path / "journal.jsonl"
    quote_time = "2026-08-01T09:00:00Z" if stale else "2026-08-01T09:58:00Z"
    rows = []
    for pid in ("hit", "hold", "duplicate"):
        rows.append(
            {
                "event": "early_value_observed",
                "at_utc": "2026-08-01T09:59:00Z",
                "opportunity_id": f"opp-{pid}",
                "model_probability": 0.3,
                "model_edge": 0.2,
            }
        )
        rows.append(
            {
                "event": "paper_entry_result",
                "at_utc": "2026-08-01T10:00:00Z",
                "position_id": pid,
                "opportunity_id": f"opp-{pid}",
                "decision_trace": {
                    "stages": {"book_captured_at_utc": quote_time}
                },
                "entry": {"book_evidence": {"quote_captured_at_utc": quote_time}},
            }
        )
    rows.append(
        {
            "event": "paper_exit_lane_closed",
            "at_utc": "2026-08-01T10:06:00Z",
            "position_id": "hit",
            "lane": "profit_25",
            "exit": {"pnl_usd": 0.565},
        }
    )
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return audit.journal_index(path)


def settlement_cache() -> dict:
    return {
        "market": {
            "resolution_status": "resolved",
            "closed_time": "2026-08-01T20:00:00Z",
            "checked_at_utc": "2026-08-01T20:05:00Z",
            "token_settlements": {"token-hit": 0.0, "token-hold": 1.0},
        }
    }


def build(tmp_path: Path, *, stale: bool = False) -> dict:
    state = {
        "entry_mode": "CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN",
        "positions": [
            position("hit", hit=True),
            position("hold"),
            position("duplicate"),
            position("duplicate"),
        ],
    }
    return audit.build_deep_dive(
        state,
        journal(tmp_path, stale=stale),
        settlement_cache(),
        as_of=datetime(2026, 8, 2, tzinfo=timezone.utc),
    )


def test_portfolio_includes_non_hit_settlement_and_excludes_duplicate(tmp_path: Path) -> None:
    result = build(tmp_path)
    assert result["summary"]["identity_safe_positions"] == 2
    assert result["summary"]["duplicate_id_groups"] == 1
    lane = result["lanes"]["profit_25"]
    assert lane["portfolio_eligible_positions"] == 2
    assert lane["portfolio_recorded_hits"] == 1
    # Hit exits at +0.565; non-hit settles at +8.45 under the fixed 5% paper fee.
    assert lane["same_official_cohort_portfolio"]["pnl_usd"] == 9.015
    assert result["summary"]["hold"]["pnl_usd"] == 7.4
    assert lane["opportunity_cost_vs_hold_usd"] == 1.615


def test_stale_entry_keeps_recorded_economics_but_fails_causal_grade(tmp_path: Path) -> None:
    result = build(tmp_path, stale=True)
    lane = result["lanes"]["profit_25"]
    assert lane["recorded_hits"] == 1
    assert lane["causal_300s_hits"] == 0
    hit = next(row for row in result["positions"] if row["position_id"] == "hit")
    assert hit["entry_quote_stale_300s"] is True


def test_post_settlement_entry_is_excluded_from_portfolio(tmp_path: Path) -> None:
    state = {
        "positions": [position("hit", hit=True)],
    }
    indexed = journal(tmp_path)
    cache = settlement_cache()
    cache["market"]["closed_time"] = "2026-08-01T09:59:00Z"
    result = audit.build_deep_dive(state, indexed, cache)
    assert result["summary"]["official_exact_token_coverage"] == 1
    assert result["summary"]["post_settlement_entries_excluded"] == 1
    assert result["summary"]["portfolio_eligible_positions"] == 0


def test_conflicting_token_settlements_are_no_evidence(tmp_path: Path) -> None:
    cache = settlement_cache()
    cache["market-two"] = {
        "resolution_status": "resolved",
        "closed_time": "2026-08-01T20:00:00Z",
        "token_settlements": {"token-hit": 1.0},
    }
    result = audit.build_deep_dive(
        {"positions": [position("hit", hit=True)]},
        journal(tmp_path),
        cache,
    )
    assert result["summary"]["settlement_token_conflicts"] == 1
    assert result["summary"]["official_exact_token_coverage"] == 0
