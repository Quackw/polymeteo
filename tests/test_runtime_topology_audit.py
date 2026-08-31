import hashlib
import json
from pathlib import Path

from work.audit_runtime_topology import (
    EXTERNAL_ENTRYPOINT_CONTRACTS,
    build_report,
    classify,
    effective_exec_lines,
    inspect_unit,
    inspect_supervisor_graph,
    load_canonical_entrypoints,
    load_retired_units,
    load_supervisor_entrypoints,
    inferred_source_write_targets,
    load_snapshot,
    owned_write_targets,
    systemd_service_row,
    write_targets,
)


def row(service: str, command: str, environment: list[str] | None = None) -> dict:
    return {
        "timer": service.replace(".service", ".timer"),
        "service": service,
        "active": True,
        "exec_start": command,
        "environment": environment or [],
    }


def test_write_targets_are_explicit_and_deduplicated() -> None:
    assert write_targets("python x.py --state /tmp/a --output /tmp/b --state /tmp/a") == [
        "/tmp/a",
        "/tmp/b",
    ]


def test_load_snapshot_accepts_previous_topology_report(tmp_path: Path) -> None:
    snapshot = tmp_path / "topology.json"
    snapshot.write_text(
        '{"status":"PROVEN","units":[{"service":"weather-test.service"}]}',
        encoding="utf-8",
    )

    assert load_snapshot(snapshot) == [{"service": "weather-test.service"}]


