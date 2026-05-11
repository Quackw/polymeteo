from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _fmt_pct(value: Any, *, digits: int = 0) -> str:
    prob = _safe_float(value)
    if prob is None:
        return "—"
    prob = max(0.0, min(1.0, float(prob)))
    return f"{prob * 100:.{digits}f}%"


def _fmt_num(value: Any, *, digits: int = 1) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return "—"
    return f"{parsed:.{digits}f}"


def _iso_to_date(value: Any) -> str:
    text = str(value or "").strip()
    if len(text) >= 10:
        return text[:10]
    return "unknown"


def _bucket_label(value: Any) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return "—"
    bucket = int(parsed + 0.5) if parsed >= 0 else int(parsed - 0.5)
    return f"{bucket}°C"


def _temperature_story(row: Mapping[str, Any]) -> str:
    current = _safe_float(row.get("current_temp_c") or row.get("current_temp"))
    day_max = _safe_float(row.get("day_max_c") or row.get("day_max"))
    forecast = _safe_float(row.get("forecast_max_c") or row.get("predicted_max_c") or row.get("predicted_max"))
    strike = _safe_float(row.get("strike_c") or row.get("contract_strike_c") or row.get("strike"))
    values = [value for value in (current, day_max, forecast) if value is not None]
    expected = max(values) if values else None
    if expected is None:
        return "—"

    label = _bucket_label(expected)
    parts = [f"main {label}"]
    if day_max is not None and forecast is not None:
        remaining = forecast - day_max
        if remaining >= 1.0:
            parts.append(f"upside +{remaining:.1f}°C")
        elif remaining <= 0.2:
            parts.append("near cap")
        else:
            parts.append(f"room +{remaining:.1f}°C")
    if strike is not None and expected is not None:
        distance = expected - strike
        if distance >= 1.0:
            parts.append("above strike")
        elif distance <= -1.0:
            parts.append("below strike")
    return "; ".join(parts)


def _regime_label(row: Mapping[str, Any]) -> str:
    for key in ("day_state", "range_state", "model_divergence", "model_agreement"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return "—"


def _bucket_guard(row: Mapping[str, Any]) -> str:
    boundary = str(row.get("boundary_bucket") or "").strip()
    margin = _safe_float(row.get("boundary_margin_c"))
    hint = str(row.get("range_hint") or "").strip()
    if boundary:
        if margin is None:
            return boundary
        return f"{boundary} {margin:+.1f}°C"
    if hint:
        return hint
    return "—"


def render_compact_dry_run_operator_report(
    *,
    generated_at_utc: Optional[str],
    feature_rows: Iterable[Mapping[str, Any]],
    max_rows: int = 20,
) -> str:
    rows: List[Mapping[str, Any]] = list(feature_rows)
    rows.sort(key=lambda item: abs(_safe_float(item.get("edge_pct")) or 0.0), reverse=True)
    rows = rows[: max(1, int(max_rows))]

    date_label = _iso_to_date(generated_at_utc)
    timestamp = generated_at_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
    lines: List[str] = []
    lines.append(f"# Dry-run operator report | {date_label}")
    lines.append(f"- Generated at (UTC): `{timestamp}`")
    lines.append("")
    lines.append("| City | Strike | Decision | Edge | Temp read | Regime | Guard | L/C/U | Truth | Preview | Tail diag |")
    lines.append("|---|---:|---|---:|---|---|---|---|---|---|---|")

    for row in rows:
        icao = str(row.get("icao") or "").upper()
        city = str(row.get("city") or row.get("name") or icao).strip() or icao
        strike = row.get("strike_c") or row.get("contract_strike_c") or row.get("strike") or "—"
        decision = str(row.get("decision") or "—")
        edge = _safe_float(row.get("edge_pct"))
        edge_text = "—" if edge is None else f"{edge:+.2f}"
        probs = row.get("bucket_probs") or {}
        lcu = (
            f"{_fmt_pct(probs.get('p_bucket_lower'), digits=0)}/"
            f"{_fmt_pct(probs.get('p_bucket_current'), digits=0)}/"
            f"{_fmt_pct(probs.get('p_bucket_upper'), digits=0)}"
            if isinstance(probs, Mapping)
            else "—"
        )
        truth = str(row.get("temperature_truth_contract_status") or row.get("temperature_truth_status") or "—")
        preview = str(row.get("preview_status") or "—")
        temp_read = _temperature_story(row)
        regime = _regime_label(row)
        guard = _bucket_guard(row)
        tail_flag = ""
        if isinstance(probs, Mapping) and probs.get("evt_tail_diagnostic_flag"):
            tail_side = probs.get("evt_tail_diagnostic_side") or "tail"
            tail_z = probs.get("evt_tail_diagnostic_z")
            tail_flag = f"{tail_side} z={tail_z}"
        else:
            tail_flag = "—"

        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{icao}` {city}",
                    str(strike),
                    decision,
                    edge_text,
                    temp_read,
                    regime,
                    guard,
                    lcu,
                    truth,
                    preview,
                    tail_flag,
                ]
            )
            + " |"
        )

    return "\n".join(lines).rstrip() + "\n"
