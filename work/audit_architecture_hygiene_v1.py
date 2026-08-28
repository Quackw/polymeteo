#!/usr/bin/env python3
"""Read-only cross-host architecture hygiene audit for Polymeteo.

The collector only executes commands that read systemd, cron, process and
filesystem metadata.  It has deliberately no mutation helper and no route to
systemctl start/stop/restart, package managers, trading state or credentials.

The pure :func:`audit_inventory` layer is intentionally independent from SSH
so its safety rules can be regression-tested with small synthetic inventories.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "architecture_hygiene_v1"
SEVERITY_ORDER = {"RED": 0, "YELLOW": 1, "INFO": 2}
WRITE_FLAGS = {
    "--archive-dir",
    "--daily-report",
    "--health",
    "--journal",
    "--journal-dir",
    "--journal-index",
    "--journal-state",
    "--latest",
    "--ledger",
    "--output",
    "--output-csv",
    "--output-dir",
    "--output-json",
    "--output-md",
    "--output-root",
    "--report",
    "--ready-dir",
    "--status",
}
ENTRY_ONLY_MARKERS = (
    "atomic_probability_passport/latest.json",
    "weather_source_authority_audit_v1/latest.json",
    "weather_reprice_selector_v2/latest.json",
    "transition_v2_canary1_observer_v1/cards.jsonl",
)
GENERATION_MARKERS = (
    "generation",
    "snapshot",
    "capture",
    "archive",
    "book_hash",
    "pinned",
)
SECRET_RE = re.compile(
    r"(?i)(token|secret|password|private[_-]?key|api[_-]?key)=([^\s]+)"
)
SECRET_FLAG_RE = re.compile(
    r"(?i)(--?(?:token|secret|password|private[-_]?key|api[-_]?key))\s+([^\s]+)"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def systemd_timestamp_age_seconds(value: str) -> float | None:
    if not value or value == "n/a":
        return None
    try:
        parsed = datetime.strptime(value, "%a %Y-%m-%d %H:%M:%S %Z").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds())


def safe_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def redact(command: str) -> str:
    value = SECRET_RE.sub(lambda match: f"{match.group(1)}=<redacted>", command)
    return SECRET_FLAG_RE.sub(lambda match: f"{match.group(1)} <redacted>", value)


def command_entrypoint(command: str) -> str | None:
    for token in safe_tokens(command):
        if token.endswith((".py", ".sh")):
            return token
    return None


def command_paths(command: str) -> tuple[list[str], list[str]]:
    """Infer read/write paths from conventional CLI flags.

    Explicit systemd ReadOnlyPaths/ReadWritePaths are merged by the live
    collector.  Unknown positional paths are treated as reads, never writes.
    """

    tokens = safe_tokens(command)
    reads: set[str] = set()
    writes: set[str] = set()
    for index, token in enumerate(tokens):
        if not token.startswith("/"):
            continue
        previous = tokens[index - 1] if index else ""
        normalized = token.rstrip(";,}")
        if previous in WRITE_FLAGS:
            writes.add(normalized)
        elif not normalized.endswith((".py", ".sh")):
            reads.add(normalized)
    return sorted(reads), sorted(writes)


def lifecycle_mode(unit: dict[str, Any]) -> str:
    if unit.get("retired"):
        return "RETIRED"
    command = str(unit.get("command") or "")
    key = f"{unit.get('name', '')} {command}".lower()
    if "--closeout-only" in command or unit.get("closeout_only") is True:
        return "CLOSEOUT_ONLY"
    if (
        "shadow" in key
        or "observation_only" in key
        or unit.get("money_capable") is False
    ):
        return "SHADOW_ONLY"
    return "ENTRY_ALLOWED"


def finding(
    severity: str,
    host: str,
    code: str,
    subject: str,
    problem: str,
    evidence: Any,
    consequence: str,
    repair: str,
) -> dict[str, Any]:
    return {
        "severity": severity,
        "host": host,
        "code": code,
        "service_script": subject,
        "problem": problem,
        "evidence": evidence,
        "potential_consequence": consequence,
        "recommended_narrow_repair": repair,
    }


def _dedupe_findings(rows: list[dict[str, Any]], limit: int = 60) -> list[dict[str, Any]]:
    unique: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (
            str(row.get("severity")),
            str(row.get("host")),
            str(row.get("code")),
            str(row.get("service_script")),
        )
        unique.setdefault(key, row)
    ordered = sorted(
        unique.values(),
        key=lambda row: (
            SEVERITY_ORDER.get(str(row.get("severity")), 9),
            str(row.get("host")),
            str(row.get("code")),
            str(row.get("service_script")),
        ),
    )
    compact: list[dict[str, Any]] = []
    grouped_yellow: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in ordered:
        if row.get("severity") == "YELLOW" and row.get("code") == "MUTABLE_LATEST_CHAIN":
            grouped_yellow[(str(row.get("host")), str(row.get("code")))].append(row)
        else:
            compact.append(row)
    for (host, code), group in grouped_yellow.items():
        if len(group) <= 5:
            compact.extend(group)
            continue
        sample = [
            {
                "service_script": row["service_script"],
                "latest_inputs": row["evidence"].get("latest_inputs", []),
            }
            for row in group[:8]
        ]
        compact.append(
            finding(
                "YELLOW",
                host,
                code,
                f"{len(group)} services",
                "Multiple services read mutable latest.json inputs without visible pinning.",
                {"examples": sample, "total_services": len(group)},
                group[0]["potential_consequence"],
                group[0]["recommended_narrow_repair"],
            )
        )
    return sorted(
        compact,
        key=lambda row: (
            SEVERITY_ORDER.get(str(row.get("severity")), 9),
            str(row.get("host")),
            str(row.get("code")),
            str(row.get("service_script")),
        ),
    )[:limit]


def audit_inventory(inventory: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    dependency_map: list[dict[str, Any]] = []
    hosts = inventory.get("hosts") if isinstance(inventory, dict) else None
    if not isinstance(hosts, list):
        raise ValueError("inventory must contain hosts[]")

    for host_row in hosts:
        if not isinstance(host_row, dict):
            continue
        host = str(host_row.get("host") or "unknown")
        identity = str(host_row.get("runtime_identity_status") or "NO_EVIDENCE")
        if identity == "MISMATCH" or identity == "BROKEN":
            findings.append(
                finding(
                    "RED",
                    host,
                    "RUNTIME_IDENTITY_MISMATCH",
                    str(host_row.get("active_code_root") or host),
                    "Active runtime identity does not match its canonical manifest.",
                    {"status": identity},
                    "The running code may differ from reviewed Git/runtime code.",
                    "Stop at evidence collection; resolve the exact canonical version before deployment.",
                )
            )
        elif identity != "PROVEN":
            findings.append(
                finding(
                    "YELLOW",
                    host,
                    "RUNTIME_IDENTITY_UNPROVEN",
                    str(host_row.get("active_code_root") or host),
                    "Runtime identity is not proven on this host.",
                    {"status": identity},
                    "A stale or modified code root could be mistaken for canonical runtime.",
                    "Add a host-specific immutable identity manifest and verify it read-only.",
                )
            )
        if host_row.get("active_code_root_valid") is False:
            findings.append(
                finding(
                    "RED",
                    host,
                    "STALE_ACTIVE_CODE_ROOT",
                    str(host_row.get("active_code_root") or host),
                    "Active code root is outside the configured canonical target.",
                    {
                        "active": host_row.get("active_code_root"),
                        "expected": host_row.get("expected_code_root"),
                    },
                    "Services can execute stale code even while Git appears clean.",
                    "Resolve the intended immutable release and update only the canonical symlink.",
                )
            )

        units = [row for row in host_row.get("units", []) if isinstance(row, dict)]
        crons = [row for row in host_row.get("cron", []) if isinstance(row, dict)]
        writer_index: dict[str, set[str]] = defaultdict(set)
        entrypoint_schedulers: dict[str, list[tuple[str, set[str], str]]] = defaultdict(list)

        for unit in units:
            name = str(unit.get("name") or "unknown.service")
            active = bool(unit.get("active"))
            mode = str(unit.get("lifecycle_mode") or lifecycle_mode(unit))
            reads = sorted({str(value) for value in unit.get("reads", []) if value})
            writes = sorted({str(value) for value in unit.get("writes", []) if value})
            starts = sorted({str(value) for value in unit.get("starts", []) if value})
            depends = sorted({str(value) for value in unit.get("depends_on", []) if value})
            dependency_map.append(
                {
                    "host": host,
                    "service_script": name,
                    "entrypoint": unit.get("entrypoint"),
                    "lifecycle_mode": mode,
                    "reads": reads,
                    "writes": writes,
                    "writable_scopes": sorted(
                        {str(value) for value in unit.get("writable_scopes", []) if value}
                    ),
                    "starts": starts,
                    "depends_on": depends,
                }
            )
            if not active:
                continue
            if unit.get("retired"):
                findings.append(
                    finding(
                        "RED",
                        host,
                        "RETIRED_REACTIVATED",
                        name,
                        "A retired unit is active again.",
                        {"fragment_path": unit.get("fragment_path")},
                        "A superseded writer or strategy can resume mutating runtime state.",
                        "Disable only after confirming the retired manifest and current owner.",
                    )
                )
            if unit.get("canonical") is False:
                findings.append(
                    finding(
                        "RED",
                        host,
                        "NONCANONICAL_ACTIVE_ENTRYPOINT",
                        name,
                        "Active unit executes a noncanonical entrypoint.",
                        {"entrypoint": unit.get("entrypoint")},
                        "Reviewed Git identity no longer proves the running process.",
                        "Register the exact entrypoint or move the unit to the canonical release.",
                    )
                )
            for target in writes:
                writer_index[target].add(name)
            entrypoint = str(unit.get("entrypoint") or "")
            if entrypoint:
                entrypoint_schedulers[entrypoint].append(
                    (name, set(writes), str(unit.get("command") or ""))
                )

            generation_status = str(unit.get("generation_contract_status") or "UNKNOWN")
            if generation_status == "MISMATCH":
                findings.append(
                    finding(
                        "RED",
                        host,
                        "GENERATION_CONTRACT_MISMATCH",
                        name,
                        "Inputs from different generations are combined.",
                        {"reads": reads, "status": generation_status},
                        "A card or state row can be causally false.",
                        "Fail closed on the exact generation identity and retain the mismatch receipt.",
                    )
                )
            latest_reads = [path for path in reads if path.endswith("latest.json")]
            has_pinned = bool(unit.get("pinned_inputs")) or any(
                marker in str(unit.get("command") or "").lower()
                for marker in GENERATION_MARKERS
            )
            if len(latest_reads) >= 2 and not has_pinned:
                findings.append(
                    finding(
                        "YELLOW",
                        host,
                        "MUTABLE_LATEST_CHAIN",
                        name,
                        "Service reads multiple mutable latest.json inputs without visible pinning.",
                        {"latest_inputs": latest_reads},
                        "Inputs can change between reads and silently mix generations.",
                        "Add an immutable input manifest or generation equality guard.",
                    )
                )

            if mode == "CLOSEOUT_ONLY":
                command = str(unit.get("command") or "")
                if "--closeout-only" not in command and not unit.get("closeout_guard_proven"):
                    findings.append(
                        finding(
                            "RED",
                            host,
                            "CLOSEOUT_ENTRY_CAPABLE",
                            name,
                            "Closeout-only service has no explicit fail-closed entry guard.",
                            {"command": redact(command)},
                            "A maintenance cycle could create a new position.",
                            "Require an explicit closeout-only flag and a tested zero-entry invariant.",
                        )
                    )
                if unit.get("entry_capable") is True:
                    findings.append(
                        finding(
                            "RED",
                            host,
                            "CLOSEOUT_ENTRY_CAPABLE",
                            name,
                            "Closeout-only service is still marked entry-capable.",
                            {"entry_capable": True},
                            "A supposedly frozen contour can open new paper positions.",
                            "Separate entry and closeout code paths and prove trading mutations remain zero.",
                        )
                    )
                hard_dependencies = [
                    path
                    for path in unit.get("hard_conditions", [])
                    if any(marker in str(path) for marker in ENTRY_ONLY_MARKERS)
                ]
                if hard_dependencies:
                    findings.append(
                        finding(
                            "RED",
                            host,
                            "CLOSEOUT_ENTRY_DEPENDENCY",
                            name,
                            "Closeout-only service has an entry-only hard dependency.",
                            {"hard_dependencies": hard_dependencies},
                            "Closeout can stop when a new-entry snapshot is absent or stale.",
                            "Remove only the proven entry-only Condition/Requires edge; keep diagnostics optional.",
                        )
                    )

        for cron in crons:
            if not cron.get("active", True):
                continue
            name = str(cron.get("id") or "cron")
            reads = sorted({str(value) for value in cron.get("reads", []) if value})
            writes = {str(value) for value in cron.get("writes", []) if value}
            dependency_map.append(
                {
                    "host": host,
                    "service_script": name,
                    "entrypoint": cron.get("entrypoint"),
                    "lifecycle_mode": "SHADOW_ONLY",
                    "reads": reads,
                    "writes": sorted(writes),
                    "starts": [],
                    "depends_on": [],
                    "scheduler": "cron",
                    "registration": cron.get("registration"),
                }
            )
            for target in writes:
                writer_index[target].add(name)
            entrypoint = str(cron.get("entrypoint") or command_entrypoint(str(cron.get("command") or "")) or "")
            if entrypoint:
                entrypoint_schedulers[entrypoint].append(
                    (name, writes, str(cron.get("command") or ""))
                )
            if cron.get("canonical") is False:
                findings.append(
                    finding(
                        "YELLOW",
                        host,
                        "CRON_OUTSIDE_TOPOLOGY",
                        name,
                        "Active cron entry is outside the canonical topology.",
                        {"command": redact(str(cron.get("command") or ""))},
                        "The job can become an invisible reader or writer.",
                        "Register it in canonical topology or retire it after an ownership audit.",
                    )
                )
        if crons and all(cron.get("canonical") is True for cron in crons):
            findings.append(
                finding(
                    "INFO",
                    host,
                    "CANONICAL_CRON_TOPOLOGY",
                    f"{len(crons)} cron jobs",
                    "All active root-cron jobs match the canonical host manifest.",
                    {"registrations": sorted(str(row.get("registration")) for row in crons)},
                    "Registered cron remains visible to architecture ownership checks.",
                    "No repair; continue manifest verification.",
                )
            )

        for target, owners in sorted(writer_index.items()):
            if len(owners) > 1:
                findings.append(
                    finding(
                        "RED",
                        host,
                        "SHARED_WRITER",
                        target,
                        "Multiple active schedulers write the same target.",
                        {"writers": sorted(owners)},
                        "State can be overwritten, interleaved or rolled back.",
                        "Choose one canonical writer and make all other consumers read-only.",
                    )
                )
        for entrypoint, schedulers in sorted(entrypoint_schedulers.items()):
            if len(schedulers) <= 1:
                continue
            names = sorted(name for name, _, _ in schedulers)
            shared = set.intersection(*(targets for _, targets, _ in schedulers)) if schedulers else set()
            commands = [command for _, _, command in schedulers]
            exact_duplicate = len(set(commands)) < len(commands)
            if not shared and not exact_duplicate:
                continue
            severity = "RED" if shared else "YELLOW"
            findings.append(
                finding(
                    severity,
                    host,
                    "DUPLICATE_SCHEDULER",
                    entrypoint,
                    "The same entrypoint is scheduled more than once.",
                    {"schedulers": names, "shared_targets": sorted(shared)},
                    "Concurrent copies can duplicate work or race on state.",
                    "Retain one canonical scheduler after proving which invocation owns the outputs.",
                )
            )

        large_files = [row for row in host_row.get("files", []) if isinstance(row, dict)]
        risky_large = [
            row
            for row in large_files
            if int(row.get("size_bytes") or 0) >= 256 * 1024 * 1024
            and str(row.get("path") or "").endswith((".jsonl", ".csv", ".log"))
            and not any(
                marker in str(row.get("path") or "")
                for marker in ("/archive/", "/offhost_backups/", "/quarantine/", "/backups/")
            )
        ]
        if risky_large:
            findings.append(
                finding(
                    "YELLOW",
                    host,
                    "LARGE_GROWING_ARTIFACTS",
                    f"{len(risky_large)} files",
                    "Large JSONL/CSV/log artifacts can grow without a bounded retention contract.",
                    {
                        "largest": sorted(
                            [
                                {"path": row.get("path"), "size_bytes": row.get("size_bytes")}
                                for row in risky_large
                            ],
                            key=lambda row: int(row.get("size_bytes") or 0),
                            reverse=True,
                        )[:8]
                    },
                    "Disk pressure and repeated full scans can delay causal services.",
                    "Add sealing/rotation per artifact; never delete active journals in place.",
                )
            )
        reread = [
            row
            for row in large_files
            if int(row.get("size_bytes") or 0) >= 100 * 1024 * 1024
            and row.get("full_readers")
        ]
        if reread:
            findings.append(
                finding(
                    "YELLOW",
                    host,
                    "LARGE_FILE_FULL_REREAD",
                    f"{len(reread)} files",
                    "Large artifacts have readers that appear to rescan the whole file.",
                    {"files": reread[:8]},
                    "CPU/I/O bursts collide with source-to-card delivery.",
                    "Use an offset/index or compact projection while retaining the immutable journal.",
                )
            )

        stale_releases = [
            row
            for row in host_row.get("releases", [])
            if isinstance(row, dict) and not row.get("active") and float(row.get("age_days") or 0) >= 7
        ]
        if stale_releases:
            findings.append(
                finding(
                    "YELLOW",
                    host,
                    "STALE_RELEASE_ROOTS",
                    f"{len(stale_releases)} releases",
                    "Old inactive code roots remain on disk.",
                    {"examples": stale_releases[:8]},
                    "Operators or scripts can accidentally select stale code; disk is also consumed.",
                    "Quarantine first, prove no process/symlink/manifest references, then remove separately.",
                )
            )

        timer_events = [row for row in host_row.get("timer_events", []) if isinstance(row, dict)]
        for event in timer_events:
            timer_name = str(event.get("unit") or "timer")
            dependency_map.append(
                {
                    "host": host,
                    "service_script": timer_name,
                    "entrypoint": None,
                    "lifecycle_mode": "RETIRED" if event.get("retired") else "SHADOW_ONLY",
                    "reads": [],
                    "writes": [],
                    "writable_scopes": [],
                    "starts": [str(event.get("activates"))] if event.get("activates") else [],
                    "depends_on": [],
                    "scheduler": "systemd_timer",
                }
            )
            if event.get("retired"):
                findings.append(
                    finding(
                        "RED",
                        host,
                        "RETIRED_REACTIVATED",
                        timer_name,
                        "A retired timer is active again.",
                        {"activates": event.get("activates")},
                        "A superseded contour can resume work or mutate state.",
                        "Confirm the retired manifest and disable only in a separate repair.",
                    )
                )
        buckets: dict[int, list[str]] = defaultdict(list)
        for event in timer_events:
            next_epoch = float(event.get("next_epoch") or 0)
            if next_epoch > 0:
                buckets[int(next_epoch // 30)].append(str(event.get("unit") or "timer"))
        collisions = [sorted(names) for names in buckets.values() if len(names) >= 5]
        if collisions:
            findings.append(
                finding(
                    "YELLOW",
                    host,
                    "TIMER_COLLISION",
                    f"{len(collisions)} windows",
                    "Five or more timers are scheduled inside the same 30-second window.",
                    {"largest_windows": sorted(collisions, key=len, reverse=True)[:5]},
                    "Background observers can saturate CPU exactly when a causal event arrives.",
                    "Stagger only proven heavy observers; preserve causal source schedules.",
                )
            )

    findings = _dedupe_findings(findings)
    counts = {severity: sum(row["severity"] == severity for row in findings) for severity in SEVERITY_ORDER}
    overall = "RED" if counts["RED"] else "YELLOW" if counts["YELLOW"] else "INFO"
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": utc_now(),
        "overall_severity": overall,
        "summary": {
            "hosts_checked": len(hosts),
            "findings": len(findings),
            "severity_counts": counts,
            "dependency_nodes": len(dependency_map),
        },
        "findings": findings,
        "dependency_map": dependency_map,
        "known_detection_limits": [
            "Static path inference cannot prove semantic correctness inside arbitrary Python code.",
            "A generation mismatch is RED only when runtime evidence explicitly reports MISMATCH; unpinned mutable latest is YELLOW.",
            "External API latency, data correctness and profitable edge require separate causal evidence.",
            "A closeout guard can be proven structurally and by tests, but this scanner does not execute a trading mutation canary.",
        ],
        "safety": {
            "read_only": True,
            "systemd_mutations": 0,
            "filesystem_mutations_on_hosts": 0,
            "trading_mutations": 0,
            "live_changed": False,
            "orders_sent": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def parse_show_blocks(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in text.splitlines() + [""]:
        if not line.strip():
            if current:
                rows.append(current)
                current = {}
            continue
        key, separator, value = line.partition("=")
        if separator:
            current[key] = value
    return rows


def extract_exec_argv(exec_start: str) -> str:
    match = re.search(r"argv\[\]=(.+?)\s;\signore_errors=", exec_start)
    return match.group(1).strip() if match else exec_start.strip()


def ssh_text(target: str, command: str, timeout: int = 45) -> str:
    completed = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", target, command],
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"read-only SSH command failed for {target}: exit {completed.returncode}")
    return completed.stdout


def load_retired(project_root: Path) -> set[str]:
    path = project_root / "config/runtime_retired_units_manifest.json"
    if not path.exists():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    result: set[str] = set()
    for row in payload.get("entries", []):
        if isinstance(row, dict):
            result.update(str(row.get(key)) for key in ("service", "timer") if row.get(key))
    return result


def load_cron_manifest(project_root: Path, host_id: str) -> dict[str, Any] | None:
    path = project_root / "config" / f"{host_id}_root_crontab_manifest_v1.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else None


def cron_registration(schedule: str, command: str, manifest: dict[str, Any] | None) -> str | None:
    if not manifest:
        return None
    for job in manifest.get("jobs") or []:
        if not isinstance(job, dict):
            continue
        if schedule == str(job.get("schedule") or "") and str(job.get("command_contains") or "") in command:
            return str(job.get("id") or "registered")
    return None


def local_hard_conditions(project_root: Path, service: str) -> list[str]:
    paths = [project_root / "deploy/systemd" / service]
    paths.extend(sorted((project_root / "deploy/systemd" / f"{service}.d").glob("*.conf")))
    values: list[str] = []
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith(("ConditionPathExists=", "AssertPathExists=")):
                values.append(stripped.split("=", 1)[1].lstrip("!"))
    return sorted(set(values))


def remote_hard_condition_map(ssh_target: str, services: list[str]) -> dict[str, list[str]]:
    if not services:
        return {}
    commands: list[str] = []
    for service in services:
        commands.append(f"printf '__UNIT__={service}\\n'")
        commands.append(f"systemctl cat {shlex.quote(service)} --no-pager || true")
    try:
        text = ssh_text(ssh_target, "; ".join(commands), timeout=90)
    except RuntimeError:
        return {}
    result: dict[str, list[str]] = defaultdict(list)
    current = ""
    for line in text.splitlines():
        if line.startswith("__UNIT__="):
            current = line.split("=", 1)[1]
            continue
        stripped = line.strip()
        if current and stripped.startswith(("ConditionPathExists=", "AssertPathExists=")):
            result[current].append(stripped.split("=", 1)[1].lstrip("!"))
    return {key: sorted(set(values)) for key, values in result.items()}


def canonical_entrypoint(entrypoint: str | None, aliases: list[str]) -> bool:
    if not entrypoint:
        return True
    if entrypoint.startswith(("/usr/", "/bin/", "/sbin/")):
        return True
    return any(entrypoint == alias or entrypoint.startswith(alias.rstrip("/") + "/") for alias in aliases)


def collect_live_host(
    host_id: str,
    config: dict[str, Any],
    project_root: Path,
) -> dict[str, Any]:
    ssh_target = f"{config.get('ssh_user', 'root')}@{config['ssh_host']}"
    configured_root = str(config["active_code_path"])
    active_root = ssh_text(ssh_target, f"readlink -f {shlex.quote(configured_root)}").strip()
    aliases = [configured_root, active_root, str(config.get("runtime_path") or "")]
    if host_id == "server174":
        aliases.extend(["/srv/weather-compute", "/opt/polymeteo_releases/current"])

    unit_rows = json.loads(
        ssh_text(ssh_target, "systemctl list-unit-files --type=service --output=json --no-pager")
    )
    names = sorted(
        str(row.get("unit_file") or row.get("unit"))
        for row in unit_rows
        if isinstance(row, dict)
        and str(row.get("unit_file") or row.get("unit") or "").startswith(("weather-", "polymeteo-"))
        and "@." not in str(row.get("unit_file") or row.get("unit") or "")
    )
    properties = (
        "Id ActiveState UnitFileState FragmentPath ExecStart After Requires Wants "
        "Triggers ReadOnlyPaths ReadWritePaths WorkingDirectory ExecMainStartTimestamp"
    )
    show = ssh_text(
        ssh_target,
        "systemctl show " + " ".join(shlex.quote(name) for name in names) + " "
        + " ".join(f"-p {name}" for name in properties.split()) + " --no-pager",
        timeout=90,
    )
    timer_payload = json.loads(
        ssh_text(ssh_target, "systemctl list-timers --all --output=json --no-pager")
    )
    scheduled_services = {
        str(row.get("activates") or "")
        for row in timer_payload
        if isinstance(row, dict)
        and str(row.get("unit") or "").startswith(("weather-", "polymeteo-"))
    }
    topology_by_service: dict[str, dict[str, Any]] = {}
    identity_status = "NO_EVIDENCE"
    if host_id == "server68":
        topology_path = f"{configured_root}/outputs/runtime_topology_audit/latest.json"
        identity_path = f"{configured_root}/outputs/runtime_code_identity/latest.json"
        try:
            topology = json.loads(ssh_text(ssh_target, f"cat {shlex.quote(topology_path)}"))
            topology_by_service = {
                str(row.get("service")): row
                for row in topology.get("units", [])
                if isinstance(row, dict)
            }
        except (RuntimeError, json.JSONDecodeError):
            topology_by_service = {}
        try:
            identity = json.loads(ssh_text(ssh_target, f"cat {shlex.quote(identity_path)}"))
            identity_status = str(identity.get("status") or "NO_EVIDENCE")
        except (RuntimeError, json.JSONDecodeError):
            identity_status = "NO_EVIDENCE"

    show_rows = parse_show_blocks(show)
    retired = load_retired(project_root)
    closeout_services = [
        str(row.get("Id") or "")
        for row in show_rows
        if "--closeout-only" in extract_exec_argv(row.get("ExecStart") or "")
    ]
    hard_condition_map = remote_hard_condition_map(ssh_target, closeout_services)
    units: list[dict[str, Any]] = []
    for row in show_rows:
        name = row.get("Id") or ""
        command = extract_exec_argv(row.get("ExecStart") or "")
        inferred_reads, inferred_writes = command_paths(command)
        topology_row = topology_by_service.get(name, {})
        reads = {
            value.lstrip("-+")
            for value in shlex.split(row.get("ReadOnlyPaths") or "")
        } | set(inferred_reads)
        writable_scopes = {
            value.lstrip("-+")
            for value in shlex.split(row.get("ReadWritePaths") or "")
        }
        writes = (
            set(topology_row.get("write_targets") or [])
            if topology_row
            else set(inferred_writes)
        )
        entrypoint = command_entrypoint(command)
        working_directory = row.get("WorkingDirectory") or ""
        if entrypoint and not entrypoint.startswith("/") and working_directory:
            entrypoint = str(Path(working_directory) / entrypoint)
        dependencies = set()
        for key in ("After", "Requires", "Wants"):
            dependencies.update(
                value
                for value in (row.get(key) or "").split()
                if value.startswith(("weather-", "polymeteo-"))
            )
        starts: list[str] = []
        tokens = safe_tokens(command)
        for index, token in enumerate(tokens[:-1]):
            if token in {"start", "try-restart"} and "systemctl" in " ".join(tokens[: index + 1]):
                starts.append(tokens[index + 1])
        mode_probe = lifecycle_mode(
            {
                "name": name,
                "command": command,
                "retired": name in retired,
                "money_capable": topology_row.get("money_capable"),
            }
        )
        hard_conditions = hard_condition_map.get(name, local_hard_conditions(project_root, name))
        last_start_age = systemd_timestamp_age_seconds(row.get("ExecMainStartTimestamp") or "")
        active_reasons = []
        if row.get("ActiveState") in {"active", "activating", "reloading"}:
            active_reasons.append("currently_active")
        if name in scheduled_services:
            active_reasons.append("scheduled_by_active_timer")
        if last_start_age is not None and last_start_age <= 86400:
            active_reasons.append("executed_within_24h")
        unit = {
            "name": name,
            "active": bool(active_reasons),
            "active_reasons": active_reasons,
            "last_start_age_seconds": round(last_start_age, 3) if last_start_age is not None else None,
            "enabled": row.get("UnitFileState") in {"enabled", "static", "indirect", "generated"},
            "fragment_path": row.get("FragmentPath"),
            "command": redact(command),
            "entrypoint": entrypoint,
            "reads": sorted(reads),
            "full_read_paths": sorted(inferred_reads),
            "writes": sorted(writes),
            "writable_scopes": sorted(writable_scopes),
            "starts": sorted(set(starts)),
            "depends_on": sorted(dependencies),
            "hard_conditions": hard_conditions,
            "retired": name in retired,
            "canonical": canonical_entrypoint(entrypoint, aliases),
            "money_capable": topology_row.get("money_capable"),
            "generation_contract_status": "UNKNOWN",
        }
        unit["lifecycle_mode"] = lifecycle_mode(unit)
        unit["entry_capable"] = bool(
            unit["lifecycle_mode"] == "ENTRY_ALLOWED"
            and topology_row.get("money_capable") is True
        )
        units.append(unit)

    cron_text = ssh_text(ssh_target, "crontab -l 2>/dev/null || true")
    cron_manifest = load_cron_manifest(project_root, host_id)
    cron: list[dict[str, Any]] = []
    for index, raw in enumerate(cron_text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.count(" ") < 5:
            continue
        parts = line.split(None, 5)
        schedule = " ".join(parts[:5]) if len(parts) == 6 else ""
        command = parts[5] if len(parts) == 6 else ""
        reads, writes = command_paths(command)
        entrypoint = command_entrypoint(command)
        working_match = re.search(r"(?:^|\s)cd\s+([^\s;&]+)", command)
        working_directory = working_match.group(1) if working_match else ""
        if entrypoint and not entrypoint.startswith("/") and working_directory:
            entrypoint = str(Path(working_directory) / entrypoint)
        registration = cron_registration(schedule, command, cron_manifest)
        cron.append(
            {
                "id": f"root-cron:{index}",
                "active": True,
                "command": redact(command),
                "schedule": schedule,
                "entrypoint": entrypoint,
                "reads": reads,
                "writes": writes,
                "canonical": bool(registration) and canonical_entrypoint(entrypoint, aliases),
                "registration": registration,
            }
        )

    timer_events = [
        {
            "unit": row.get("unit"),
            "activates": row.get("activates"),
            "next_epoch": float(row.get("next") or 0) / 1_000_000,
            "retired": str(row.get("unit") or "") in retired,
        }
        for row in timer_payload
        if isinstance(row, dict) and str(row.get("unit") or "").startswith(("weather-", "polymeteo-"))
    ]

    roots = [str(config.get("runtime_path") or ""), *[str(value) for value in config.get("shared_state_paths", [])]]
    find_roots = " ".join(shlex.quote(root) for root in roots if root)
    large_output = ssh_text(
        ssh_target,
        f"find {find_roots} -xdev -type f -size +100M -printf '%s\\t%p\\n' 2>/dev/null | sort -nr | head -40",
        timeout=90,
    )
    files_by_path: dict[str, dict[str, Any]] = {}
    for line in large_output.splitlines():
        size, separator, path = line.partition("\t")
        if separator and size.isdigit():
            readers = [
                unit["name"]
                for unit in units
                if path in unit.get("full_read_paths", [])
            ]
            files_by_path[path] = {
                "path": path,
                "size_bytes": int(size),
                "full_readers": readers,
            }
    files = sorted(files_by_path.values(), key=lambda row: int(row["size_bytes"]), reverse=True)

    release_parent = str(config.get("active_code_parent") or "")
    releases: list[dict[str, Any]] = []
    if release_parent:
        release_text = ssh_text(
            ssh_target,
            f"find {shlex.quote(release_parent)} -mindepth 1 -maxdepth 1 -type d -printf '%T@\\t%p\\n' 2>/dev/null | sort -n",
        )
        now = time.time()
        for line in release_text.splitlines():
            timestamp, separator, path = line.partition("\t")
            try:
                age_days = max(0.0, (now - float(timestamp)) / 86400)
            except ValueError:
                continue
            releases.append({"path": path, "age_days": round(age_days, 2), "active": path == active_root})

    expected_parent = str(config.get("active_code_parent") or "")
    active_valid = bool(active_root) and (
        active_root == configured_root
        or active_root.startswith(expected_parent.rstrip("/") + "/")
    )
    return {
        "host": host_id,
        "ssh_host": config.get("ssh_host"),
        "active_code_root": active_root,
        "expected_code_root": configured_root,
        "active_code_root_valid": active_valid,
        "runtime_identity_status": identity_status,
        "units": units,
        "cron": cron,
        "timer_events": timer_events,
        "files": files,
        "releases": releases,
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Polymeteo Architecture Hygiene V1",
        "",
        f"Overall: **{report['overall_severity']}**",
        "",
        f"Hosts: {summary['hosts_checked']} · RED: {summary['severity_counts']['RED']} · "
        f"YELLOW: {summary['severity_counts']['YELLOW']} · INFO: {summary['severity_counts']['INFO']}",
        "",
        "| Severity | Host | Service/script | Problem | Evidence | Consequence | Narrow repair |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in report["findings"]:
        evidence = json.dumps(row["evidence"], ensure_ascii=False, sort_keys=True)
        values = [
            row["severity"],
            row["host"],
            row["service_script"],
            row["problem"],
            evidence,
            row["potential_consequence"],
            row["recommended_narrow_repair"],
        ]
        lines.append("| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in values) + " |")
    if not report["findings"]:
        lines.append("| INFO | all | — | No prioritized hygiene findings | {} | — | Continue observation |")
    lines.extend(["", "## Detection limits", ""])
    lines.extend(f"- {value}" for value in report["known_detection_limits"])
    return "\n".join(lines) + "\n"


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--runtime-hosts", type=Path)
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--collect-live", action="store_true")
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--output-md", type=Path)
    args = parser.parse_args()
    project_root = args.project_root.resolve()
    if args.collect_live == bool(args.inventory):
        raise SystemExit("choose exactly one of --collect-live or --inventory")
    if args.collect_live:
        hosts_path = args.runtime_hosts or project_root / "config/runtime_hosts.json"
        config = json.loads(hosts_path.read_text(encoding="utf-8"))
        targets = config.get("targets") or {}
        inventory = {
            "schema_version": "architecture_hygiene_inventory_v1",
            "collected_at_utc": utc_now(),
            "hosts": [
                collect_live_host(host_id, target, project_root)
                for host_id, target in sorted(targets.items())
                if host_id in {"server68", "server174"}
            ],
        }
    else:
        inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    report = audit_inventory(inventory)
    output_json = args.output_json or project_root / "outputs/architecture_hygiene_v1/latest.json"
    output_md = args.output_md or project_root / "outputs/architecture_hygiene_v1/latest.md"
    atomic_write(output_json, json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_write(output_md, render_markdown(report))
    print(json.dumps({"overall_severity": report["overall_severity"], **report["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