def test_canonical_manifest_accepts_identical_runtime_path_aliases(
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "manifest.json"
    digest = hashlib.sha256(b"canonical code\n").hexdigest()
    manifest.write_text(
        (
            '{"entries":[{"path":"scripts/source.py","sha256":"'
            + digest
            + '","runtime_paths":["work/source.py"]}]}'
        ),
        encoding="utf-8",
    )

    loaded = load_canonical_entrypoints(manifest)

    assert loaded == {
        "scripts/source.py": digest,
        "work/source.py": digest,
    }


def test_retired_unit_reactivation_is_broken(tmp_path: Path) -> None:
    script = tmp_path / "observer.py"
    script.write_text("print('observation')\n", encoding="utf-8")
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    report = build_report(
        [row("weather-retired-shadow.service", f"python {script}")],
        tmp_path,
        {"observer.py": digest},
        {"weather-retired-shadow.timer"},
    )

    unit = report["units"][0]
    assert unit["evidence_state"] == "BROKEN"
    assert "retired_unit_reactivated" in unit["reasons"]
    assert report["summary"]["retired_units_reactivated"] == 1


def test_load_retired_units_registers_timer_and_service(tmp_path: Path) -> None:
    manifest = tmp_path / "retired.json"
    manifest.write_text(
        '{"entries":[{"timer":"weather-old.timer",'
        '"service":"weather-old.service"}]}',
        encoding="utf-8",
    )

    assert load_retired_units(manifest) == {
        "weather-old.timer",
        "weather-old.service",
    }


def test_unknown_active_unit_is_not_false_green(tmp_path: Path) -> None:
    script = tmp_path / "mystery.py"
    script.write_text("print('ok')\n", encoding="utf-8")
    report = build_report([row("weather-mystery.service", f"python {script}")], tmp_path)
    assert report["status"] == "NO_EVIDENCE"
    assert report["units"][0]["evidence_state"] == "NO_EVIDENCE"
    assert "role_not_registered" in report["units"][0]["reasons"]


def test_deadman_is_registered_as_notification_only_observer() -> None:
    assert classify("polymeteo-deadman-68.service") == "OBSERVER"


def test_source_lead_remote_units_are_registered_observers() -> None:
    assert classify("weather-source-lead-remote-request-v1.service") == "OBSERVER"
    assert classify("weather-source-lead-remote-pull-v1.service") == "OBSERVER"


def test_source_high_water_receipt_transport_is_registered_source() -> None:
    assert classify("weather-source-high-water-receipt-pull.service") == "SOURCE"


def test_noaa_direct_intake_is_registered_source() -> None:
    assert classify("weather-noaa-direct-intake-v1.service") == "SOURCE"


def test_reprice_selector_is_registered_as_observer() -> None:
    assert classify("weather-reprice-selector-v2.service") == "OBSERVER"


def test_natural_paper_bridge_is_registered_as_observer() -> None:
    assert classify("weather-transition-v2-natural-paper-bridge-v1.service") == "OBSERVER"


def test_forward_model_context_is_registered_as_observer() -> None:
    assert classify("weather-transition-forward-model-context-v1.service") == "OBSERVER"


def test_post_peak_timing_price_is_registered_as_observer() -> None:
    assert classify("weather-post-peak-upper-no-timing-price-v1.service") == "OBSERVER"


def test_source_lead_causal_model_is_registered_as_observer() -> None:
    assert classify("weather-source-lead-causal-model-v1.service") == "OBSERVER"


def test_polymeteo_stabilization_freeze_is_registered_as_observer() -> None:
    assert classify("weather-polymeteo-stabilization-freeze-v1.service") == "OBSERVER"


def test_natural_paper_lifecycle_is_registered_as_observer() -> None:
    assert classify("weather-transition-v2-natural-paper-lifecycle-v1.service") == "OBSERVER"


def test_operational_edge_shadow_is_registered_as_observer() -> None:
    assert classify("weather-operational-edge-shadow-v1.service") == "OBSERVER"


def test_foundational_observer_roles_remain_registered() -> None:
    services = (
        "weather-adaptive-minimum-receiver-paper-v1.service",
        "weather-causal-transaction-orchestrator-v1.service",
        "weather-confirmed-transition-cycle6-v1.service",
        "weather-edge-receipt-v1.service",
        "weather-fast-causal-heating-v1.service",
        "weather-single-owner-lifecycle-v2.service",
        "weather-single-owner-replacement-v1.service",
    )
    assert {classify(service) for service in services} == {"OBSERVER"}


def test_effective_exec_lines_honors_systemd_drop_in_reset() -> None:
    unit_text = """
    ExecStart=/usr/bin/python3 old.py
    # drop-in
    ExecStart=
    ExecStart=/usr/bin/python3 current.py
    """
    assert effective_exec_lines(unit_text) == ["/usr/bin/python3 current.py"]


def test_deadman_alarm_is_not_misclassified_as_monitor_crash(tmp_path: Path) -> None:
    script = tmp_path / "deadman.py"
    script.write_text("raise SystemExit(2)\n", encoding="utf-8")
    unit = inspect_unit(
        {
            **row(
                "polymeteo-deadman-68.service",
                f"python {script} --state /tmp/state.json --journal /tmp/journal.jsonl",
            ),
            "last_result": "exit-code",
            "exec_main_status": 2,
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "NO_EVIDENCE"
    assert "monitor_reported_downstream_health_alarm" in unit["reasons"]


def test_money_writer_without_output_contract_is_no_evidence(tmp_path: Path) -> None:
    script = tmp_path / "run_weatherbuck_early_paper.py"
    script.write_text("active_positions = {}\n", encoding="utf-8")
    unit = inspect_unit(
        row("weather-weatherbuck-early-paper.service", f"python {script}"), tmp_path
    )
    assert unit["role"] == "EXECUTOR"
    assert unit["money_capable"] is True
    assert unit["evidence_state"] == "NO_EVIDENCE"


def test_shared_state_writer_is_broken(tmp_path: Path) -> None:
    first = tmp_path / "first.py"
    second = tmp_path / "second.py"
    first.write_text("print('a')\n", encoding="utf-8")
    second.write_text("print('b')\n", encoding="utf-8")
    report = build_report(
        [
            row("weather-event-shadow.service", f"python {first} --state /tmp/shared.json"),
            row("weather-world-cloud-shadow.service", f"python {second} --state /tmp/shared.json"),
        ],
        tmp_path,
    )
    assert report["status"] == "BROKEN"
    assert report["shared_write_targets"] == {
        "/tmp/shared.json": [
            "weather-event-shadow.service",
            "weather-world-cloud-shadow.service",
        ]
    }


def test_official_closeout_consumed_state_is_not_owned() -> None:
    command = "python closeout.py --state /tmp/positions.json --output /tmp/closeout.json"
    assert owned_write_targets(
        command, "weather-official-closeout-shadow.service", "ACCOUNTANT"
    ) == ["/tmp/closeout.json"]


def test_reconciliation_consumed_cohort_state_and_report_are_not_owned() -> None:
    command = (
        "python audit.py --state /tmp/v9-state.json "
        "--report /tmp/v9-report.json --output /tmp/cohort-audit.json"
    )
    assert owned_write_targets(
        command,
        "weather-degree-transition-reconciliation-shadow.service",
        "OBSERVER",
    ) == ["/tmp/cohort-audit.json"]


def test_forward_score_is_registered_as_read_only_observer() -> None:
    assert classify("weather-source-aligned-v12-forward-score.service") == "OBSERVER"


def test_station_max_jump_forward_cohort_is_registered_as_observer() -> None:
    assert classify("weather-station-max-jump-forward-cohort-v1.service") == "OBSERVER"


def test_station_jump_transition_lifecycle_is_registered_as_observer() -> None:
    assert classify("weather-station-jump-transition-lifecycle-v1.service") == "OBSERVER"


def test_weather_hunt_direct_service_is_registered_as_observer() -> None:
    assert classify("weather-hunt.service") == "OBSERVER"


def test_direct_service_row_has_no_fake_timer(monkeypatch) -> None:
    responses = {
        ("systemctl", "cat", "weather-hunt.service"): (
            "[Service]\n"
            "Environment=POLYMETEO_LIVE_TRADING_ENABLED=false\n"
            "ExecStart=/usr/bin/python3 /tmp/observer.py\n"
        ),
        (
            "systemctl", "show", "weather-hunt.service", "-p", "MemoryPeak",
            "-p", "MemoryMax", "-p", "Result", "-p", "ExecMainStatus",
            "-p", "ActiveState", "-p", "SubState", "-p", "NRestarts",
            "-p", "ControlGroup",
        ): (
            "MemoryPeak=100\nMemoryMax=200\nResult=success\nExecMainStatus=0\n"
            "ActiveState=active\nSubState=running\nNRestarts=0\n"
            "ControlGroup=/system.slice/weather-hunt.service\n"
        ),
        (
            "systemctl", "show", "weather-hunt.service", "-p", "FragmentPath",
            "--value",
        ): "/etc/systemd/system/weather-hunt.service\n",
    }
    monkeypatch.setattr(
        "work.audit_runtime_topology.run_text",
        lambda *args: responses.get(args, ""),
    )

    result = systemd_service_row(
        "weather-hunt.service",
        timer=None,
        listed_state="direct-service",
        recent_oom_counts={},
    )

    assert result["timer"] is None
    assert result["active_state"] == "active"
    assert result["restart_count"] == 0
    assert result["control_group"] == "/system.slice/weather-hunt.service"


def test_supervisor_graph_requires_every_literal_child_to_be_registered(
    tmp_path: Path,
) -> None:
    (tmp_path / "work").mkdir()
    controller = tmp_path / "work" / "controller.py"
    child = tmp_path / "work" / "child.py"
    controller.write_text('run("child.py")\nrun("missing.py")\n', encoding="utf-8")
    child.write_text("print('child')\n", encoding="utf-8")
    graph = {
        "root_entrypoint": "work/controller.py",
        "controller_entrypoints": ["work/controller.py"],
        "entrypoints": {
            "work/child.py": hashlib.sha256(child.read_bytes()).hexdigest(),
        },
    }

    result = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": []},
        tmp_path,
        graph,
    )

    assert result["status"] == "BROKEN"
    assert result["unresolved_literal_references"] == ["missing.py"]


def test_supervisor_graph_detects_runtime_child_hash_drift(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir()
    controller = tmp_path / "work" / "controller.py"
    child = tmp_path / "work" / "child.py"
    controller.write_text('run("child.py")\n', encoding="utf-8")
    child.write_text("print('current')\n", encoding="utf-8")
    graph = {
        "root_entrypoint": "work/controller.py",
        "controller_entrypoints": ["work/controller.py"],
        "entrypoints": {
            "work/child.py": hashlib.sha256(b"print('expected')\n").hexdigest(),
        },
    }

    result = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": [["python3", str(child)]]},
        tmp_path,
        graph,
    )

    assert result["status"] == "BROKEN"
    assert result["identity_failures"][0]["state"] == "HASH_MISMATCH"
    assert result["runtime_process_failures"][0]["hash_match"] is False


def test_supervisor_graph_ignores_python_paths_used_only_as_child_arguments(
    tmp_path: Path,
) -> None:
    (tmp_path / "work").mkdir()
    controller = tmp_path / "work" / "controller.py"
    child = tmp_path / "work" / "child.py"
    controller.write_text('run("child.py")\n', encoding="utf-8")
    child.write_text("print('child')\n", encoding="utf-8")
    digest = hashlib.sha256(child.read_bytes()).hexdigest()
    result = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": [[
            "python3", str(child), "--reference-script",
            "/Users/example/reference_only.py",
        ]]},
        tmp_path,
        {
            "root_entrypoint": "work/controller.py",
            "controller_entrypoints": ["work/controller.py"],
            "entrypoints": {"work/child.py": digest},
        },
    )
    assert result["status"] == "PROVEN"
    assert len(result["runtime_process_entrypoints"]) == 1


