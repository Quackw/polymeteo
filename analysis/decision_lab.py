from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly decision lab that turns analysis artifacts into prioritized next actions.

import csv
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


DECISION_LAB_OUTPUT_CSV_PATH = Path("reports/analysis/decision_lab_output.csv")
DECISION_LAB_REPORT_PATH = Path("reports/analysis/decision_lab_report.md")


def safe_float(value):
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    materialized = list(rows)
    if not materialized:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in materialized:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _priority_rank(priority: str) -> int:
    return {"high": 0, "medium": 1, "low": 2}.get(str(priority), 9)


def _lab_item(
    *,
    item_id: str,
    item_type: str,
    priority: str,
    recommendation: str,
    evidence: str,
    scope: str = "",
) -> Dict[str, object]:
    return {
        "id": item_id,
        "type": item_type,
        "priority": priority,
        "scope": scope,
        "recommendation": recommendation,
        "evidence": evidence,
    }


def _merge_similar_items(rows: Sequence[Dict[str, object]]) -> List[Dict[str, object]]:
    merged: Dict[str, Dict[str, object]] = {}
    for row in rows:
        row_type = str(row.get("type") or "")
        scope = str(row.get("scope") or "")
        merge_key = f"{row_type}:{scope}" if row_type in {"policy", "data"} and scope else str(row.get("id"))
        existing = merged.get(merge_key)
        if existing is None:
            merged[merge_key] = dict(row)
            continue
        if _priority_rank(str(row.get("priority"))) < _priority_rank(str(existing.get("priority"))):
            existing["priority"] = row.get("priority")
        recommendations = list(
            dict.fromkeys(
                item
                for item in [str(existing.get("recommendation") or "").strip(), str(row.get("recommendation") or "").strip()]
                if item
            )
        )
        evidences = list(
            dict.fromkeys(
                item
                for item in [str(existing.get("evidence") or "").strip(), str(row.get("evidence") or "").strip()]
                if item
            )
        )
        if row_type == "policy" and scope:
            has_market_pressure = any("рынок слишком часто быстрее сигнала" in item for item in recommendations)
            has_guardrails = any("Не ослаблять guardrails" in item for item in recommendations)
            if has_market_pressure and has_guardrails:
                existing["recommendation"] = (
                    f"Не ослаблять guardrails по `{scope}`: город остаётся проблемным для actionability, "
                    "а рынок слишком часто быстрее сигнала."
                )
            else:
                existing["recommendation"] = recommendations[0] if recommendations else ""
        else:
            existing["recommendation"] = "; ".join(recommendations)
        existing["evidence"] = "; ".join(evidences)
        existing["id"] = merge_key
        merged[merge_key] = existing
    return list(merged.values())


