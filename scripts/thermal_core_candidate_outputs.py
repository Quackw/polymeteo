"""Output helpers for thermal core candidate generator.

Output-only helpers. They do not generate candidates, place orders, change
live flags, or alter risk limits.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Thermal Core Candidate Generator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-first**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- By label: `{payload.get('summary', {}).get('by_label')}`",
        f"- Trusted / untrusted price rows: **{payload.get('summary', {}).get('trusted_price_rows')} / {payload.get('summary', {}).get('untrusted_price_rows')}**",
        f"- Untrusted price reasons: `{payload.get('summary', {}).get('by_untrusted_price_reason')}`",
        "",
        "| Class | Side | City | Bucket | YES | NO | Price quality | Score | Why |",
        "|---|---|---|---:|---:|---:|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_label')} | {row.get('side')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')}{row.get('market_unit') or ''} | {row.get('yes_probability')} | "
            f"{row.get('no_price')} | {row.get('candidate_price_trust_status')} | {row.get('priority_score')} | "
            f"{row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"