def test_supervisor_graph_accepts_only_hash_pinned_external_child(tmp_path: Path) -> None:
    external = tmp_path.parent / "external_child.py"
    external.write_text("print('external')\n", encoding="utf-8")
    digest = hashlib.sha256(external.read_bytes()).hexdigest()
    graph = {
        "root_entrypoint": "work/controller.py",
        "controller_entrypoints": [],
        "entrypoints": {},
        "external_entrypoints": {str(external): digest},
    }

    proven = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": [["python3", str(external)]]},
        tmp_path,
        graph,
    )
    assert proven["status"] == "PROVEN"
    assert proven["matched_external_entrypoints"] == 1
    assert proven["runtime_process_entrypoints"][0]["identity_scope"] == "external_manifest"

    external.write_text("print('changed')\n", encoding="utf-8")
    broken = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": [["python3", str(external)]]},
        tmp_path,
        graph,
    )
    assert broken["status"] == "BROKEN"
    assert broken["runtime_process_failures"][0]["hash_match"] is False


def test_canonical_supervisor_manifest_closes_all_declared_children() -> None:
    root = Path(__file__).resolve().parents[1]
    graphs = load_supervisor_entrypoints(
        root / "config/runtime_supervisor_entrypoints_manifest_v1.json"
    )

    result = inspect_supervisor_graph(
        "weather-hunt.service",
        {"runtime_process_commands": []},
        root,
        graphs["weather-hunt.service"],
    )

    assert result["status"] == "PROVEN"
    assert result["expected_entrypoints"] == 62
    assert result["matched_entrypoints"] == 62
    assert result["unresolved_literal_references"] == []


