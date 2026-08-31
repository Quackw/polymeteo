from __future__ import annotations

import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "architecture_hygiene_v1", ROOT / "work/audit_architecture_hygiene_v1.py"
)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def host(**overrides):
    value = {
        "host": "server68",
        "active_code_root": "/opt/weather-hunt/releases/current",
        "expected_code_root": "/opt/weather-hunt/new-chat",
        "active_code_root_valid": True,
        "runtime_identity_status": "PROVEN",
        "units": [],
        "cron": [],
        "files": [],
        "releases": [],
        "timer_events": [],
    }
    value.update(overrides)
    return value


def audit(*hosts):
    return MODULE.audit_inventory({"hosts": list(hosts)})


def codes(report):
    return {(row["severity"], row["code"]) for row in report["findings"]}


def unit(name, **overrides):
    value = {
        "name": name,
        "active": True,
        "canonical": True,
        "retired": False,
        "command": f"python /opt/weather-hunt/new-chat/work/{name}.py",
        "entrypoint": f"/opt/weather-hunt/new-chat/work/{name}.py",
        "reads": [],
        "writes": [],
        "starts": [],
        "depends_on": [],
        "generation_contract_status": "PROVEN",
        "money_capable": False,
    }
    value.update(overrides)
    return value


def test_shared_writer_is_red():
    report = audit(
        host(
            units=[
                unit("one", writes=["/state/shared.json"]),
                unit("two", writes=["/state/shared.json"]),
            ]
        )
    )
    assert ("RED", "SHARED_WRITER") in codes(report)


def test_generation_mismatch_is_red():
    report = audit(
        host(
            units=[
                unit(
                    "mixed",
                    reads=["/a/latest.json", "/b/latest.json"],
                    generation_contract_status="MISMATCH",
                )
            ]
        )
    )
    assert ("RED", "GENERATION_CONTRACT_MISMATCH") in codes(report)


def test_closeout_only_entry_dependency_is_red():
    report = audit(
        host(
            units=[
                unit(
                    "closeout",
                    command="python closeout.py --closeout-only",
                    lifecycle_mode="CLOSEOUT_ONLY",
                    hard_conditions=[
                        "/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json"
                    ],
                )
            ]
        )
    )
    assert ("RED", "CLOSEOUT_ENTRY_DEPENDENCY") in codes(report)


def test_cron_systemd_duplicate_is_detected():
    entrypoint = "/opt/weather-hunt/new-chat/work/job.py"
    report = audit(
        host(
            units=[unit("job", entrypoint=entrypoint, writes=["/state/job.json"])],
            cron=[
                {
                    "id": "root-cron:1",
                    "active": True,
                    "canonical": True,
                    "command": f"python {entrypoint} --output /state/job.json",
                    "entrypoint": entrypoint,
                    "writes": ["/state/job.json"],
                }
            ],
        )
    )
    assert ("RED", "DUPLICATE_SCHEDULER") in codes(report)
    assert ("RED", "SHARED_WRITER") in codes(report)


def test_stale_active_code_root_is_red():
    report = audit(host(active_code_root_valid=False))
    assert ("RED", "STALE_ACTIVE_CODE_ROOT") in codes(report)


def test_clean_runtime_has_no_false_red():
    report = audit(
        host(
            units=[
                unit(
                    "source",
                    reads=["/snapshot/generation-1.json"],
                    writes=["/state/source.json"],
                    lifecycle_mode="SHADOW_ONLY",
                    pinned_inputs=True,
                ),
                unit(
                    "closeout",
                    command="python closeout.py --closeout-only",
                    entrypoint="/opt/weather-hunt/new-chat/work/closeout.py",
                    reads=["/state/existing_positions.json"],
                    writes=["/state/closeout.json"],
                    lifecycle_mode="CLOSEOUT_ONLY",
                    closeout_guard_proven=True,
                ),
            ]
        ),
        host(
            host="server174",
            active_code_root="/opt/polymeteo_releases/r1",
            expected_code_root="/opt/polymeteo_releases/current",
            units=[
                unit(
                    "compute",
                    entrypoint="/srv/weather-compute/app/run.py",
                    reads=["/srv/weather-compute/incoming/request.json"],
                    writes=["/srv/weather-compute/ready/result.json"],
                )
            ],
        ),
    )
    assert report["overall_severity"] == "INFO"
    assert not [row for row in report["findings"] if row["severity"] == "RED"]


def test_credentials_are_redacted_from_reportable_commands():
    command = "collector --token abc123 API_KEY=xyz789 --password hunter2"
    redacted = MODULE.redact(command)
    assert "abc123" not in redacted
    assert "xyz789" not in redacted
    assert "hunter2" not in redacted
    assert redacted.count("<redacted>") == 3
