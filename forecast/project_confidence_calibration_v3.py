from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List

from evidence.project_backtest_verification import run_source_verification_backtest
from evidence.project_source_verification import verification_row_usable_for_calibration


def _rate(num: int, den: int):
    if den <= 0:
        return None
    return round(num / den, 3)


def build_confidence_calibration_v3_preview(rows: Iterable[Dict], *, warmup_rows: int = 3) -> Dict[str, object]:
    replay = run_source_verification_backtest(rows, warmup_rows=warmup_rows)
    replay_rows = replay.get("rows") or []
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in replay_rows:
        grouped[(str(row.get("icao") or ""), str(row.get("issued_phase") or "unknown"))].append(dict(row))

    preview_rows: List[Dict] = []
    for (icao, regime), scoped in sorted(grouped.items()):
        sample_size = len(scoped)
        usable_rows = [row for row in scoped if verification_row_usable_for_calibration(row)]
        weak_sample_rows = [
            row for row in scoped
            if bool(row.get("weak_sample_flag_before"))
            or (row.get("usable_verified_sample_size_before") is not None and int(row.get("usable_verified_sample_size_before")) < 5)
        ]
        support_ready_rows = [
            row for row in usable_rows
            if any(
                row.get(flag) is True
                for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag", "nearby_supported_flag")
            )
        ]
        sparse_support_rows = [
            row for row in usable_rows
            if all(row.get(flag) is None for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag"))
        ]
        positive_candidate_rows = [
            row for row in support_ready_rows
            if not bool(row.get("weak_sample_flag_before"))
            and (row.get("usable_verified_sample_size_before") is None or int(row.get("usable_verified_sample_size_before")) >= 5)
        ]
        if positive_candidate_rows:
            status = "candidate"
        elif support_ready_rows:
            status = "watch"
        else:
            status = "not_ready"

        preview_rows.append(
            {
                "icao": icao,
                "regime": regime,
                "sample_size": sample_size,
                "usable_row_count": len(usable_rows),
                "weak_sample_row_count": len(weak_sample_rows),
                "support_ready_row_count": len(support_ready_rows),
                "positive_candidate_row_count": len(positive_candidate_rows),
                "sparse_support_row_count": len(sparse_support_rows),
                "support_ready_rate": _rate(len(support_ready_rows), len(usable_rows)),
                "positive_candidate_rate": _rate(len(positive_candidate_rows), len(usable_rows)),
                "status": status,
                "recommended_next_step": (
                    "collect more live rows before any positive confidence uplift"
                    if status == "not_ready"
                    else "keep bounded uplift disabled until support repeats on more live rows"
                    if status == "watch"
                    else "candidate for bounded v3 uplift once live support repeats and stays explainable"
                ),
            }
        )

    overall = {
        "row_count": len(replay_rows),
        "segment_count": len(preview_rows),
        "candidate_segments": sum(1 for row in preview_rows if row["status"] == "candidate"),
        "watch_segments": sum(1 for row in preview_rows if row["status"] == "watch"),
        "not_ready_segments": sum(1 for row in preview_rows if row["status"] == "not_ready"),
    }
    return {
        "overall": overall,
        "preview_rows": preview_rows,
    }


def render_confidence_calibration_v3_preview(preview: Dict[str, object]) -> str:
    overall = preview.get("overall") or {}
    rows = preview.get("preview_rows") or []
    lines = [
        "# Confidence calibration v3 preview",
        "",
        "## Executive summary",
        f"- Replay rows seen: **{overall.get('row_count', 0)}**.",
        f"- Candidate segments for future bounded uplift: **{overall.get('candidate_segments', 0)}**.",
        f"- Watch segments: **{overall.get('watch_segments', 0)}**.",
        f"- Not-ready segments: **{overall.get('not_ready_segments', 0)}**.",
        "- This is a preparation layer only. It does **not** change the live confidence engine.",
        "",
        "## Segment readiness",
        "| ICAO | Regime | Sample | Usable | Weak-sample rows | Support-ready | Positive-candidate | Status | Next step |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {regime} | {sample} | {usable} | {weak} | {support} | {candidate} | {status} | {next_step} |".format(
                icao=row["icao"],
                regime=row["regime"],
                sample=row["sample_size"],
                usable=row["usable_row_count"],
                weak=row["weak_sample_row_count"],
                support=row["support_ready_row_count"],
                candidate=row["positive_candidate_row_count"],
                status=row["status"],
                next_step=row["recommended_next_step"],
            )
        )
    return "\n".join(lines) + "\n"