def test_supervisor_manifest_pins_executor_connection_hub_runtime() -> None:
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((
        root / "config/runtime_supervisor_entrypoints_manifest_v1.json"
    ).read_text(encoding="utf-8"))
    external = {
        row["path"]: row["sha256"]
        for row in manifest["services"]["weather-hunt.service"]["external_entrypoints"]
    }
    assert external["/opt/polymeteo_executor/scripts/polymarket_connection_hub.py"] == (
        "7c31184f60dd4121642d61bd16a3d48514ca9c216b9c54a3dc950c94dd69fd28"
    )


def test_forward_score_consumes_v12_journal_without_claiming_writer_ownership() -> None:
    command = (
        "python score.py --journal-dir /tmp/v12-journal "
        "--state /tmp/score-state.json --output /tmp/score.json"
    )
    assert owned_write_targets(
        command, "weather-source-aligned-v12-forward-score.service", "OBSERVER"
    ) == ["/tmp/score-state.json", "/tmp/score.json"]


def test_embedded_replacement_observer_consumes_journal_without_writer_ownership() -> None:
    command = (
        "python observe.py --journal-dir /tmp/v12-journal "
        "--state /tmp/state --output /tmp/output"
    )
    assert owned_write_targets(
        command,
        "weather-source-aligned-v12-forward-score.service",
        "OBSERVER",
    ) == ["/tmp/output", "/tmp/state"]