def build_decision_lab_rows(repo_root: Path) -> List[Dict[str, object]]:
    analysis_dir = repo_root / "reports" / "analysis"
    source_rows = load_csv_rows(analysis_dir / "source_health_table.csv")
    city_rows = load_csv_rows(analysis_dir / "city_status_matrix.csv")
    signal_rows = load_csv_rows(analysis_dir / "signal_quality_ranking.csv")
    market_edge_rows = load_csv_rows(analysis_dir / "market_edge_city_regime_matrix.csv")
    shadow_rows = load_csv_rows(analysis_dir / "shadow_metrics.csv")

    items: List[Dict[str, object]] = []

    for row in source_rows:
        source = str(row.get("source") or "")
        health = str(row.get("health") or "")
        status = str(row.get("status") or "")
        current_mode = str(row.get("current_mode") or "")
        if health == "healthy" and status in {"fresh", "standby"}:
            continue
        if current_mode == "standby":
            continue
        if health != "healthy" or status != "fresh":
            items.append(
                _lab_item(
                    item_id=f"data:{source}",
                    item_type="data",
                    priority="high" if source == "metar_pipeline" else "medium",
                    scope=source,
                    recommendation=f"Проверить и стабилизировать источник `{source}`: сейчас он {health}/{status}.",
                    evidence=str(row.get("last_error") or row.get("last_detail") or ""),
                )
            )

    for row in signal_rows:
        signal_family = str(row.get("signal_family") or "")
        trade_utility = safe_float(row.get("trade_utility_score")) or 0.0
        false_alarm = safe_float(row.get("edge_false_alarm_rate")) or 0.0
        brier_skill = safe_float(row.get("edge_brier_skill"))
        sample_size = int(safe_float(row.get("sample_size")) or 0)
        if false_alarm >= 0.5 or (brier_skill is not None and brier_skill < 0):
            items.append(
                _lab_item(
                    item_id=f"signal:{signal_family}",
                    item_type="signal",
                    priority="high" if trade_utility <= 0 else "medium",
                    scope=signal_family,
                    recommendation=f"Ослабить роль `{signal_family}` как trigger; держать его как фильтр или secondary evidence.",
                    evidence=f"utility={trade_utility:.3f}, false_alarm={false_alarm:.3f}, brier_skill={brier_skill if brier_skill is not None else 'n/a'}, sample={sample_size}",
                )
            )

    for row in market_edge_rows:
        icao = str(row.get("icao") or "")
        signal_led = int(safe_float(row.get("signal_led_days")) or 0)
        market_led = int(safe_float(row.get("market_led_days")) or 0)
        five_minute = int(safe_float(row.get("five_minute_reprice_windows")) or 0)
        if five_minute >= 10 or market_led > signal_led:
            items.append(
                _lab_item(
                    item_id=f"policy:{icao}:leadlag",
                    item_type="policy",
                    priority="high" if market_led > signal_led else "medium",
                    scope=icao,
                    recommendation=f"Держать `{icao}` в консервативном preview/shadow режиме: рынок слишком часто быстрее сигнала.",
                    evidence=f"signal_led={signal_led}, market_led={market_led}, 5m_windows={five_minute}",
                )
            )

    for row in city_rows:
        icao = str(row.get("icao") or "")
        zone = str(row.get("zone") or "")
        ops_tag = str(row.get("ops_tag") or "")
        timing_status = str(row.get("timing_status") or "")
        if zone == "red" or ops_tag == "no-trade":
            items.append(
                _lab_item(
                    item_id=f"policy:{icao}:zone",
                    item_type="policy",
                    priority="high",
                    scope=icao,
                    recommendation=f"Не ослаблять guardrails по `{icao}`: город остаётся проблемным для actionability.",
                    evidence=f"zone={zone}, ops_tag={ops_tag}, timing={timing_status}, market={row.get('latest_market_verdict') or ''}",
                )
            )

    for row in shadow_rows:
        challenger = str(row.get("challenger_model") or "")
        icao = str(row.get("icao") or "")
        regime = str(row.get("regime") or "")
        advantage = safe_float(row.get("mean_advantage_c")) or 0.0
        sample_days = int(safe_float(row.get("sample_days")) or 0)
        coverage_ratio = safe_float(row.get("coverage_ratio_total"))
        verdict = str(row.get("shadow_verdict") or "")
        if verdict == "challenger_better" and sample_days >= 2:
            items.append(
                _lab_item(
                    item_id=f"model:{challenger}:{icao}:{regime}",
                    item_type="model",
                    priority="medium" if sample_days < 4 else "high",
                    scope=f"{icao}/{regime}",
                    recommendation=f"Усилить shadow-наблюдение за `{challenger}` для `{icao}` в режиме `{regime}`: challenger стабильно лучше champion.",
                    evidence=f"advantage={advantage:+.3f}C, sample={sample_days}, coverage={coverage_ratio if coverage_ratio is not None else row.get('coverage_state') or 'n/a'}",
                )
            )
        elif challenger.endswith("ENS") and coverage_ratio is not None and coverage_ratio < 0.5:
            items.append(
                _lab_item(
                    item_id=f"data:{challenger}:{icao}:{regime}",
                    item_type="data",
                    priority="medium",
                    scope=f"{icao}/{regime}",
                    recommendation=f"Добрать coverage по `{challenger}` перед любыми выводами по `{icao}` / `{regime}`.",
                    evidence=f"coverage_ratio={coverage_ratio:.3f}, sample={sample_days}",
                )
            )

    deduped: Dict[str, Dict[str, object]] = {}
    for item in items:
        existing = deduped.get(str(item["id"]))
        if existing is None or _priority_rank(str(item["priority"])) < _priority_rank(str(existing["priority"])):
            deduped[str(item["id"])] = item

    merged_rows = _merge_similar_items(list(deduped.values()))
    rows = sorted(
        merged_rows,
        key=lambda row: (_priority_rank(str(row.get("priority"))), str(row.get("type")), str(row.get("id"))),
    )
    return rows


def render_decision_lab_report(rows: Sequence[Dict[str, object]]) -> str:
    works_well = [row for row in rows if row.get("type") == "model" and row.get("priority") in {"medium", "low"}]
    degrading = [row for row in rows if row.get("priority") == "high"]
    next_phase = [row for row in rows if row.get("priority") in {"high", "medium"}]
    agent_tasks = next_phase[:8]

    lines = [
        "# Decision Lab report",
        "",
        "## Что работает хорошо",
        render_table(
            ["Type", "Scope", "Recommendation", "Evidence"],
            [
                [
                    row.get("type") or "",
                    row.get("scope") or "",
                    row.get("recommendation") or "",
                    row.get("evidence") or "",
                ]
                for row in works_well[:8]
            ],
        ),
        "",
        "## Что деградирует",
        render_table(
            ["Priority", "Type", "Scope", "Recommendation", "Evidence"],
            [
                [
                    row.get("priority") or "",
                    row.get("type") or "",
                    row.get("scope") or "",
                    row.get("recommendation") or "",
                    row.get("evidence") or "",
                ]
                for row in degrading[:12]
            ],
        ),
        "",
        "## Что сделать в следующую фазу",
        render_table(
            ["Priority", "Type", "Scope", "Recommendation"],
            [
                [
                    row.get("priority") or "",
                    row.get("type") or "",
                    row.get("scope") or "",
                    row.get("recommendation") or "",
                ]
                for row in next_phase[:12]
            ],
        ),
        "",
        "## Agent Tasks",
        render_table(
            ["Priority", "Task type", "Scope", "Task"],
            [
                [
                    row.get("priority") or "",
                    row.get("type") or "",
                    row.get("scope") or "",
                    row.get("recommendation") or "",
                ]
                for row in agent_tasks
            ],
        ),
        "",
    ]
    return "\n".join(lines)


def build_decision_lab_outputs(repo_root: Path) -> Dict[str, Path]:
    rows = build_decision_lab_rows(repo_root)
    output_path = repo_root / DECISION_LAB_OUTPUT_CSV_PATH
    report_path = repo_root / DECISION_LAB_REPORT_PATH
    write_csv(output_path, rows)
    report_path.write_text(render_decision_lab_report(rows), encoding="utf-8")
    return {
        "decision_lab_output_path": output_path,
        "decision_lab_report_path": report_path,
    }
