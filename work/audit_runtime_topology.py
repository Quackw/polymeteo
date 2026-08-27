#!/usr/bin/env python3
"""Read-only audit of Polymeteo runtime services and state writers.

The audit deliberately fails open questions as NO_EVIDENCE.  It never starts,
stops or reloads a unit and has no route to Telegram, orders, risk or live
trading.  Its purpose is to make the ownership of every active paper/shadow
artifact explicit before any runtime consolidation is attempted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROLE_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ARCHIVE", ("journal-archive", "archive-")),
    (
        "ACCOUNTANT",
        ("accounting", "account-", "ledger", "settlement", "reconciliation", "closeout"),
    ),
    (
        "EXECUTOR",
        (
            "degree-transition-prospective",
            "degree-transition-v10-forward",
            "post-peak-upper-no-v11-forward",
            "airport-degree-transition-shadow-v1",
            "weatherbuck-early-paper",
            "flip-paper-shadow",
            "portfolio-execution-shadow",
            "one-active-degree-city-shadow",
            "next-degree-limit-entry-shadow",
            "wu-exact-reentry-shadow",
            "weatherbuck-v2",
        ),
    ),
    (
        "SOURCE",
        (
            "ladder-books",
            "official-sources",
            "wu-fast-current",
            "wu-intraday-station-observations",
            "source-shadow",
            "source-provenance",
            "context-shadow",
            "context-pull",
            "executor-state-pull",
            "compute-sync",
            "compute-",
            "enrichment-shadow",
            "official-source-bench",
            "noaa-wrh",
        ),
    ),
    (
        "OBSERVER",
        (
            "weather-hunt",
            "shadow",
            "radar",
            "research",
            "lab",
            "reprice-selector",
            "board",
            "audit",
            "comparison",
            "forward-score",
            "station-max-jump-forward-cohort",
            "station-jump-transition-lifecycle",
            "candidate",
            "passport",
            "health",
            "arbiter",
            "observer",
            "weatherbuck",
            "calibration",
            "confirmed-heating",
            "confirmed-transition",
            "confirmed-rotation",
            "market-lag-receiver",
            "adaptive-minimum-receiver",
            "opportunity-lifecycle",
            "product-read-model",
            "cloudflare-status",
            "economic-dedup",
            "transition-evidence",
            "natural-paper-bridge",
            "natural-paper-lifecycle",
            "operator-digest",
            "deadman",
            "causal-transaction-orchestrator",
            "exact-bucket-boundary-remaining-heat",
            "fast-causal-heating",
            "generic-invalidated-target-reopen",
            "hko-transition-replacement",
            "weather-first-adaptive-bridge",
            "city-dna-forward-triplet",
            "paper-exposure-conflict-gate",
            "single-owner-replacement",
            "single-owner-lifecycle",
            "edge-receipt",
            "post-peak-upper-no-timing-price",
            "source-lead-causal-model",
            "polymeteo-stabilization-freeze",
        ),
    ),
)

WRITE_FLAGS = {
    "--archive-dir",
    "--census-manifest",
    "--census-signals",
    "--export",
    "--health",
    "--journal",
    "--journal-dir",
    "--journal-index",
    "--journal-state",
    "--ledger",
    "--output",
    "--output-csv",
    "--output-json",
    "--output-md",
    "--output-root",
    "--out-dir",
    "--report",
    "--state",
    "--status",
}

MONEY_MARKERS = re.compile(
    r"active_positions|closed_positions|single_monetary|new.position.mode|"
    r"paper_position|position_pnl|realized_pnl",
    re.IGNORECASE,
)
LIVE_TRUE = re.compile(
    r"(?:LIVE_TRADING|AUTO_BOT|TELEGRAM_(?:OUTBOUND|LISTENER)|NOTIFY_TELEGRAM)"
    r"[^\n=]*=(?:1|true|yes|on)\b",
    re.IGNORECASE,
)

APPROVED_OPERATOR_NOTIFICATION_SERVICES = {
    "weather-paper-operator-digest.service",
}


def sha256_path(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None

EXECUTOR_CONTRACTS: dict[str, dict[str, Any]] = {
    "weather-degree-transition-prospective-shadow.service": {
        "model_version": "v9",
        "authority": "FROZEN_FORWARD_BASELINE",
        "master_ledger": True,
    },
    "weather-degree-transition-v10-forward.service": {
        "model_version": "v10",
        "authority": "QUARANTINED_OBSERVATION_ONLY",
        "master_ledger": True,
    },
    "weather-post-peak-upper-no-v11-forward.service": {
        "model_version": "v11",
        "authority": "FROZEN_FORWARD_BASELINE",
        "master_ledger": True,
    },
    "weather-airport-degree-transition-shadow-v1.service": {
        "model_version": "airport_transition_shadow_v1",
        "authority": "QUARANTINED_MODEL_CANDIDATE",
        "master_ledger": True,
    },
}

EXTERNAL_ENTRYPOINT_CONTRACTS: dict[str, dict[str, str]] = {
    "polymeteo-resource-growth-radar.service": {
        "path": "/opt/polymeteo_executor/scripts/resource_growth_radar.py",
        "sha256": "61f5dc823c95cf4d0b0395a7960b9c331b9915082a68cdfade875224d037d652",
        "authority": "READ_ONLY_RESOURCE_OBSERVER",
    },
}

NONFAILURE_SYSTEMD_RESULTS = {"", "success", "exec-condition"}
MONITOR_ALARM_EXIT_CODES = {
    "polymeteo-deadman-68.service": {2},
    "polymeteo-deadman-174.service": {2},
    "weather-hunt-healthcheck.service": {2},
}


def run_text(*args: str) -> str:
    return subprocess.run(
        args,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ).stdout


def effective_exec_lines(unit_text: str) -> list[str]:
    """Apply systemd ExecStart reset semantics to unit and drop-in text."""
    result: list[str] = []
    for raw in unit_text.splitlines():
        line = raw.strip()
        if line == "ExecStart=":
            result = []
        elif line.startswith("ExecStart="):
            result.append(line.split("=", 1)[1])
    return result


def systemd_service_row(
    service: str,
    *,
    timer: str | None,
    listed_state: str,
    recent_oom_counts: Counter[str],
) -> dict[str, Any]:
    unit_text = run_text("systemctl", "cat", service)
    exec_lines = effective_exec_lines(unit_text)
    environment = [
        item.strip().split("=", 1)[1]
        for item in unit_text.splitlines()
        if item.strip().startswith("Environment=")
    ]
    runtime_properties: dict[str, str] = {}
    for property_line in run_text(
        "systemctl",
        "show",
        service,
        "-p",
        "MemoryPeak",
        "-p",
        "MemoryMax",
        "-p",
        "Result",
        "-p",
        "ExecMainStatus",
        "-p",
        "ActiveState",
        "-p",
        "SubState",
        "-p",
        "NRestarts",
        "-p",
        "ControlGroup",
    ).splitlines():
        key, separator, value = property_line.partition("=")
        if separator:
            runtime_properties[key] = value
    memory_peak = runtime_properties.get("MemoryPeak", "")
    memory_max = runtime_properties.get("MemoryMax", "")
    return {
        "timer": timer,
        "service": service,
        "listed_state": listed_state,
        "active": True,
        "exec_start": exec_lines[-1] if exec_lines else "",
        "all_exec_start": exec_lines,
        "environment": environment,
        "fragment_path": run_text(
            "systemctl", "show", service, "-p", "FragmentPath", "--value"
        ).strip(),
        "memory_peak_bytes": int(memory_peak) if memory_peak.isdigit() else None,
        "memory_max_bytes": int(memory_max) if memory_max.isdigit() else None,
        "last_result": runtime_properties.get("Result") or None,
        "exec_main_status": int(runtime_properties["ExecMainStatus"])
        if runtime_properties.get("ExecMainStatus", "").lstrip("-").isdigit()
        else None,
        "active_state": runtime_properties.get("ActiveState") or None,
        "sub_state": runtime_properties.get("SubState") or None,
        "restart_count": int(runtime_properties["NRestarts"])
        if runtime_properties.get("NRestarts", "").isdigit()
        else None,
        "control_group": runtime_properties.get("ControlGroup") or None,
        "runtime_process_commands": cgroup_process_commands(
            runtime_properties.get("ControlGroup") or ""
        ),
        "recent_kernel_oom_events_24h": recent_oom_counts.get(service, 0),
    }


def cgroup_process_commands(control_group: str) -> list[list[str]]:
    """Return argv for every process owned by one systemd service cgroup.

    This closes the supervisor blind spot: validating only ``ExecStart`` does
    not prove Python entrypoints spawned later with ``subprocess``.
    """

    if not control_group.startswith("/") or ".." in Path(control_group).parts:
        return []
    procs = Path("/sys/fs/cgroup") / control_group.lstrip("/") / "cgroup.procs"
    try:
        pids = sorted({int(value) for value in procs.read_text().split()})
    except (OSError, ValueError):
        return []
    commands: list[list[str]] = []
    for pid in pids:
        try:
            argv = [
                value.decode("utf-8", errors="replace")
                for value in (Path("/proc") / str(pid) / "cmdline").read_bytes().split(b"\0")
                if value
            ]
        except OSError:
            continue
        if argv:
            commands.append(argv)
    return commands


def systemd_snapshot() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    recent_oom_counts = Counter(
        re.findall(
            r"oom_memcg=/system\.slice/([^,\s]+\.service)",
            run_text(
                "journalctl",
                "-k",
                "--since",
                "24 hours ago",
                "--no-pager",
            ),
        )
    )
    for line in run_text("systemctl", "list-unit-files", "--no-legend", "--no-pager").splitlines():
        fields = line.split()
        if len(fields) < 2:
            continue
        name, listed_state = fields[:2]
        if not name.endswith(".timer") or not name.startswith(("weather-", "polymeteo-")):
            continue
        if run_text("systemctl", "is-active", name).strip() != "active":
            continue
        rows.append(
            systemd_service_row(
                f"{name[:-6]}.service",
                timer=name,
                listed_state=listed_state,
                recent_oom_counts=recent_oom_counts,
            )
        )
    # The long-running supervisor is not timer-backed.  Omitting it made a
    # healthy timer census look complete while two worker loops remained
    # outside the runtime ownership map.
    for service in ("weather-hunt.service",):
        if run_text("systemctl", "is-active", service).strip() != "active":
            continue
        rows.append(
            systemd_service_row(
                service,
                timer=None,
                listed_state="direct-service",
                recent_oom_counts=recent_oom_counts,
            )
        )
    return rows


def load_snapshot(path: Path) -> list[dict[str, Any]]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(value, dict) and isinstance(value.get("units"), list):
        value = value["units"]
    if not isinstance(value, list):
        raise ValueError("snapshot must be a JSON list")
    return [row for row in value if isinstance(row, dict)]


def load_canonical_entrypoints(path: Path) -> dict[str, str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("canonical entrypoint manifest must contain entries")
    output: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_path = str(entry.get("path") or "").strip().lstrip("/")
        sha256 = str(entry.get("sha256") or "").strip().lower()
        if not entry_path or not re.fullmatch(r"[0-9a-f]{64}", sha256):
            continue
        output[entry_path] = sha256
        runtime_paths = entry.get("runtime_paths") or []
        if not isinstance(runtime_paths, list):
            raise ValueError("canonical entrypoint runtime_paths must be a list")
        for runtime_path in runtime_paths:
            alias = str(runtime_path or "").strip().lstrip("/")
            if alias:
                output[alias] = sha256
    return output


def load_retired_units(path: Path) -> set[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("entries") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise ValueError("retired unit manifest must contain entries")
    retired: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for key in ("timer", "service"):
            unit = str(entry.get(key) or "").strip()
            if unit:
                retired.add(unit)
    return retired


def load_supervisor_entrypoints(path: Path) -> dict[str, dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    services = payload.get("services") if isinstance(payload, dict) else None
    if not isinstance(services, dict):
        raise ValueError("supervisor entrypoint manifest must contain services")
    result: dict[str, dict[str, Any]] = {}
    for service, raw in services.items():
        if not isinstance(raw, dict):
            raise ValueError(f"invalid supervisor graph for {service}")
        entries = raw.get("entrypoints")
        external_entries = raw.get("external_entrypoints") or []
        controllers = raw.get("controller_entrypoints")
        if (
            not isinstance(entries, list)
            or not isinstance(external_entries, list)
            or not isinstance(controllers, list)
        ):
            raise ValueError(f"supervisor graph {service} lacks entries/controllers")
        normalized: dict[str, str] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"invalid supervisor entry for {service}")
            relative = str(entry.get("path") or "").strip().lstrip("/")
            digest = str(entry.get("sha256") or "").strip().lower()
            if not relative or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"invalid supervisor entry identity for {service}")
            normalized[relative] = digest
        normalized_external: dict[str, str] = {}
        for entry in external_entries:
            if not isinstance(entry, dict):
                raise ValueError(f"invalid external supervisor entry for {service}")
            absolute = str(entry.get("path") or "").strip()
            digest = str(entry.get("sha256") or "").strip().lower()
            if (
                not absolute
                or not Path(absolute).is_absolute()
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
            ):
                raise ValueError(f"invalid external supervisor entry identity for {service}")
            normalized_external[absolute] = digest
        result[str(service)] = {
            **raw,
            "entrypoints": normalized,
            "external_entrypoints": normalized_external,
            "controller_entrypoints": [str(value).strip().lstrip("/") for value in controllers],
        }
    return result


def inspect_supervisor_graph(
    service: str,
    row: dict[str, Any],
    project_root: Path,
    graph: dict[str, Any],
) -> dict[str, Any]:
    expected = graph.get("entrypoints") if isinstance(graph.get("entrypoints"), dict) else {}
    expected_external = (
        graph.get("external_entrypoints")
        if isinstance(graph.get("external_entrypoints"), dict)
        else {}
    )
    controllers = graph.get("controller_entrypoints") or []
    identities: list[dict[str, Any]] = []
    basename_index: dict[str, list[str]] = defaultdict(list)
    for relative, expected_digest in sorted(expected.items()):
        path = project_root / relative
        actual_digest = sha256_path(path) if path.is_file() else None
        identities.append(
            {
                "path": relative,
                "present": path.is_file(),
                "expected_sha256": expected_digest,
                "actual_sha256": actual_digest,
                "state": "MATCH" if actual_digest == expected_digest else "MISSING" if actual_digest is None else "HASH_MISMATCH",
            }
        )
        basename_index[Path(relative).name].append(relative)

    literal_refs: set[str] = set()
    missing_controllers: list[str] = []
    for relative in controllers:
        path = project_root / relative
        if not path.is_file():
            missing_controllers.append(relative)
            continue
        literal_refs.update(re.findall(r"[A-Za-z0-9_]+\.py", path.read_text(encoding="utf-8", errors="replace")))
    unresolved_literals = sorted(
        name for name in literal_refs if len(basename_index.get(name, [])) != 1
    )

    external_identities: list[dict[str, Any]] = []
    for absolute, expected_digest in sorted(expected_external.items()):
        path = Path(absolute)
        actual_digest = sha256_path(path) if path.is_file() else None
        external_identities.append(
            {
                "path": absolute,
                "present": path.is_file(),
                "expected_sha256": expected_digest,
                "actual_sha256": actual_digest,
                "state": "MATCH" if actual_digest == expected_digest else "MISSING" if actual_digest is None else "HASH_MISMATCH",
            }
        )

    runtime_entrypoints: list[dict[str, Any]] = []
    root_resolved = project_root.resolve()
    for argv in row.get("runtime_process_commands") or []:
        candidates: list[str] = []
        if argv and str(argv[0]).endswith(".py"):
            candidates = [str(argv[0])]
        elif argv and Path(str(argv[0])).name.startswith(("python", "pypy")):
            candidates = [str(value) for value in argv[1:] if str(value).endswith(".py")][:1]
        for value in candidates:
            path = Path(value)
            try:
                relative = str(path.resolve().relative_to(root_resolved))
            except (OSError, ValueError):
                relative = None
            expected_digest = expected.get(relative or "")
            identity_scope = "project"
            if expected_digest is None and str(path) in expected_external:
                expected_digest = expected_external[str(path)]
                identity_scope = "external_manifest"
            if relative == str(graph.get("root_entrypoint") or ""):
                expected_digest = sha256_path(project_root / relative)
            actual_digest = sha256_path(path) if path.is_file() else None
            runtime_entrypoints.append(
                {
                    "argv_path": str(value),
                    "relative_path": relative,
                    "registered": bool(expected_digest),
                    "hash_match": bool(expected_digest and actual_digest == expected_digest),
                    "actual_sha256": actual_digest,
                    "identity_scope": identity_scope,
                }
            )

    mismatches = [
        item for item in [*identities, *external_identities] if item["state"] != "MATCH"
    ]
    runtime_unregistered = [
        item for item in runtime_entrypoints if not item["registered"] or not item["hash_match"]
    ]
    status = "PROVEN" if not (mismatches or missing_controllers or unresolved_literals or runtime_unregistered) else "BROKEN"
    inferred_targets = sorted(
        {
            target
            for relative in expected
            for target in inferred_source_write_targets(
                (project_root / relative).read_text(encoding="utf-8", errors="replace")
                if (project_root / relative).is_file()
                else "",
                f"python {project_root / relative}",
            )
        }
    )
    return {
        "service": service,
        "status": status,
        "expected_entrypoints": len(expected),
        "matched_entrypoints": sum(item["state"] == "MATCH" for item in identities),
        "expected_external_entrypoints": len(expected_external),
        "matched_external_entrypoints": sum(
            item["state"] == "MATCH" for item in external_identities
        ),
        "literal_references": len(literal_refs),
        "unresolved_literal_references": unresolved_literals,
        "missing_controllers": missing_controllers,
        "identity_failures": mismatches,
        "runtime_process_entrypoints": runtime_entrypoints,
        "runtime_process_failures": runtime_unregistered,
        "inferred_write_targets": inferred_targets,
    }


def classify(service: str) -> str:
    key = service.lower()
    for role, markers in ROLE_PATTERNS:
        if any(marker in key for marker in markers):
            return role
    return "UNREGISTERED"


def command_tokens(command: str) -> list[str]:
    try:
        return shlex.split(command)
    except ValueError:
        return command.split()


def script_path(command: str, project_root: Path) -> Path | None:
    for token in command_tokens(command):
        if not token.endswith((".py", ".sh")):
            continue
        path = Path(token)
        if path.is_absolute():
            for prefix in (Path("/opt/weather-hunt/new-chat"), Path("/opt/polymeteo_executor")):
                try:
                    candidate = project_root / path.relative_to(prefix)
                    if candidate.exists() or prefix == Path("/opt/weather-hunt/new-chat"):
                        return candidate
                    return path
                except ValueError:
                    pass
            return path
        return project_root / path
    return None


def write_targets(command: str) -> list[str]:
    tokens = command_tokens(command)
    targets: list[str] = []
    for index, token in enumerate(tokens[:-1]):
        if token in WRITE_FLAGS:
            targets.append(tokens[index + 1])
    return sorted(set(targets))


def owned_write_targets(command: str, service: str, role: str) -> list[str]:
    """Return output paths owned by this unit, excluding known input states.

    ``--state`` is historically overloaded in the project.  Most observers
    and executors own it, while the official closeout collector consumes two
    foreign position states.  Treating every ``--state`` as an output creates
    a false writer collision, so that input contract is explicit here.
    """
    tokens = command_tokens(command)
    targets: list[str] = []
    for index, token in enumerate(tokens[:-1]):
        if token not in WRITE_FLAGS:
            continue
        if token == "--state" and service == "weather-official-closeout-shadow.service":
            continue
        if (
            service == "weather-degree-transition-reconciliation-shadow.service"
            and token in {"--state", "--report"}
        ):
            continue
        if (
            token == "--journal-dir"
            and service
            in {
                "weather-source-aligned-v12-forward-score.service",
                "weather-missed-opportunity-shadow.service",
                "weather-post-peak-upper-no-timing-price-v1.service",
            }
        ):
            continue
        targets.append(tokens[index + 1])
    return sorted(set(targets))


def inferred_source_write_targets(source: str, command: str) -> list[str]:
    """Infer constant-backed writes used by legacy no-argument entrypoints."""
    tokens = command_tokens(command)
    base = "/opt/weather-hunt/new-chat/outputs"
    for index, token in enumerate(tokens[:-1]):
        if token == "--outputs":
            base = tokens[index + 1].rstrip("/")
            break
    constants = {
        name: value
        for name, value in re.findall(
            r"^([A-Z][A-Z0-9_]*(?:NAME|FILENAME))\s*=\s*[\"']([^\"']+)[\"']",
            source,
            flags=re.MULTILINE,
        )
    }
    assignments: dict[str, str] = {}
    for variable, expression in re.findall(
        r"^\s*([a-z_][a-z0-9_]*)\s*=\s*(?:args\.outputs|outputs|out)\s*/\s*([^\n]+)$",
        source,
        flags=re.MULTILINE,
    ):
        token = expression.strip().split()[0].rstrip(",)")
        token = token.strip("\"'")
        value = constants.get(token, token)
        if value and not any(char in value for char in "(){}"):
            assignments[variable] = f"{base}/{value.lstrip('/')}"
    targets: set[str] = set()
    writer = r"(?:atomic_json|atomic_text|append_journal|append_jsonl|write|save_state)"
    for variable, target in assignments.items():
        if re.search(rf"\b{writer}\s*\(\s*{re.escape(variable)}\b", source):
            targets.add(target)
    direct = re.compile(
        rf"\b{writer}\s*\(\s*(?:args\.outputs|outputs|out)\s*/\s*"
        r"(?:(?P<const>[A-Z][A-Z0-9_]*)|[\"'](?P<literal>[^\"']+)[\"'])"
    )
    for match in direct.finditer(source):
        value = match.group("literal") or constants.get(match.group("const") or "", "")
        if value:
            targets.add(f"{base}/{value.lstrip('/')}")
    for match in re.finditer(
        r"with\s*\(?(?:args\.outputs|outputs|out)\s*/\s*"
        r"(?:(?P<const>[A-Z][A-Z0-9_]*)|[\"'](?P<literal>[^\"']+)[\"'])\)?\.open\(\s*[\"'][awx]",
        source,
    ):
        value = match.group("literal") or constants.get(match.group("const") or "", "")
        if value:
            targets.add(f"{base}/{value.lstrip('/')}")
    return sorted(targets)


def inspect_unit(
    row: dict[str, Any],
    project_root: Path,
    read_source: Callable[[Path], str] | None = None,
    canonical_entrypoints: dict[str, str] | None = None,
    supervisor_graphs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    service = str(row.get("service") or "")
    commands = [
        str(value)
        for value in (row.get("all_exec_start") or [row.get("exec_start")])
        if str(value or "").strip()
    ]
    command = "\n".join(commands)
    role = classify(service)
    paths = [script_path(value, project_root) for value in commands]
    path = paths[-1] if paths else None
    reader = read_source or (lambda item: item.read_text(encoding="utf-8"))
    sources: list[str] = []
    source_presence: list[bool] = []
    for candidate in paths:
        if candidate is None:
            sources.append("")
            source_presence.append(False)
            continue
        try:
            sources.append(reader(candidate))
            source_presence.append(True)
        except OSError:
            sources.append("")
            source_presence.append(False)
    source_present = bool(paths) and all(source_presence)
    entrypoint_identities = []
    for value, candidate, value_source, present in zip(
        commands, paths, sources, source_presence,
    ):
        relative_path = None
        if candidate is not None:
            try:
                relative_path = str(candidate.relative_to(project_root))
            except ValueError:
                pass
        actual_sha256 = (
            hashlib.sha256(value_source.encode("utf-8")).hexdigest()
            if present else None
        )
        expected_sha256 = (
            canonical_entrypoints.get(relative_path)
            if canonical_entrypoints is not None and relative_path is not None
            else None
        )
        entrypoint_identities.append({
            "command": value,
            "path": str(candidate) if candidate is not None else None,
            "present": present,
            "sha256": actual_sha256,
            "canonical_path": relative_path,
            "canonical_sha256": expected_sha256,
            "canonical_state": (
                "MATCH"
                if expected_sha256 is not None and actual_sha256 == expected_sha256
                else "HASH_MISMATCH"
                if expected_sha256 is not None and actual_sha256 is not None
                else "NOT_REGISTERED"
                if canonical_entrypoints is not None and relative_path is not None
                else "EXTERNAL_OR_UNCHECKED"
            ),
        })
    source = "\n".join(sources)
    external_contract = EXTERNAL_ENTRYPOINT_CONTRACTS.get(service)
    source_sha256 = hashlib.sha256(source.encode("utf-8")).hexdigest() if source else None
    external_contract_matches = None
    if external_contract is not None:
        external_contract_matches = bool(
            path is not None
            and str(path) == external_contract["path"]
            and source_sha256 == external_contract["sha256"]
        )
    explicit_targets = sorted({
        target
        for value in commands
        for target in owned_write_targets(value, service, role)
    })
    inferred_targets = sorted({
        target
        for value, value_source in zip(commands, sources)
        if value_source
        for target in inferred_source_write_targets(value_source, value)
    }) if source_present else []
    targets = sorted(set(explicit_targets + inferred_targets))
    money_terms_present = bool(MONEY_MARKERS.search(source))
    money_capable = role == "EXECUTOR"
    executor_contract = EXECUTOR_CONTRACTS.get(service) if money_capable else None
    if money_capable and executor_contract is None:
        executor_contract = {
            "model_version": None,
            "authority": "ISOLATED_COUNTERFACTUAL",
            "master_ledger": False,
        }
    environment_text = "\n".join(str(item) for item in row.get("environment") or [])
    unsafe_enabled = bool(LIVE_TRUE.search(environment_text))
    approved_notification = bool(
        service in APPROVED_OPERATOR_NOTIFICATION_SERVICES
        and "POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED=true" in environment_text
        and "--send" in command
    )
    telegram_named = "telegram" in service.lower() or bool(
        path and "telegram" in path.name.lower()
    )
    dry_run = "--dry-run" in command
    reasons: list[str] = []
    state = "PROVEN"
    if not command:
        state = "BROKEN"
        reasons.append("active_timer_has_no_exec_start")
    if role == "UNREGISTERED":
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("role_not_registered")
    if not source_present:
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("entrypoint_not_present_in_canonical_tree")
    elif external_contract is not None and not external_contract_matches:
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("external_entrypoint_hash_mismatch")
    if canonical_entrypoints is not None:
        for identity in entrypoint_identities:
            if identity["canonical_path"] is None:
                continue
            if identity["canonical_state"] == "NOT_REGISTERED":
                state = "NO_EVIDENCE" if state != "BROKEN" else state
                reasons.append("entrypoint_not_in_canonical_manifest")
            elif identity["canonical_state"] == "HASH_MISMATCH":
                state = "BROKEN"
                reasons.append("entrypoint_hash_mismatch_canonical_manifest")
    if money_capable and not targets:
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("money_capable_writer_has_no_explicit_output_contract")
    recent_oom_events = int(row.get("recent_kernel_oom_events_24h") or 0)
    if recent_oom_events:
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("recent_kernel_oom_requires_24h_stability_window")
    if unsafe_enabled:
        state = "BROKEN"
        reasons.append("live_telegram_or_auto_bot_environment_enabled")
    if telegram_named and not dry_run and "board" not in service and "audit" not in service:
        state = "BROKEN"
        reasons.append("telegram_named_runtime_without_dry_run")
    last_result = str(row.get("last_result") or "").strip().lower()
    exec_main_status = row.get("exec_main_status")
    monitor_alarm = bool(
        service in MONITOR_ALARM_EXIT_CODES
        and isinstance(exec_main_status, int)
        and exec_main_status in MONITOR_ALARM_EXIT_CODES[service]
    )
    if monitor_alarm:
        state = "NO_EVIDENCE" if state != "BROKEN" else state
        reasons.append("monitor_reported_downstream_health_alarm")
    elif last_result not in NONFAILURE_SYSTEMD_RESULTS:
        state = "BROKEN"
        reasons.append(f"last_service_result_{last_result.replace('-', '_')}")
    elif isinstance(exec_main_status, int) and exec_main_status != 0:
        state = "BROKEN"
        reasons.append("last_service_exit_status_nonzero")
    supervisor_graph = None
    if supervisor_graphs is not None and service in supervisor_graphs:
        supervisor_graph = inspect_supervisor_graph(
            service,
            row,
            project_root,
            supervisor_graphs[service],
        )
        if supervisor_graph["status"] != "PROVEN":
            state = "BROKEN"
            reasons.append("recursive_supervisor_entrypoint_closure_broken")
    return {
        **row,
        "role": role,
        "evidence_state": state,
        "reasons": reasons or ["role_entrypoint_and_explicit_safety_contract_present"],
        "entrypoint": str(path) if path else None,
        "entrypoints": [str(value) for value in paths if value is not None],
        "entrypoint_identities": entrypoint_identities,
        "entrypoint_present": source_present,
        "entrypoint_sha256": source_sha256,
        "external_entrypoint_contract": external_contract,
        "external_entrypoint_contract_matches": external_contract_matches,
        "write_targets": targets,
        "explicit_write_targets": explicit_targets,
        "inferred_write_targets": inferred_targets,
        "money_capable": money_capable,
        "money_contract_terms_present": money_terms_present,
        "executor_contract": executor_contract,
        "external_side_effects_allowed": unsafe_enabled or approved_notification,
        "telegram_dry_run": dry_run if telegram_named else None,
        "supervisor_graph": supervisor_graph,
    }


def build_report(
    rows: list[dict[str, Any]],
    project_root: Path,
    canonical_entrypoints: dict[str, str] | None = None,
    retired_units: set[str] | None = None,
    supervisor_graphs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    inspected = [
        inspect_unit(
            row,
            project_root,
            canonical_entrypoints=canonical_entrypoints,
            supervisor_graphs=supervisor_graphs,
        )
        for row in rows
    ]
    now_timestamp = datetime.now(timezone.utc).timestamp()
    for row in inspected:
        if retired_units and (
            row.get("timer") in retired_units or row.get("service") in retired_units
        ):
            row["evidence_state"] = "BROKEN"
            row["reasons"] = sorted(
                set(row["reasons"] + ["retired_unit_reactivated"])
            )
        target_runtime: list[dict[str, Any]] = []
        for target in row["write_targets"]:
            path = Path(target)
            try:
                stat = path.stat()
            except OSError:
                continue
            target_runtime.append(
                {
                    "path": target,
                    "is_file": path.is_file(),
                    "size_bytes": stat.st_size if path.is_file() else None,
                    "age_minutes": round((now_timestamp - stat.st_mtime) / 60.0, 1),
                }
            )
        row["write_target_runtime"] = target_runtime
    owners: dict[str, list[str]] = defaultdict(list)
    for row in inspected:
        for target in row["write_targets"]:
            owners[target].append(row["service"])
    collisions = {
        target: sorted(services)
        for target, services in owners.items()
        if len(set(services)) > 1
    }
    for row in inspected:
        collisions_for_row = sorted(
            target for target in row["write_targets"] if target in collisions
        )
        if collisions_for_row:
            row["evidence_state"] = "BROKEN"
            row["reasons"] = sorted(set(row["reasons"] + ["shared_write_target"]))
            row["write_target_collisions"] = collisions_for_row
    counts = Counter(row["evidence_state"] for row in inspected)
    role_counts = Counter(row["role"] for row in inspected)
    overall = (
        "BROKEN"
        if counts["BROKEN"]
        else "NO_EVIDENCE"
        if counts["NO_EVIDENCE"]
        else "PROVEN"
    )
    large_targets = [
        {"service": row["service"], **target}
        for row in inspected
        for target in row["write_target_runtime"]
        if int(target.get("size_bytes") or 0) >= 512 * 1024 * 1024
    ]
    high_memory_units = [
        {"service": row["service"], "memory_peak_bytes": row.get("memory_peak_bytes")}
        for row in inspected
        if int(row.get("memory_peak_bytes") or 0) >= 450 * 1024 * 1024
    ]
    failed_last_run_units = [
        {
            "service": row["service"],
            "last_result": row.get("last_result"),
            "exec_main_status": row.get("exec_main_status"),
        }
        for row in inspected
        if not bool(
            row["service"] in MONITOR_ALARM_EXIT_CODES
            and isinstance(row.get("exec_main_status"), int)
            and row.get("exec_main_status")
            in MONITOR_ALARM_EXIT_CODES[row["service"]]
        )
        and (
            str(row.get("last_result") or "").strip().lower()
            not in NONFAILURE_SYSTEMD_RESULTS
            or (
            isinstance(row.get("exec_main_status"), int)
            and row.get("exec_main_status") != 0
            )
        )
    ]
    monitor_alarm_units = [
        {
            "service": row["service"],
            "last_result": row.get("last_result"),
            "exec_main_status": row.get("exec_main_status"),
        }
        for row in inspected
        if row["service"] in MONITOR_ALARM_EXIT_CODES
        and isinstance(row.get("exec_main_status"), int)
        and row.get("exec_main_status")
        in MONITOR_ALARM_EXIT_CODES[row["service"]]
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": overall,
        "summary": {
            "active_units": len(inspected),
            "active_timers": sum(bool(row.get("timer")) for row in inspected),
            "active_direct_services": sum(not bool(row.get("timer")) for row in inspected),
            "roles": dict(sorted(role_counts.items())),
            "states": dict(sorted(counts.items())),
            "money_capable_units": sum(row["money_capable"] for row in inspected),
            "total_write_targets": len(owners),
            "shared_write_targets": len(collisions),
            "master_ledger_executor_units": sum(
                bool((row.get("executor_contract") or {}).get("master_ledger"))
                for row in inspected
            ),
            "isolated_counterfactual_executors": sum(
                (row.get("executor_contract") or {}).get("authority")
                == "ISOLATED_COUNTERFACTUAL"
                for row in inspected
            ),
            "external_side_effect_units": sum(
                row["external_side_effects_allowed"] for row in inspected
            ),
            "large_write_targets": len(large_targets),
            "high_memory_units": len(high_memory_units),
            "failed_last_run_units": len(failed_last_run_units),
            "monitor_alarm_units": len(monitor_alarm_units),
            "recent_kernel_oom_units_24h": sum(
                int(row.get("recent_kernel_oom_events_24h") or 0) > 0
                for row in inspected
            ),
            "recent_kernel_oom_events_24h": sum(
                int(row.get("recent_kernel_oom_events_24h") or 0)
                for row in inspected
            ),
            "canonical_entrypoints_matched": sum(
                identity.get("canonical_state") == "MATCH"
                for row in inspected
                for identity in row.get("entrypoint_identities", [])
            ),
            "canonical_entrypoints_not_registered": sum(
                identity.get("canonical_state") == "NOT_REGISTERED"
                for row in inspected
                for identity in row.get("entrypoint_identities", [])
            ),
            "canonical_entrypoints_hash_mismatch": sum(
                identity.get("canonical_state") == "HASH_MISMATCH"
                for row in inspected
                for identity in row.get("entrypoint_identities", [])
            ),
            "retired_units_reactivated": sum(
                "retired_unit_reactivated" in row.get("reasons", [])
                for row in inspected
            ),
            "recursive_supervisor_graphs": sum(
                row.get("supervisor_graph") is not None for row in inspected
            ),
            "recursive_supervisor_entrypoints_expected": sum(
                int((row.get("supervisor_graph") or {}).get("expected_entrypoints") or 0)
                for row in inspected
            ),
            "recursive_supervisor_entrypoints_matched": sum(
                int((row.get("supervisor_graph") or {}).get("matched_entrypoints") or 0)
                for row in inspected
            ),
            "recursive_supervisor_graphs_broken": sum(
                (row.get("supervisor_graph") or {}).get("status") == "BROKEN"
                for row in inspected
            ),
        },
        "resource_warnings": {
            "write_targets_over_512mib": large_targets,
            "unit_memory_peaks_over_450mib": high_memory_units,
            "units_with_failed_last_run": failed_last_run_units,
            "units_with_monitor_alarm": monitor_alarm_units,
            "units_with_recent_kernel_oom_24h": [
                {
                    "service": row["service"],
                    "events": int(row.get("recent_kernel_oom_events_24h") or 0),
                    "last_result": row.get("last_result"),
                    "memory_peak_bytes": row.get("memory_peak_bytes"),
                    "memory_max_bytes": row.get("memory_max_bytes"),
                }
                for row in inspected
                if int(row.get("recent_kernel_oom_events_24h") or 0) > 0
            ],
        },
        "shared_write_targets": collisions,
        "units": sorted(inspected, key=lambda row: row["service"]),
        "safety": {
            "read_only_audit": True,
            "units_started_or_stopped": 0,
            "telegram_sent": 0,
            "orders_sent": 0,
            "risk_changed": False,
            "live_changed": False,
        },
    }


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Polymeteo runtime topology audit",
        "",
        f"- status: **{report['status']}**",
        f"- active audited units: **{summary['active_units']}**",
        f"- active timers: **{summary['active_timers']}**",
        f"- active direct services: **{summary['active_direct_services']}**",
        f"- money-capable state writers: **{summary['money_capable_units']}**",
        f"- shared write targets: **{summary['shared_write_targets']}**",
        f"- real side-effect units: **{summary['external_side_effect_units']}**",
        "",
        "| Unit | Role | Evidence | Money writer | Explicit targets | Reason |",
        "|---|---|---|---:|---:|---|",
    ]
    for row in report["units"]:
        lines.append(
            f"| {row['service']} | {row['role']} | {row['evidence_state']} | "
            f"{str(row['money_capable']).lower()} | {len(row['write_targets'])} | "
            f"{', '.join(row['reasons'])} |"
        )
    lines += [
        "",
        "`NO_EVIDENCE` means the runtime must not be treated as healthy until its role or output ownership is explicit.",
        "",
        "Safety: read-only; no units, Telegram, orders, risk or live settings were changed.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--canonical-entrypoint-manifest", type=Path)
    parser.add_argument("--retired-unit-manifest", type=Path)
    parser.add_argument("--supervisor-entrypoint-manifest", type=Path)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--output-md", type=Path)
    parser.add_argument("--fail-on-broken", action="store_true")
    args = parser.parse_args()
    rows = load_snapshot(args.snapshot) if args.snapshot else systemd_snapshot()
    canonical_entrypoints = (
        load_canonical_entrypoints(args.canonical_entrypoint_manifest)
        if args.canonical_entrypoint_manifest
        else None
    )
    retired_units = (
        load_retired_units(args.retired_unit_manifest)
        if args.retired_unit_manifest
        else None
    )
    supervisor_graphs = (
        load_supervisor_entrypoints(args.supervisor_entrypoint_manifest)
        if args.supervisor_entrypoint_manifest
        else None
    )
    report = build_report(
        rows,
        args.project_root,
        canonical_entrypoints,
        retired_units,
        supervisor_graphs,
    )
    if args.output_json:
        atomic_text(args.output_json, json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    if args.output_md:
        atomic_text(args.output_md, render_markdown(report))
    print(json.dumps({"status": report["status"], **report["summary"]}, ensure_ascii=False, sort_keys=True))
    return 2 if args.fail_on_broken and report["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