def test_missed_opportunity_observer_consumes_airport_journal_without_writer_ownership() -> None:
    command = (
        "python observe.py --journal-dir /tmp/airport-journal "
        "--state /tmp/missed-state --ledger /tmp/missed-ledger "
        "--output /tmp/missed-output"
    )
    assert owned_write_targets(
        command, "weather-missed-opportunity-shadow.service", "OBSERVER"
    ) == ["/tmp/missed-ledger", "/tmp/missed-output", "/tmp/missed-state"]


def test_post_peak_observer_consumes_airport_journal_without_writer_ownership() -> None:
    command = (
        "python observe.py --journal-dir /tmp/airport-journal "
        "--state /tmp/post-peak-state --output-json /tmp/post-peak.json "
        "--output-md /tmp/post-peak.md"
    )
    assert owned_write_targets(
        command,
        "weather-post-peak-upper-no-timing-price-v1.service",
        "OBSERVER",
    ) == ["/tmp/post-peak-state", "/tmp/post-peak.json", "/tmp/post-peak.md"]


def test_legacy_constant_backed_outputs_are_inferred() -> None:
    source = '''
STATE_NAME = "state.json"
REPORT_NAME = "report.json"
SOURCE_NAME = "input.json"
state_path = outputs / STATE_NAME
source_path = outputs / SOURCE_NAME
atomic_json(state_path, state)
atomic_json(outputs / REPORT_NAME, report)
'''
    assert inferred_source_write_targets(source, "python run.py") == [
        "/opt/weather-hunt/new-chat/outputs/report.json",
        "/opt/weather-hunt/new-chat/outputs/state.json",
    ]


def test_live_or_telegram_true_is_broken(tmp_path: Path) -> None:
    script = tmp_path / "observer.py"
    script.write_text("print('safe')\n", encoding="utf-8")
    unit = inspect_unit(
        row(
            "weather-event-shadow.service",
            f"python {script} --output /tmp/out.json",
            ["POLYMETEO_LIVE_TRADING_ENABLED=true"],
        ),
        tmp_path,
    )
    assert unit["evidence_state"] == "BROKEN"
    assert unit["external_side_effects_allowed"] is True


def test_approved_paper_operator_digest_is_explicit_external_observer(tmp_path: Path) -> None:
    script = tmp_path / "publish_paper_operator_digest.py"
    script.write_text("print('notification only')\n", encoding="utf-8")
    unit = inspect_unit(
        row(
            "weather-paper-operator-digest.service",
            f"python {script} --send",
            ["POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED=true"],
        ),
        tmp_path,
    )
    assert unit["role"] == "OBSERVER"
    assert unit["evidence_state"] == "PROVEN"
    assert unit["external_side_effects_allowed"] is True
    assert unit["money_capable"] is False


