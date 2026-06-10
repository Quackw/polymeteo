"""Output rendering helpers for weather brain pre-flip alert board.

Pure output layer only. These helpers render already-built payloads and write
JSON/Markdown/CSV artifacts; they do not score alerts, change gates, send
Telegram messages, or touch live/risk/order state.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Mapping


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Pre-Flip Alert Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-first pre-flip watch**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_alert_status')}`",
        f"- Bucket sources: `{summary.get('by_candidate_bucket_source')}`",
        f"- Bucket link status: `{summary.get('by_candidate_bucket_link_status')}`",
        f"- Telegram-ready candidates: **{summary.get('telegram_alert_candidates')}**",
        f"- Review-only candidates: **{summary.get('review_alert_candidates')}**",
        "",
        "| Status | ICAO | Primary | Next | Score | Path | Distance | Weather | Why |",
        "|---|---:|---:|---:|---:|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("alert_status") == "observe_only":
            continue
        lines.append(
            "| {status} | `{icao}` | {primary} | {next_bucket} | {score} | {path} | {distance} | {weather} | {why} |".format(
                status=row.get("alert_status"),
                icao=row.get("icao"),
                primary=row.get("primary_bucket"),
                next_bucket=row.get("candidate_next_bucket"),
                score=row.get("alert_score"),
                path=row.get("heating_path"),
                distance=row.get("distance_to_next_bucket"),
                weather=row.get("weather_trust_verdict"),
                why=", ".join(str(item) for item in row.get("support_reasons") or [])[:180],
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path,
    output_md: Path,
    output_csv: Path,
) -> None:
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    rows_out = list(payload.get("rows") or [])
    if rows_out:
        with output_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows_out[0].keys()), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows_out)
