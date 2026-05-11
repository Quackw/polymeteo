from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: product-control backlog, priority queue, and do-not-touch registry.

This module turns scattered analysis reports into a single operator queue. It is
report-only: no live truth, thresholds, alert routing, settlement truth, or
trading logic is changed.
"""

import csv
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence


BACKLOG_FIELDS = [
    "item_id",
    "generated_at_utc",
    "source_artifact",
    "city_key",
    "city",
    "category",
    "revenue_impact",
    "title",
    "severity",
    "impact",
    "confidence",
    "effort",
    "priority_score",
    "owner_role",
    "status",
    "next_step",
    "do_not_touch_scope",
    "notes",
]

PROTECTED_REGISTRY = [
    {
        "scope": "live truth contract",
        "paths": "polymeteo_unified.py; project_temperature_truth.py; forecast/project_day_state.py",
        "autonomous_rule": "read/audit only; no behavior change without explicit approval",
        "reason": "changing truth can alter settlement and trading outcomes",
    },
    {
        "scope": "production thresholds",
        "paths": "gates/project_threshold_policy.py; project_hot_market_alerts.py",
        "autonomous_rule": "no threshold retuning",
        "reason": "threshold changes can create false alerts or missed market signals",
    },
    {
        "scope": "Telegram routing",
        "paths": "bot_route_maps.py; telegram_weather_card.py; polymeteo_unified.py",
        "autonomous_rule": "do not change command routing or push behavior",
        "reason": "routing changes affect production bot UX and scheduled messaging",
    },
    {
        "scope": "auto-trading",
        "paths": "project_trading.py; trader/",
        "autonomous_rule": "no new execution path, order placement, or size change",
        "reason": "autonomous trading changes require explicit human review",
    },
    {
        "scope": "settlement truth",
        "paths": "reports/analysis/*settlement*; city settlement contracts",
        "autonomous_rule": "report evidence only; do not promote without gate evidence",
        "reason": "wrong settlement station can make correct weather forecasts lose money",
    },
    {
        "scope": "backfill data",
        "paths": "reports/analysis/*backfill*; archive repair outputs",
        "autonomous_rule": "must stay labeled as backfill/support, never primary truth",
        "reason": "support data cannot silently become settlement evidence",
    },
]


@dataclass(frozen=True)
class Paths:
    base: Path = Path(".")

    @property
    def analysis(self) -> Path:
        return self.base / "reports" / "analysis"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            return [dict(row) for row in csv.DictReader(fh)]
    except Exception:
        return []


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: stringify(row.get(name)) for name in fieldnames})


def stringify(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    text = str(value)
    return text if text else "n/a"


def safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def priority_score(impact: float, confidence: float, effort: float) -> float:
    effort = max(effort, 0.5)
    return round((impact * confidence) / effort, 3)


def revenue_multiplier(revenue_impact: str) -> float:
    return {
        "blocks_trading": 1.35,
        "reduces_edge": 1.0,
        "source_risk": 0.9,
        "card_misread": 1.1,
        "speed_only": 0.65,
        "cleanup": 0.55,
    }.get(str(revenue_impact), 1.0)


def stable_id(parts: Sequence[Any]) -> str:
    raw = "|".join(str(part) for part in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:14]


def make_item(
    *,
    generated_at: str,
    source_artifact: str,
    city_key: str = "network",
    city: str = "Network",
    category: str,
    revenue_impact: str,
    title: str,
    severity: str,
    impact: float,
    confidence: float,
    effort: float,
    owner_role: str,
    status: str,
    next_step: str,
    do_not_touch_scope: str,
    notes: str,
) -> Dict[str, Any]:
    score = round(priority_score(impact, confidence, effort) * revenue_multiplier(revenue_impact), 3)
    item_id = stable_id([source_artifact, city_key, category, title, next_step])
    return {
        "item_id": item_id,
        "generated_at_utc": generated_at,
        "source_artifact": source_artifact,
        "city_key": city_key,
        "city": city,
        "category": category,
        "revenue_impact": revenue_impact,
        "title": title,
        "severity": severity,
        "impact": impact,
        "confidence": confidence,
        "effort": effort,
        "priority_score": score,
        "owner_role": owner_role,
        "status": status,
        "next_step": next_step,
        "do_not_touch_scope": do_not_touch_scope,
        "notes": notes,
    }


def collect_reliability_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "reliability_gate_matrix.csv"
    rows = read_csv(path)
    items: List[Dict[str, Any]] = []
    impact_by_reliability = {
        "TRADING_LOCKED": 5.0,
        "EVIDENCE_STALE": 4.2,
        "SOURCE_DEGRADED": 4.0,
        "DATA_PARTIAL": 2.3,
        "DATA_READY": 0.0,
    }
    severity_by_reliability = {
        "TRADING_LOCKED": "high",
        "EVIDENCE_STALE": "high",
        "SOURCE_DEGRADED": "high",
        "DATA_PARTIAL": "medium",
    }
    for row in rows:
        reliability = str(row.get("reliability") or "")
        if reliability == "DATA_READY":
            continue
        impact = impact_by_reliability.get(reliability, 2.0)
        weakest = row.get("weakest_link") or "unknown weak link"
        trading_ok = row.get("trading_ok") or "no"
        if reliability == "TRADING_LOCKED":
            revenue_impact = "blocks_trading"
        elif reliability == "EVIDENCE_STALE":
            revenue_impact = "reduces_edge"
        else:
            revenue_impact = "source_risk"
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                city_key=row.get("city_key") or "network",
                city=row.get("city") or row.get("city_key") or "Network",
                category="reliability_gate",
                revenue_impact=revenue_impact,
                title=f"{row.get('city') or row.get('city_key')} gate: {reliability}",
                severity=severity_by_reliability.get(reliability, "medium"),
                impact=impact,
                confidence=0.9,
                effort=effort_for_weakest_link(weakest),
                owner_role="Reliability Gatekeeper",
                status="open",
                next_step=row.get("next_action") or "repair weakest link",
                do_not_touch_scope="live truth / settlement truth",
                notes=f"weakest_link={weakest}; trading_ok={trading_ok}",
            )
        )
    return items


def effort_for_weakest_link(weakest: str) -> float:
    text = str(weakest).lower()
    if "settlement" in text or "clob" in text:
        return 3.0
    if "mismatch" in text:
        return 4.0
    if "sample" in text:
        return 3.0
    if "no critical blocker" in text:
        return 2.5
    return 2.0


def collect_source_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "source_preflight_matrix.csv"
    rows = read_csv(path)
    items: List[Dict[str, Any]] = []
    for row in rows:
        status = str(row.get("status") or "")
        if status == "OK":
            continue
        source = row.get("source") or "unknown source"
        notes = str(row.get("notes") or "")
        latest_error = str(row.get("latest_error") or "")
        env_dns_down = status == "DOWN" and is_env_dns_probe(notes, latest_error)
        if status == "PARTIAL":
            impact, effort, severity = 2.0, 2.5, "medium"
        elif status == "TOKEN_MISSING":
            impact, effort, severity = 3.0, 1.0, "high"
        elif env_dns_down:
            impact, effort, severity = 1.6, 1.0, "medium"
        else:
            impact, effort, severity = 4.0, 2.0, "high"
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                category="source_reliability",
                revenue_impact="source_risk",
                title=f"{source}: {status}",
                severity=severity,
                impact=impact,
                confidence=0.85,
                effort=effort,
                owner_role="Data Pipeline Engineer",
                status="open",
                next_step=source_next_step(status, source, notes=notes, latest_error=latest_error),
                do_not_touch_scope="source runtime fallback logic",
                notes=notes or latest_error or "n/a",
            )
        )
    return items


def is_env_dns_probe(notes: str, latest_error: str) -> bool:
    text = f"{notes} {latest_error}".lower()
    if "probe:dns" in text:
        return True
    if "temporary failure in name resolution" in text:
        return True
    if "nodename nor servname provided" in text:
        return True
    if "name or service not known" in text:
        return True
    if "gaierror" in text or "errno 8" in text:
        return True
    return False


def source_next_step(status: str, source: str, *, notes: str = "", latest_error: str = "") -> str:
    if status == "TOKEN_MISSING":
        return f"configure valid token for {source} in local and automation env"
    if status == "PARTIAL":
        return f"decide whether {source} needs deeper integration or can remain report-only"
    if status == "DOWN" and is_env_dns_probe(notes, latest_error):
        return f"re-run {source} preflight on a host with working DNS; if still down, repair or replace"
    return f"repair or replace {source}; keep fallback visible"


def collect_settlement_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "settlement_evidence_freshness_matrix.csv"
    rows = read_csv(path)
    items: List[Dict[str, Any]] = []
    for row in rows:
        status = str(row.get("readiness_gate_status") or "")
        if status == "PASS":
            continue
        city_key = row.get("city_key") or "network"
        city = row.get("city") or city_key
        settlement_sample = safe_int(row.get("settlement_sample_size"))
        clob_sample = safe_int(row.get("clob_sample_size"))
        if city_key == "LFPB":
            title = "Paris Tmin evidence gates incomplete"
            next_step = "collect settlement until >=7/10 and CLOB until >=10/10"
            impact, effort = 5.0, 3.0
            revenue = "blocks_trading"
        elif city_key == "EGLC":
            title = "London settlement mismatch unresolved"
            next_step = "collect WU/EGLC closeouts and resolve mismatch before promotion"
            impact, effort = 5.0, 4.0
            revenue = "blocks_trading"
        elif city_key == "LTFM":
            title = "Istanbul has no settlement sample"
            next_step = "wait for/collect Istanbul settlement markets; do not promote above paper-ready"
            impact, effort = 3.5, 3.0
            revenue = "reduces_edge"
        else:
            title = f"{city} settlement gate pending"
            next_step = row.get("notes") or "continue evidence collection"
            impact, effort = 2.5, 2.5
            revenue = "reduces_edge"
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                city_key=city_key,
                city=city,
                category="settlement_evidence",
                revenue_impact=revenue,
                title=title,
                severity="high" if revenue == "blocks_trading" else "medium",
                impact=impact,
                confidence=0.95,
                effort=effort,
                owner_role="Evidence & Backtest Engineer",
                status="open",
                next_step=next_step,
                do_not_touch_scope="settlement truth",
                notes=f"settlement_sample={settlement_sample}; clob_sample={clob_sample}; status={status}",
            )
        )
    return items


def collect_learning_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "verification_learning_coverage.csv"
    rows = read_csv(path)
    items: List[Dict[str, Any]] = []
    for row in rows:
        status = str(row.get("coverage_status") or "")
        if status == "complete":
            continue
        field = row.get("field") or "unknown_field"
        pct = safe_float(row.get("completeness_pct"), 0.0)
        impact = 3.5 if status == "too_sparse" else 2.3
        effort = 2.0 if "support" in field else 3.0
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                category="learning_coverage",
                revenue_impact="reduces_edge",
                title=f"Learning field `{field}` is {status}",
                severity="high" if status == "too_sparse" else "medium",
                impact=impact,
                confidence=0.9,
                effort=effort,
                owner_role="Evidence & Backtest Engineer",
                status="open",
                next_step=f"persist `{field}` in closeout/verification rows until >=80% non-null",
                do_not_touch_scope="live truth",
                notes=f"completeness={pct}%; impact={row.get('learning_impact')}",
            )
        )
    return items


def collect_clob_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "clob_snapshot_integrity_matrix.csv"
    rows = read_csv(path)
    items: List[Dict[str, Any]] = []
    for row in rows:
        status = str(row.get("integrity_status") or "")
        unique = safe_int(row.get("unique_market_snapshots"))
        city_key = row.get("city_key") or "network"
        city = row.get("city") or city_key
        if status != "PASS":
            title = f"{city} CLOB integrity failing"
            impact, confidence, effort = 5.0, 0.95, 2.0
            next_step = "repair CLOB snapshot counting; bucket rows must not pass gates"
        elif unique < 10 and city_key in {"LFPB", "EGLC", "LTAC"}:
            title = f"{city} CLOB sample below 10"
            impact, confidence, effort = 3.0, 0.9, 2.5
            next_step = "continue market evidence snapshots until unique_market_snapshots >=10"
        else:
            continue
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                city_key=city_key,
                city=city,
                category="market_evidence",
                revenue_impact="reduces_edge",
                title=title,
                severity="high" if status != "PASS" else "medium",
                impact=impact,
                confidence=confidence,
                effort=effort,
                owner_role="Evidence & Backtest Engineer",
                status="open",
                next_step=next_step,
                do_not_touch_scope="auto-trading",
                notes=f"unique_market_snapshots={unique}; bucket_rows={row.get('bucket_rows')}; integrity={status}",
            )
        )
    return items


def collect_missing_artifact_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    expected = [
        ("reports/analysis/system_module_map.md", "System module map missing", "map runtime/cards/evidence/source modules"),
        ("reports/analysis/stale_artifact_audit.csv", "Stale artifact audit missing", "scan reports/data for stale outputs"),
        ("reports/analysis/unfinished_algorithm_audit.md", "Unfinished algorithm audit missing", "scan codebase for TODO/FIXME/NotImplemented markers"),
        ("reports/analysis/runtime_speed_profile.md", "Runtime speed profile missing", "profile slow source/card paths"),
        ("reports/analysis/backtest_freshness_audit.md", "Backtest freshness audit missing", "classify backtests fresh/stale/missing"),
        ("reports/analysis/card_clarity_audit.md", "Card clarity audit missing", "audit city cards for tail-risk wording"),
    ]
    items: List[Dict[str, Any]] = []
    for rel_path, title, next_step in expected:
        path = base / rel_path
        if path.exists() and path.stat().st_size > 0:
            continue
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact="autonomous_product_hardening_night_tz.md",
                category="autonomous_hardening_gap",
                revenue_impact="cleanup",
                title=title,
                severity="medium",
                impact=2.0,
                confidence=0.8,
                effort=2.0,
                owner_role="System Cartographer",
                status="open",
                next_step=next_step,
                do_not_touch_scope="protected production files",
                notes=f"missing_artifact={rel_path}",
            )
        )
    return items


def collect_unfinished_algorithm_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "unfinished_algorithm_audit.csv"
    rows = read_csv(path)
    if not rows:
        return []

    counts: Dict[str, int] = {}
    for row in rows:
        kind = str(row.get("kind") or "").strip() or "unknown"
        counts[kind] = counts.get(kind, 0) + 1

    breakdown = "; ".join(f"{kind}={counts[kind]}" for kind in sorted(counts))
    notes = f"unfinished_algorithm_findings={len(rows)}; {breakdown}"
    return [
        make_item(
            generated_at=generated_at,
            source_artifact=str(path),
            category="unfinished_algorithm",
            revenue_impact="cleanup",
            title="Unfinished algorithm markers found in codebase",
            severity="medium",
            impact=2.2,
            confidence=0.85,
            effort=2.5,
            owner_role="System Cartographer",
            status="open",
            next_step="review top TODO/FIXME/NotImplemented markers; either implement or document as intentional",
            do_not_touch_scope="protected production files",
            notes=notes,
        )
    ]


def collect_guardrails_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "autonomous_hardening_guardrails_check.md"
    if not path.exists():
        return []

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    mismatches = 0
    missing_paths = 0
    mismatch_paths: List[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- Hash mismatches:"):
            mismatches = safe_int(stripped.split(":", 1)[1].strip().strip("`"), 0)
        elif stripped.startswith("- Missing paths now:"):
            missing_paths = safe_int(stripped.split(":", 1)[1].strip().strip("`"), 0)

    if mismatches <= 0 and missing_paths <= 0:
        return []

    # Best-effort parse of mismatch table rows:
    # | Scope | `path` | `baseline_sha256` | `live_sha256` |
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if "Baseline sha256" in stripped or "Live sha256" in stripped:
            continue
        parts = [part.strip() for part in stripped.strip("|").split("|")]
        if len(parts) < 2:
            continue
        candidate = parts[1].strip()
        if candidate.startswith("`") and candidate.endswith("`"):
            value = candidate.strip("`").strip()
            if value and value.lower() != "path":
                mismatch_paths.append(value)

    unique_paths: List[str] = []
    for value in mismatch_paths:
        if value in unique_paths:
            continue
        unique_paths.append(value)

    notes = f"guardrails_check={path}; mismatches={mismatches}; missing_paths={missing_paths}"
    if unique_paths:
        notes += f"; mismatched_files={'; '.join(unique_paths[:12])}"

    return [
        make_item(
            generated_at=generated_at,
            source_artifact=str(path),
            category="guardrails_blocker",
            revenue_impact="blocks_trading",
            title="Guardrails: protected files drift from baseline",
            severity="high",
            impact=5.5,
            confidence=0.95,
            effort=1.0,
            owner_role="Reliability Gatekeeper",
            status="open",
            next_step="revert/stash protected edits OR explicitly refreeze baseline with operator approval, then re-run guardrails",
            do_not_touch_scope="protected production files",
            notes=notes,
        )
    ]


def collect_speed_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "preview_gate_history.csv"
    if not path.exists():
        return []

    size_bytes = path.stat().st_size
    if size_bytes < 20_000_000:
        return []

    size_mb = round(size_bytes / 1_000_000.0, 1)
    notes = (
        f"preview_gate_history.csv_size_mb={size_mb}; "
        "append-only log is huge; dashboards should avoid full re-reads."
    )
    return [
        make_item(
            generated_at=generated_at,
            source_artifact=str(path),
            category="data_pipeline_speed",
            revenue_impact="speed_only",
            title="Preview gate history log too large for dashboards",
            severity="medium",
            impact=2.4,
            confidence=0.85,
            effort=2.0,
            owner_role="Data Pipeline Engineer",
            status="open",
            next_step="add tail-only parsing or nightly rollups for preview gate history; avoid full file re-reads",
            do_not_touch_scope="production thresholds / runtime_preview_gate.py",
            notes=notes,
        )
    ]


def iter_markdown_table_rows(text: str) -> List[List[str]]:
    rows: List[List[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.count("|") < 2:
            continue
        # Skip header separators like: | --- | --- |
        if "---" in stripped and stripped.replace("|", "").strip("- :") == "":
            continue
        parts = [part.strip() for part in stripped.strip("|").split("|")]
        if parts and parts[0].lower() != "city" and parts[0].lower() != "scope":
            rows.append(parts)
    return rows


def collect_card_clarity_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "card_clarity_audit.md"
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []

    rows = iter_markdown_table_rows(text)
    if not rows:
        return []

    items: List[Dict[str, Any]] = []
    for row in rows:
        if len(row) < 6:
            continue
        city = row[0]
        has_temp, has_base, has_next, has_sensor, has_caution = (cell.strip().lower() for cell in row[1:6])
        missing = []
        if has_temp != "yes":
            missing.append("temperature line")
        if has_base != "yes":
            missing.append("base range")
        if has_next != "yes":
            missing.append("next level")
        if has_sensor != "yes":
            missing.append("airport sensor")
        if has_caution != "yes":
            missing.append("caution language")
        if not missing:
            continue

        title = f"{city} card clarity gaps: {', '.join(missing)}"
        impact = 3.0 if "caution language" in missing else 2.2
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                city_key="network",
                city=city,
                category="card_clarity",
                revenue_impact="card_misread",
                title=title,
                severity="high" if "caution language" in missing else "medium",
                impact=impact,
                confidence=0.8,
                effort=1.5,
                owner_role="Product Clarity Designer",
                status="open",
                next_step="tighten narrative guardrails: make base range explicit and label tail-risk as conditional",
                do_not_touch_scope="Telegram routing / telegram_weather_card.py",
                notes="audit-derived heuristic; fix in narrative layer without touching routing/push behavior",
            )
        )
    return items


def collect_runtime_hidden_issue_items(base: Path, generated_at: str) -> List[Dict[str, Any]]:
    path = base / "reports" / "analysis" / "runtime_hidden_source_issues.csv"
    rows = read_csv(path)
    if not rows:
        return []
    items: List[Dict[str, Any]] = []
    for row in rows:
        if str(row.get("hidden_degraded_source") or "").strip().lower() != "true":
            continue
        source = row.get("source") or "unknown"
        title = f"Runtime hidden-degraded source: {source}"
        notes = row.get("operator_visible_warning") or row.get("last_error") or "n/a"
        items.append(
            make_item(
                generated_at=generated_at,
                source_artifact=str(path),
                category="runtime_hidden_source",
                revenue_impact="source_risk",
                title=title,
                severity="high",
                impact=3.4,
                confidence=0.9,
                effort=1.5,
                owner_role="Reliability Gatekeeper",
                status="open",
                next_step="ensure runtime surfaces hidden-degraded sources to operator and rotates stale/disabled surfaces cleanly",
                do_not_touch_scope="live truth contract",
                notes=str(notes),
            )
        )
    return items


def collect_backlog_items(base: Path = Path("."), now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or utc_now()
    generated_at = iso(now)
    items: List[Dict[str, Any]] = []
    collectors = [
        collect_guardrails_items,
        collect_reliability_items,
        collect_source_items,
        collect_settlement_items,
        collect_learning_items,
        collect_clob_items,
        collect_runtime_hidden_issue_items,
        collect_speed_items,
        collect_card_clarity_items,
        collect_unfinished_algorithm_items,
        collect_missing_artifact_items,
    ]
    for collector in collectors:
        items.extend(collector(base, generated_at))
    deduped = dedupe_items(items)
    deduped.sort(key=lambda row: safe_float(row.get("priority_score"), 0.0), reverse=True)
    return deduped


def dedupe_items(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for item in items:
        item_id = str(item.get("item_id"))
        if item_id in seen:
            continue
        seen.add(item_id)
        out.append(item)
    return out


def render_priorities(items: Sequence[Mapping[str, Any]], now: datetime) -> str:
    top = list(items[:5])
    lines = [
        "# Product Priorities Today",
        "",
        f"- Generated at: `{iso(now)}`.",
        "- Source: `project_product_control_layer.py`.",
        "- Rule: fix highest evidence/product risk first; do not touch protected runtime surfaces autonomously.",
        "",
        "## Top Actions",
        "",
    ]
    if not top:
        lines.append("- No open product-control items found. Keep monitoring.")
    for idx, item in enumerate(top[:3], start=1):
        lines.append(
            f"{idx}. **{item.get('title')}** — score `{item.get('priority_score')}`; "
            f"impact `{item.get('revenue_impact')}`; next: {item.get('next_step')}."
        )
    lines.extend(["", "## Full Priority Queue", "", "| Score | Impact | City | Category | Title | Next step |", "| ---: | --- | --- | --- | --- | --- |"])
    for item in top:
        lines.append(
            f"| {item.get('priority_score')} | {item.get('revenue_impact')} | {item.get('city')} | "
            f"{item.get('category')} | {item.get('title')} | {item.get('next_step')} |"
        )
    lines.extend(["", "## Operator Notes", ""])
    lines.append("- `blocks_trading` items outrank cleanup unless confidence is low or effort is extreme.")
    lines.append("- `cleanup` items should wait if Paris/London/Ankara evidence gates need attention.")
    lines.append("- Any item touching protected scopes requires explicit human approval.")
    return "\n".join(lines) + "\n"


def render_do_not_touch_registry(now: datetime) -> str:
    lines = [
        "# Do-Not-Touch Registry",
        "",
        f"- Generated at: `{iso(now)}`.",
        "- Purpose: keep autonomous night work productive without mutating live trading/truth surfaces.",
        "",
        "| Scope | Paths | Autonomous rule | Reason |",
        "| --- | --- | --- | --- |",
    ]
    for row in PROTECTED_REGISTRY:
        lines.append(
            f"| {row['scope']} | `{row['paths']}` | {row['autonomous_rule']} | {row['reason']} |"
        )
    lines.extend(
        [
            "",
            "## Enforcement",
            "",
            "- Product-control backlog may reference these scopes, but autonomous runs must not edit them.",
            "- If a protected file changes unexpectedly, stop and write a guardrail failure report.",
            "- Settlement and backfill reports may be updated as evidence, but not promoted as truth without gate criteria.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_summary(items: Sequence[Mapping[str, Any]], now: datetime) -> str:
    by_impact: Dict[str, int] = {}
    for item in items:
        key = str(item.get("revenue_impact") or "unknown")
        by_impact[key] = by_impact.get(key, 0) + 1
    lines = [
        "# Product Control Layer Summary",
        "",
        f"- Generated at: `{iso(now)}`.",
        f"- Open backlog items: `{len(items)}`.",
        "",
        "| Revenue impact | Count |",
        "| --- | ---: |",
    ]
    for key, count in sorted(by_impact.items(), key=lambda pair: (-pair[1], pair[0])):
        lines.append(f"| `{key}` | {count} |")
    lines.extend(["", "## Highest Priority", ""])
    if items:
        first = items[0]
        lines.append(
            f"- `{first.get('priority_score')}` — {first.get('title')} "
            f"({first.get('city')}); next: {first.get('next_step')}."
        )
    else:
        lines.append("- No open items.")
    return "\n".join(lines) + "\n"


def run_product_control_layer(base: Path = Path("."), now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or utc_now()
    paths = Paths(base)
    items = collect_backlog_items(base, now)
    write_csv(paths.analysis / "product_backlog_queue.csv", items, BACKLOG_FIELDS)
    write_csv(paths.analysis / "do_not_touch_registry.csv", PROTECTED_REGISTRY, ["scope", "paths", "autonomous_rule", "reason"])
    (paths.analysis / "product_priorities_today.md").write_text(render_priorities(items, now), encoding="utf-8")
    (paths.analysis / "do_not_touch_registry.md").write_text(render_do_not_touch_registry(now), encoding="utf-8")
    (paths.analysis / "product_control_layer_summary.md").write_text(render_summary(items, now), encoding="utf-8")
    return {
        "generated_at": iso(now),
        "backlog_items": len(items),
        "top_priority": items[0]["title"] if items else "none",
        "output": str(paths.analysis / "product_backlog_queue.csv"),
    }


def main() -> None:
    import json

    print(json.dumps(run_product_control_layer(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