def test_failed_last_service_result_is_not_false_green(tmp_path: Path) -> None:
    script = tmp_path / "observer.py"
    script.write_text("print('safe')\n", encoding="utf-8")
    unit = inspect_unit(
        {
            **row(
                "weather-event-shadow.service",
                f"python {script} --output /tmp/out.json",
            ),
            "last_result": "oom-kill",
            "exec_main_status": 9,
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "BROKEN"
    assert "last_service_result_oom_kill" in unit["reasons"]
    assert "last_service_exit_status_nonzero" not in unit["reasons"]


def test_recent_kernel_oom_is_not_hidden_by_latest_success(tmp_path: Path) -> None:
    script = tmp_path / "observer.py"
    script.write_text("print('safe')\n", encoding="utf-8")
    report = build_report(
        [{
            **row(
                "weather-event-shadow.service",
                f"python {script} --output /tmp/out.json",
            ),
            "last_result": "success",
            "exec_main_status": 0,
            "recent_kernel_oom_events_24h": 3,
            "memory_peak_bytes": 370_000_000,
            "memory_max_bytes": 524_288_000,
        }],
        tmp_path,
    )

    assert report["status"] == "NO_EVIDENCE"
    assert report["summary"]["recent_kernel_oom_units_24h"] == 1
    assert report["summary"]["recent_kernel_oom_events_24h"] == 3
    assert report["resource_warnings"]["units_with_recent_kernel_oom_24h"] == [
        {
            "service": "weather-event-shadow.service",
            "events": 3,
            "last_result": "success",
            "memory_peak_bytes": 370_000_000,
            "memory_max_bytes": 524_288_000,
        }
    ]


def test_exec_condition_skip_is_not_a_failed_service_result(tmp_path: Path) -> None:
    script = tmp_path / "observer.py"
    script.write_text("print('safe')\n", encoding="utf-8")
    unit = inspect_unit(
        {
            **row(
                "weather-event-shadow.service",
                f"python {script} --output /tmp/out.json",
            ),
            "last_result": "exec-condition",
            "exec_main_status": 0,
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "PROVEN"


def test_multiple_exec_start_commands_keep_all_owned_outputs(tmp_path: Path) -> None:
    first = tmp_path / "score.py"
    second = tmp_path / "observe.py"
    first.write_text("print('score')\n", encoding="utf-8")
    second.write_text("print('observe')\n", encoding="utf-8")
    command_one = f"python {first} --output /tmp/score.json"
    command_two = f"python {second} --output /tmp/economics.json"
    unit = inspect_unit(
        {
            **row("weather-source-aligned-v12-forward-score.service", command_two),
            "all_exec_start": [command_one, command_two],
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "PROVEN"
    assert unit["write_targets"] == ["/tmp/economics.json", "/tmp/score.json"]
    assert unit["entrypoints"] == [str(first), str(second)]
    assert unit["entrypoint_identities"] == [
        {
            "command": command_one,
            "path": str(first),
            "present": True,
            "sha256": hashlib.sha256(first.read_bytes()).hexdigest(),
            "canonical_path": "score.py",
            "canonical_sha256": None,
            "canonical_state": "EXTERNAL_OR_UNCHECKED",
        },
        {
            "command": command_two,
            "path": str(second),
            "present": True,
            "sha256": hashlib.sha256(second.read_bytes()).hexdigest(),
            "canonical_path": "observe.py",
            "canonical_sha256": None,
            "canonical_state": "EXTERNAL_OR_UNCHECKED",
        },
    ]


def test_missing_second_entrypoint_is_visible_per_command(tmp_path: Path) -> None:
    first = tmp_path / "score.py"
    missing = tmp_path / "missing.py"
    first.write_text("print('score')\n", encoding="utf-8")
    command_one = f"python {first} --output /tmp/score.json"
    command_two = f"python {missing} --output /tmp/economics.json"
    unit = inspect_unit(
        {
            **row("weather-source-aligned-v12-forward-score.service", command_two),
            "all_exec_start": [command_one, command_two],
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "NO_EVIDENCE"
    assert unit["entrypoint_identities"][0]["present"] is True
    assert unit["entrypoint_identities"][1]["present"] is False
    assert unit["entrypoint_identities"][1]["sha256"] is None


def test_canonical_manifest_rejects_unregistered_and_mismatched_entrypoints(
    tmp_path: Path,
) -> None:
    matched = tmp_path / "matched.py"
    mismatched = tmp_path / "mismatched.py"
    unknown = tmp_path / "unknown.py"
    matched.write_text("print('matched')\n", encoding="utf-8")
    mismatched.write_text("print('server drift')\n", encoding="utf-8")
    unknown.write_text("print('unknown')\n", encoding="utf-8")
    manifest = {
        "matched.py": hashlib.sha256(matched.read_bytes()).hexdigest(),
        "mismatched.py": hashlib.sha256(b"print('canonical')\n").hexdigest(),
    }

    report = build_report(
        [
            row("weather-event-shadow.service", f"python {matched} --output /tmp/a"),
            row("weather-world-cloud-shadow.service", f"python {mismatched} --output /tmp/b"),
            row("weather-radar-shadow.service", f"python {unknown} --output /tmp/c"),
        ],
        tmp_path,
        manifest,
    )

    units = {unit["service"]: unit for unit in report["units"]}
    assert units["weather-event-shadow.service"]["evidence_state"] == "PROVEN"
    assert units["weather-world-cloud-shadow.service"]["evidence_state"] == "BROKEN"
    assert "entrypoint_hash_mismatch_canonical_manifest" in units[
        "weather-world-cloud-shadow.service"
    ]["reasons"]
    assert units["weather-radar-shadow.service"]["evidence_state"] == "NO_EVIDENCE"
    assert "entrypoint_not_in_canonical_manifest" in units[
        "weather-radar-shadow.service"
    ]["reasons"]
    assert report["summary"]["canonical_entrypoints_matched"] == 1
    assert report["summary"]["canonical_entrypoints_hash_mismatch"] == 1
    assert report["summary"]["canonical_entrypoints_not_registered"] == 1


def test_healthcheck_alarm_is_not_misclassified_as_healthcheck_crash(
    tmp_path: Path,
) -> None:
    script = tmp_path / "healthcheck.py"
    script.write_text("raise SystemExit(2)\n", encoding="utf-8")
    unit = inspect_unit(
        {
            **row(
                "weather-hunt-healthcheck.service",
                f"python {script} --output /tmp/out.json",
            ),
            "last_result": "exit-code",
            "exec_main_status": 2,
        },
        tmp_path,
    )
    assert unit["evidence_state"] == "NO_EVIDENCE"
    assert "monitor_reported_downstream_health_alarm" in unit["reasons"]


def test_dry_run_telegram_observer_is_proven(tmp_path: Path) -> None:
    script = tmp_path / "notify.py"
    script.write_text("print('dry')\n", encoding="utf-8")
    unit = inspect_unit(
        row(
            "weather-price-dislocation-observer.service",
            f"python {script} --dry-run --output /tmp/out.json",
        ),
        tmp_path,
    )
    assert unit["evidence_state"] == "PROVEN"
    assert unit["telegram_dry_run"] is None
    assert unit["external_side_effects_allowed"] is False


def test_executor_authority_separates_master_from_counterfactual(tmp_path: Path) -> None:
    frozen = tmp_path / "degree_transition_shadow_adapter.py"
    isolated = tmp_path / "run_flip_paper_shadow.py"
    frozen.write_text("active_positions = {}\n", encoding="utf-8")
    isolated.write_text("active_positions = {}\n", encoding="utf-8")
    report = build_report(
        [
            row(
                "weather-degree-transition-prospective-shadow.service",
                f"python {frozen} --state /tmp/v9.json",
            ),
            row(
                "weather-flip-paper-shadow.service",
                f"python {isolated} --state /tmp/flip.json",
            ),
        ],
        tmp_path,
    )
    assert report["summary"]["master_ledger_executor_units"] == 1
    assert report["summary"]["isolated_counterfactual_executors"] == 1


def test_health_unit_does_not_wait_for_heavy_strategy_services() -> None:
    unit = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-paper-evidence-health.service"
    ).read_text(encoding="utf-8")
    assert "After=local-fs.target" in unit
    assert "After=weather-" not in unit
    assert "audit_runtime_topology.py" in unit


def test_weatherbuck_v2_is_canonical_and_not_scheduled_continuously() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (root / "deploy/systemd/weather-weatherbuck-v2.service").read_text(
        encoding="utf-8"
    )
    timer = (root / "deploy/systemd/weather-weatherbuck-v2.timer").read_text(
        encoding="utf-8"
    )
    assert "MemoryMax=500M" in service
    assert "MemorySwapMax=0" in service
    assert "OnCalendar=*-*-* *:02:00" in timer
    assert "*:04/5:00" not in timer


def test_heavy_derived_shadow_jobs_use_separate_minutes() -> None:
    root = Path(__file__).resolve().parents[1]
    schedules = {
        "weatherbuck_v2": (
            root / "deploy/systemd/weather-weatherbuck-v2.timer"
        ).read_text(encoding="utf-8"),
        "flip": (
            root / "deploy/systemd/weather-flip-paper-shadow.timer"
        ).read_text(encoding="utf-8"),
        "hybrid": (
            root
            / "deploy/systemd/weather-weatherbuck-market-hybrid.timer"
        ).read_text(encoding="utf-8"),
        "b06": (
            root / "deploy/systemd/weather-b06-source-lag-shadow.timer"
        ).read_text(encoding="utf-8"),
    }

    assert "*:02:00" in schedules["weatherbuck_v2"]
    assert "*:08,38:00" in schedules["flip"]
    assert "*:15,45" in schedules["hybrid"]
    assert "*:17:00" in schedules["b06"]


def test_server68_cpu_relief_keeps_critical_peak_bounded_and_prioritized() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root / "deploy/systemd/weather-peak-timing-shadow.service"
    ).read_text(encoding="utf-8")
    edge_timer = (
        root / "deploy/systemd/weather-edge-lab.timer"
    ).read_text(encoding="utf-8")

    assert "CPUQuota=10%" in service
    assert "MemoryMax=192M" in service
    assert "OnCalendar=*:18,48" in edge_timer
    assert "OnCalendar=*:03,18,33,48" not in edge_timer

    ladder_priority = (
        root
        / "deploy/systemd/weather-temperature-ladder-books.service.d/80-cpu-priority.conf"
    ).read_text(encoding="utf-8")
    assert "CPUQuota=70%" in ladder_priority
    assert "CPUWeight=1000" in ladder_priority
    assert "Nice=0" in ladder_priority
    assert "IOSchedulingClass=best-effort" in ladder_priority


def test_transition_delivery_chain_is_not_scheduled_as_idle_background_work() -> None:
    root = Path(__file__).resolve().parents[1]
    paths = [
        "weather-source-first-seen-reached-trigger-v1.service",
        "weather-station-max-jump-source-bridge-v1.service",
        "weather-station-max-jump-atomic-v1.service",
        "weather-transition-v2-shadow-observer-v1.service",
        "weather-transition-v2-canary1-observer-v1.service",
        "weather-transition-v2-natural-paper-bridge-v1.service",
    ]
    for name in paths:
        unit = (root / "deploy/systemd" / name).read_text(encoding="utf-8")
        assert "Nice=0" in unit
        assert "IOSchedulingClass=idle" not in unit
        assert "CPUWeight=" in unit


def test_resource_growth_radar_has_versioned_external_hash_contract() -> None:
    contract = EXTERNAL_ENTRYPOINT_CONTRACTS[
        "polymeteo-resource-growth-radar.service"
    ]
    assert contract["path"] == "/opt/polymeteo_executor/scripts/resource_growth_radar.py"
    assert len(contract["sha256"]) == 64
    root = Path(__file__).resolve().parents[1]
    script = root / "scripts/resource_growth_radar.py"
    assert script.is_file()
    assert hashlib.sha256(script.read_bytes()).hexdigest() == contract["sha256"]
    unit = (root / "deploy/systemd/polymeteo-resource-growth-radar.service").read_text(
        encoding="utf-8"
    )
    assert contract["path"] in unit
    assert "RestrictAddressFamilies=AF_UNIX" in unit
