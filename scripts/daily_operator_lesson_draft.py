#!/usr/bin/env python3
from __future__ import annotations

import argparse
import datetime as dt
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


def _read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


def _safe_float(x: Any) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None


def _format_num(x: float | None, *, ndigits: int = 1) -> str:
    if x is None:
        return "None"
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.{ndigits}f}"


def _prob_to_pct(p: Any) -> float | None:
    v = _safe_float(p)
    if v is None:
        return None
    return v * 100.0 if v <= 1.0 else v


def _top_odds(odds: dict[str, Any] | None, *, n: int = 3) -> list[tuple[str, float]]:
    if not isinstance(odds, dict):
        return []
    items: list[tuple[str, float]] = []
    for k, v in odds.items():
        pv = _safe_float(v)
        if pv is None:
            continue
        items.append((str(k), pv))
    items.sort(key=lambda kv: kv[1], reverse=True)
    return items[:n]


def _format_top3(items: list[tuple[str, float]]) -> str:
    if not items:
        return "(none)"
    return ", ".join([f"`{k}` {(_prob_to_pct(v) or 0.0):.1f}%" for k, v in items])


def _ensure_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _label_to_num(label: Any) -> float | None:
    if label is None:
        return None
    s = str(label).strip()
    if not s:
        return None
    if s.startswith(("≤", "≥", ">=", "<=")):
        return None
    return _safe_float(s)


def _infer_winner_label_from_day_max(*, day_max: float | None, odds: dict[str, Any] | None) -> str | None:
    if day_max is None or not isinstance(odds, dict) or not odds:
        return None
    exact = str(int(round(day_max)))
    if exact in odds:
        return exact

    numeric: list[int] = []
    for k in odds.keys():
        v = _label_to_num(k)
        if v is None:
            continue
        iv = int(round(v))
        if abs(v - iv) < 1e-9:
            numeric.append(iv)
    numeric = sorted(set(numeric))
    if not numeric:
        return None

    rounded = int(round(day_max))
    if rounded < numeric[0]:
        for k in odds.keys():
            if str(k).strip().startswith("≤"):
                return str(k)
        return str(numeric[0])
    if rounded > numeric[-1]:
        for k in odds.keys():
            if str(k).strip().startswith("≥"):
                return str(k)
        return str(numeric[-1])

    nearest = min(numeric, key=lambda x: abs(x - rounded))
    return str(nearest)


def _compress_chronology(rows: list[dict[str, Any]], *, max_events: int = 8) -> list[dict[str, Any]]:
    if not rows:
        return []
    rows_sorted = sorted(rows, key=lambda r: str(r.get("timestamp_utc") or ""))

    events: list[dict[str, Any]] = []
    last_state: tuple[Any, Any, Any, Any] | None = None
    for r in rows_sorted:
        obs = r.get("observed") or {}
        market = r.get("market") or {}
        leader = market.get("market_leader") or {}

        state = (
            obs.get("day_max"),
            leader.get("label"),
            obs.get("market_reference_source"),
            obs.get("temperature_source_divergence_status"),
        )
        if last_state is None:
            events.append(r)
            last_state = state
            continue

        day_max_prev = _safe_float(last_state[0])
        day_max_now = _safe_float(state[0])
        day_max_bump = (
            (day_max_prev is None and day_max_now is not None)
            or (day_max_prev is not None and day_max_now is not None and day_max_now - day_max_prev >= 0.5)
        )
        leader_change = state[1] != last_state[1]
        ref_change = state[2] != last_state[2]
        div_change = state[3] != last_state[3]

        if day_max_bump or leader_change or ref_change or div_change:
            events.append(r)
            last_state = state

    if events and events[-1] is not rows_sorted[-1]:
        events.append(rows_sorted[-1])

    if len(events) <= max_events:
        return events

    keep: list[dict[str, Any]] = [events[0]]
    mid = events[1:-1]
    stride = max(1, len(mid) // max(1, (max_events - 2)))
    keep.extend(mid[::stride][: max_events - 2])
    keep.append(events[-1])
    return keep


def generate_report(
    *,
    market_day: str,
    snapshot_path: Path,
    closeout_audit_path: Path | None,
    signal_audit_path: Path | None,
    casebook_path: Path | None,
    out_path: Path,
    style: str = "detailed",
) -> None:
    snapshots = list(_read_jsonl(snapshot_path))
    if not snapshots:
        raise SystemExit(f"No snapshots in {snapshot_path}")

    style = (style or "detailed").strip().lower()
    if style not in {"detailed", "concise"}:
        raise SystemExit(f"Unsupported style: {style!r} (expected 'detailed' or 'concise')")

    rows_by_icao_day: dict[str, list[dict[str, Any]]] = {}

    # Prefer the last snapshot whose *station local date* matches market_day,
    # to avoid post-midnight resets contaminating the closeout view.
    last_by_icao: dict[str, dict[str, Any]] = {}
    last_any_by_icao: dict[str, dict[str, Any]] = {}
    for row in snapshots:
        icao = row.get("icao") or ""
        ts = row.get("timestamp_utc") or ""
        if not icao or not ts:
            continue

        prev_any = last_any_by_icao.get(icao)
        if prev_any is None or ts > (prev_any.get("timestamp_utc") or ""):
            last_any_by_icao[icao] = row

        if row.get("local_date") == market_day:
            rows_by_icao_day.setdefault(icao, []).append(row)

        if row.get("local_date") != market_day:
            continue
        prev = last_by_icao.get(icao)
        if prev is None or ts > (prev.get("timestamp_utc") or ""):
            last_by_icao[icao] = row

    # Fallback: if a city never produced a snapshot with local_date==market_day,
    # use its last snapshot but explicitly note the boundary risk downstream.
    for icao, row in last_any_by_icao.items():
        last_by_icao.setdefault(icao, row)

    closeout_rows_by_icao: dict[str, dict[str, Any]] = {}
    if closeout_audit_path and closeout_audit_path.exists():
        for row in _read_jsonl(closeout_audit_path):
            if row.get("date_local") != market_day:
                continue
            icao = row.get("icao")
            if icao:
                closeout_rows_by_icao[str(icao)] = row

    last_signal_by_icao: dict[str, dict[str, Any]] = {}
    if signal_audit_path and signal_audit_path.exists():
        for row in _read_jsonl(signal_audit_path):
            if row.get("target_local_date") != market_day:
                continue
            icao = row.get("icao")
            ts = row.get("timestamp_utc") or ""
            if not icao or not ts:
                continue
            icao = str(icao)
            prev = last_signal_by_icao.get(icao)
            if prev is None or ts > (prev.get("timestamp_utc") or ""):
                last_signal_by_icao[icao] = row

    now_utc = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    lines: list[str] = []
    lines.append(f"# Daily operator lesson draft — closeout `{market_day}`")
    lines.append("")
    lines.append(f"Generated: `{now_utc}` (local artifacts only; no live Polymarket fetch)")
    lines.append("")

    lines.append("## Closeout audit availability")
    if closeout_rows_by_icao:
        finalized = sum(
            1 for r in closeout_rows_by_icao.values() if r.get("audit_status") == "finalized"
        )
        lines.append(
            f"- `data/source_closeout_audit.jsonl` rows for `{market_day}`: `{len(closeout_rows_by_icao)}` (finalized: `{finalized}`)"
        )
    else:
        lines.append(
            f"- No rows found in `data/source_closeout_audit.jsonl` for `{market_day}` (audit may be lagging)."
        )
    lines.append("")

    lines.append("## Active cities (last snapshot per ICAO)")
    lines.append(f"Count: `{len(last_by_icao)}`")
    lines.append("")

    mismatch_count = 0
    div_counter: Counter[str] = Counter()
    flag_counter: Counter[str] = Counter()
    mismatch_samples: list[str] = []
    mismatch_icaos: list[str] = []
    missing_audit_icaos: list[str] = []
    unfinalized_audit_icaos: list[str] = []
    boundary_risk_icaos: list[str] = []
    div_icaos: dict[str, list[str]] = {}

    for icao in sorted(last_by_icao.keys()):
        row = last_by_icao[icao]
        day_rows = rows_by_icao_day.get(icao, [])
        city = row.get("city") or icao

        obs = row.get("observed") or {}
        market = row.get("market") or {}
        metar = row.get("metar") or {}
        qc = row.get("source_qc") or {}
        forecast = row.get("forecast") or {}
        models = row.get("models") or {}

        truth_bucket = _safe_float(obs.get("market_reference_bucket"))
        truth_max = _safe_float(obs.get("temperature_truth_max"))
        day_max = _safe_float(obs.get("day_max"))
        truth_status = obs.get("temperature_truth_status")
        truth_contract_status = obs.get("temperature_truth_contract_status")
        div_status = obs.get("temperature_source_divergence_status") or "(none)"
        div_counter[str(div_status)] += 1

        leader = market.get("market_leader") or {}
        odds = market.get("odds") or {}
        leader_label = leader.get("label")
        leader_prob = _prob_to_pct(leader.get("probability"))
        leader_mismatch = bool(leader.get("mismatch"))
        if leader_mismatch:
            mismatch_count += 1
            mismatch_icaos.append(icao)
            if leader_label is not None and truth_bucket is not None:
                mismatch_samples.append(
                    f"{icao} {_format_num(truth_bucket, ndigits=0)}->{leader_label}"
                )

        flags = qc.get("source_conflict_flags")
        if isinstance(flags, list):
            for fl in flags:
                flag_counter[str(fl)] += 1

        station_tz = row.get("station_tz")
        local_time = row.get("local_time")
        ts_utc = row.get("timestamp_utc")

        metar_time = metar.get("time_utc")
        metar_age = metar.get("age_min")
        metar_src = metar.get("source")
        wu_age = qc.get("wu_age_min")
        wu_delta = qc.get("wu_metar_delta")
        grade = qc.get("source_quality_grade")
        consensus = qc.get("consensus_status")
        conflict_flags = qc.get("source_conflict_flags")

        model_avg = _safe_float(models.get("avg"))
        model_range = models.get("range")
        f_final = _safe_float(forecast.get("final_max"))
        f_conf = _safe_float(forecast.get("confidence"))
        f_res = forecast.get("resolution_status")

        lines.append(f"### {city} (`{icao}`)")
        local_date = row.get("local_date")
        boundary_note = ""
        if local_date != market_day:
            boundary_note = f" (boundary_risk: local_date=`{local_date}` != market_day)"
            boundary_risk_icaos.append(icao)
        lines.append(
            f"- Snapshot: market_day=`{market_day}`; station_local_time=`{local_time}` tz=`{station_tz}`; utc=`{ts_utc}`{boundary_note}"
        )

        closeout = closeout_rows_by_icao.get(icao)
        if closeout is None:
            missing_audit_icaos.append(icao)
        elif closeout.get("audit_status") != "finalized":
            unfinalized_audit_icaos.append(icao)

        closeout_day_max = _safe_float((closeout or {}).get("day_max"))
        inferred_winner = _infer_winner_label_from_day_max(
            day_max=closeout_day_max if closeout else day_max,
            odds=odds if isinstance(odds, dict) else None,
        )
        if closeout:
            lines.append(
                f"- Closeout verdict: audit_status=`{closeout.get('audit_status')}` day_max_c={_format_num(closeout_day_max)} -> inferred_winner=`{inferred_winner}` (needs Polymarket UI confirmation)"
            )
        else:
            lines.append(
                f"- Closeout verdict: closeout audit missing; snapshot day_max_c={_format_num(day_max)} -> inferred_winner=`{inferred_winner}` (unverified)"
            )

        sig = last_signal_by_icao.get(icao)

        if style == "concise":
            lines.append(
                "- Near-final truth: "
                + ", ".join(
                    [
                        f"truth_status=`{truth_status}`",
                        f"contract_status=`{truth_contract_status}`",
                        f"bucket={_format_num(truth_bucket, ndigits=0) if truth_bucket is not None else 'None'}",
                        f"day_max_c={_format_num(day_max)}",
                        f"ref_src=`{obs.get('market_reference_source')}`",
                        f"div=`{div_status}`",
                    ]
                )
            )

            lines.append(
                f"- Odds (snapshot): winner=`{leader_label}` @ {(leader_prob or 0.0):.1f}%; top3={_format_top3(_top_odds(odds, n=3))}"
            )

            neighbors: list[str] = []
            if isinstance(odds, dict) and leader_label is not None:
                leader_num = _label_to_num(leader_label)
                if leader_num is not None:
                    for d in (-1, 1):
                        lab = str(int(round(leader_num + d)))
                        if lab in odds:
                            neighbors.append(lab)
            if neighbors:
                # compute peak for neighbors from day_rows
                peak_by_label: dict[str, float] = {}
                for r in day_rows:
                    modds = (r.get("market") or {}).get("odds") or {}
                    if not isinstance(modds, dict):
                        continue
                    for nb in neighbors:
                        pv = _safe_float(modds.get(nb))
                        if pv is None:
                            continue
                        peak_by_label[nb] = max(peak_by_label.get(nb, 0.0), pv)
                parts = []
                for nb in neighbors:
                    close_p = _safe_float(odds.get(nb))
                    peak_p = peak_by_label.get(nb)
                    parts.append(f"`{nb}` close={(_prob_to_pct(close_p) or 0.0):.1f}% peak={(_prob_to_pct(peak_p) or 0.0):.1f}%")
                lines.append("- Failed neighbors: " + "; ".join(parts))

            # 3-point chronology: start, first time reaching final day_max, last
            events = _compress_chronology(day_rows, max_events=50) if day_rows else []
            if events:
                final_dm = _safe_float((events[-1].get("observed") or {}).get("day_max"))
                reach = None
                if final_dm is not None:
                    for ev in events:
                        dm = _safe_float((ev.get("observed") or {}).get("day_max"))
                        if dm is not None and abs(dm - final_dm) < 1e-6:
                            reach = ev
                            break
                pick = [events[0]]
                if reach and reach is not events[0] and reach is not events[-1]:
                    pick.append(reach)
                if events[-1] is not events[0]:
                    pick.append(events[-1])
                chrono_bits = []
                for ev in pick:
                    lt = ev.get("local_time")
                    ob = ev.get("observed") or {}
                    mk = ev.get("market") or {}
                    ld = (mk.get("market_leader") or {}).get("label")
                    lp = _prob_to_pct((mk.get("market_leader") or {}).get("probability"))
                    ref_src = ob.get("market_reference_source")
                    div = ob.get("temperature_source_divergence_status")
                    dm = _safe_float(ob.get("day_max"))
                    bits = [f"`{lt}` dm={_format_num(dm)} leader=`{ld}`@{(lp or 0.0):.0f}%"]
                    if ref_src:
                        bits.append(f"ref=`{ref_src}`")
                    if div and div not in {"aligned", "(none)", None}:
                        bits.append(f"div=`{div}`")
                    chrono_bits.append(", ".join(bits))
                lines.append("- Chronology (3pt): " + " → ".join(chrono_bits))

            lines.append(
                f"- METAR/WU: METAR `{metar_time}` age_min={metar_age} src=`{metar_src}`; wu_age_min={wu_age} wu_metar_delta_c={wu_delta}"
            )
            lines.append(
                f"- Source/QC: grade=`{grade}` consensus=`{consensus}` conflict_flags={conflict_flags}"
            )
            lines.append(
                f"- Model/card: final_max_c={_format_num(f_final)} conf={_format_num(f_conf, ndigits=0)} res=`{f_res}`; model_avg_c={_format_num(model_avg)} range={model_range}"
            )
            if closeout:
                lines.append(
                    f"- Closeout audit: consensus=`{closeout.get('consensus_status')}` verif_grade=`{closeout.get('verification_quality_grade')}` guard=`{closeout.get('truth_path_guard_status')}` taf=`{closeout.get('taf_state')}` nowcast=`{closeout.get('nowcast_state')}`"
                )
            if sig:
                lines.append(
                    f"- Dry-run signal: decision=`{sig.get('decision')}` contract=`{sig.get('contract_label')}` mkt_prob={sig.get('market_prob')} our_prob={sig.get('our_prob')} edge_pct={sig.get('edge_pct')} odds_status=`{sig.get('odds_status')}`"
                )

            unverified: list[str] = ["needs_polymarket_ui_resolution_screenshot"]
            if leader_mismatch:
                unverified.append("truth!=odds_winner")
            if div_status and div_status not in {"aligned", "(none)", None}:
                unverified.append(f"div:{div_status}")
                div_icaos.setdefault(str(div_status), []).append(icao)
            if closeout is None:
                unverified.append("closeout_audit_missing")
            if local_date != market_day:
                unverified.append("boundary_risk")
            lines.append(
                "- Unverified/needs operator: " + ", ".join([f"`{x}`" for x in unverified])
            )
            lines.append("")
            continue

        truth_parts: list[str] = [
            f"truth_status=`{truth_status}`",
            f"truth_contract_status=`{truth_contract_status}`",
        ]
        if truth_bucket is not None:
            truth_parts.append(f"reference_bucket={_format_num(truth_bucket, ndigits=0)}")
        if truth_max is not None:
            truth_parts.append(f"truth_max_c={_format_num(truth_max)}")
        if day_max is not None:
            truth_parts.append(f"day_max_c={_format_num(day_max)}")
        if obs.get("day_max_time_local"):
            truth_parts.append(f"day_max_time_local=`{obs.get('day_max_time_local')}`")
        if obs.get("market_reference_source"):
            truth_parts.append(f"reference_source=`{obs.get('market_reference_source')}`")
        lines.append("- Near-final truth: " + ", ".join(truth_parts))

        top3 = _top_odds(odds, n=3)
        leader_line = f"- Odds winner: `{leader_label}`"
        if leader_prob is not None:
            leader_line += f" @ {leader_prob:.1f}%"
        leader_line += f"; top3={_format_top3(top3)}"
        lines.append(leader_line)

        neighbor_labels: list[str] = []
        if inferred_winner and isinstance(odds, dict):
            win_num = _label_to_num(inferred_winner)
            if win_num is not None:
                nums: list[int] = []
                for k in odds.keys():
                    v = _label_to_num(k)
                    if v is None:
                        continue
                    iv = int(round(v))
                    if abs(v - iv) < 1e-9:
                        nums.append(iv)
                nums = sorted(set(nums))
                w = int(round(win_num))
                lower = max([x for x in nums if x < w], default=None)
                upper = min([x for x in nums if x > w], default=None)
                if lower is not None:
                    neighbor_labels.append(str(lower))
                if upper is not None:
                    neighbor_labels.append(str(upper))

        if neighbor_labels and day_rows:
            max_prob_seen: dict[str, float] = {}
            for r in day_rows:
                o = (r.get("market") or {}).get("odds")
                if not isinstance(o, dict):
                    continue
                for lab in neighbor_labels:
                    pv = _safe_float(o.get(lab))
                    if pv is None:
                        continue
                    max_prob_seen[lab] = max(max_prob_seen.get(lab, 0.0), pv)
            if isinstance(odds, dict):
                neigh_parts: list[str] = []
                for lab in neighbor_labels:
                    close_p = _safe_float(odds.get(lab))
                    peak_p = max_prob_seen.get(lab)
                    neigh_parts.append(
                        f"`{lab}` close={(_prob_to_pct(close_p) or 0.0):.1f}% peak={(_prob_to_pct(peak_p) or 0.0):.1f}%"
                    )
                lines.append("- Failed neighbors (adjacent): " + "; ".join(neigh_parts))

        if day_rows:
            events = _compress_chronology(day_rows, max_events=8)
            if events:
                lines.append("- WU/METAR/odds chronology (compressed from snapshots):")
                for ev in events:
                    ev_obs = ev.get("observed") or {}
                    ev_mkt = ev.get("market") or {}
                    ev_leader = ev_mkt.get("market_leader") or {}
                    tloc = ev.get("local_time") or "?"
                    tday = _format_num(_safe_float(ev_obs.get("day_max")))
                    llabel = ev_leader.get("label")
                    lprob = _prob_to_pct(ev_leader.get("probability"))
                    ref_src = ev_obs.get("market_reference_source")
                    ref_status = ev_obs.get("market_reference_status")
                    div = ev_obs.get("temperature_source_divergence_status")
                    bits = [
                        f"`{tloc}`",
                        f"day_max={tday}",
                        f"leader=`{llabel}`{'' if lprob is None else f'@{lprob:.0f}%'}",
                    ]
                    if ref_src:
                        bits.append(f"ref_src=`{ref_src}`")
                    if ref_status:
                        bits.append(f"ref_status=`{ref_status}`")
                    if div and div not in {"aligned", "(none)", None}:
                        bits.append(f"div=`{div}`")
                    lines.append("  - " + ", ".join(bits))

        wu_present = qc.get("wu_present")
        lines.append(
            f"- METAR/WU: METAR `{metar_time}` age_min={metar_age} src=`{metar_src}`; WU_present={wu_present} wu_age_min={wu_age} wu_metar_delta_c={wu_delta}"
        )

        lines.append(
            f"- Source/QC: grade=`{grade}` consensus=`{consensus}` conflict_flags={conflict_flags}"
        )

        lines.append(
            f"- Model/card: forecast_final_max_c={_format_num(f_final)} confidence={_format_num(f_conf, ndigits=0)} resolution_status=`{f_res}`; model_avg_c={_format_num(model_avg)} range={model_range}"
        )

        if closeout:
            lines.append(
                f"- Closeout audit: consensus_status=`{closeout.get('consensus_status')}` verification_grade=`{closeout.get('verification_quality_grade')}` truth_path_guard_status=`{closeout.get('truth_path_guard_status')}` taf_state=`{closeout.get('taf_state')}` nowcast_state=`{closeout.get('nowcast_state')}`"
            )

        sig = last_signal_by_icao.get(icao)
        if sig:
            lines.append(
                f"- Dry-run signal: decision=`{sig.get('decision')}` contract_label=`{sig.get('contract_label')}` market_prob={sig.get('market_prob')} our_prob={sig.get('our_prob')} edge_pct={sig.get('edge_pct')} odds_status=`{sig.get('odds_status')}`"
            )

        unverified: list[str] = ["needs_polymarket_ui_resolution_screenshot"]
        if leader_mismatch:
            unverified.append("truth!=odds_winner")
        if div_status and div_status not in {"aligned", "(none)", None}:
            unverified.append(f"div:{div_status}")
            div_icaos.setdefault(str(div_status), []).append(icao)
        if closeout is None:
            unverified.append("closeout_audit_missing")
        lines.append(
            "- Unverified/needs operator: " + ", ".join([f"`{x}`" for x in unverified])
        )
        lines.append("")

    lines.append("## Operator checklist (needs screenshots / embeds)")
    lines.append("- Always: capture Polymarket resolution/result UI per city (contract + resolved bucket + settlement source label).")
    if missing_audit_icaos:
        lines.append(f"- Closeout audit missing ({len(missing_audit_icaos)}): " + ", ".join([f"`{x}`" for x in sorted(missing_audit_icaos)]))
    if unfinalized_audit_icaos:
        lines.append(
            f"- Closeout audit not finalized ({len(unfinalized_audit_icaos)}): "
            + ", ".join([f"`{x}`" for x in sorted(unfinalized_audit_icaos)])
        )
    if mismatch_icaos:
        lines.append(
            f"- truth!=odds_winner flagged ({len(mismatch_icaos)}): "
            + ", ".join([f"`{x}`" for x in sorted(mismatch_icaos)])
        )
    if div_icaos:
        for div_key, icaos in sorted(div_icaos.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            lines.append(f"- Divergence `{div_key}` ({len(icaos)}): " + ", ".join([f"`{x}`" for x in sorted(set(icaos))]))
    if boundary_risk_icaos:
        lines.append(
            f"- boundary_risk ({len(boundary_risk_icaos)}): "
            + ", ".join([f"`{x}`" for x in sorted(boundary_risk_icaos)])
        )
    lines.append("")

    lines.append("## Cross-market lessons (auto-extracted)")
    lines.append(f"- truth!=odds_winner count (snapshot leader mismatch): `{mismatch_count}`")
    if mismatch_samples:
        lines.append(f"  - sample: {'; '.join(mismatch_samples[:12])}")
    if div_counter:
        div_parts = ", ".join([f"`{k}`={v}" for k, v in div_counter.most_common()])
        lines.append(f"- divergence_status counts: {div_parts}")
    if flag_counter:
        flag_parts = ", ".join([f"`{k}`={v}" for k, v in flag_counter.most_common(10)])
        lines.append(f"- top QC conflict_flags: {flag_parts}")
    lines.append("")

    lines.append("## Casebook pointers (manual)")
    lines.append(
        "- Review relevant casebook tags: `truth!=odds_winner`, `proxy_above_settlement`, `settlement_above_proxy`, `consensus_sparse_support`, `taf_conflict`, `nowcast_conflict`."
    )
    if casebook_path:
        lines.append(f"- Casebook source: `{casebook_path.as_posix()}`")

    _ensure_dir(out_path)
    out_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a daily operator lesson draft from local artifacts."
    )
    parser.add_argument("--market-day", required=True, help="e.g. 2026-05-14")
    parser.add_argument(
        "--snapshots",
        default="data/backtest_snapshots",
        help="Directory containing <YYYY-MM-DD>.jsonl snapshot files",
    )
    parser.add_argument(
        "--closeout-audit",
        default="data/source_closeout_audit.jsonl",
        help="JSONL closeout audit (optional)",
    )
    parser.add_argument(
        "--signal-audit",
        default="data/dry_run_signal_audit.jsonl",
        help="JSONL dry-run signal audit (optional)",
    )
    parser.add_argument(
        "--casebook",
        default="reports/analysis/operator_lesson_casebook.md",
        help="Casebook markdown path (optional)",
    )
    parser.add_argument("--out", default="reports/analysis", help="Output directory")
    parser.add_argument(
        "--style",
        default="detailed",
        choices=["detailed", "concise"],
        help="Report verbosity style",
    )
    args = parser.parse_args()

    market_day: str = args.market_day
    snapshot_path = Path(args.snapshots) / f"{market_day}.jsonl"
    if not snapshot_path.exists():
        raise SystemExit(f"Snapshot file not found: {snapshot_path}")

    closeout_audit = Path(args.closeout_audit) if args.closeout_audit else None
    signal_audit = Path(args.signal_audit) if args.signal_audit else None
    casebook = Path(args.casebook) if args.casebook else None

    out_dir = Path(args.out)
    suffix = "" if args.style == "detailed" else "_concise"
    out_path = out_dir / f"daily_operator_lesson_draft_{market_day}{suffix}.md"

    generate_report(
        market_day=market_day,
        snapshot_path=snapshot_path,
        closeout_audit_path=closeout_audit,
        signal_audit_path=signal_audit,
        casebook_path=casebook,
        out_path=out_path,
        style=args.style,
    )


if __name__ == "__main__":
    main()
