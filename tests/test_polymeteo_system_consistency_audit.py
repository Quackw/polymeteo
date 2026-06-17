from __future__ import annotations

from pathlib import Path

from scripts import polymeteo_system_consistency_audit as audit


def test_audit_health_treats_running_cycle_with_recent_success_as_active(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "polymeteo_healthcheck.txt").write_text(
        "\n".join(
            [
                "2026-06-17T03:44:09+00:00",
                "status=ok",
                "stations=KMIA,OPKC",
                "last_successful_cycle_at=2026-06-17T03:43:22+00:00",
                "cycle_status=running",
                "cycle_age_seconds=658",
                "failed_cities=",
                "partial_cities=",
                "stale_cities=",
                "failed_sources=",
                "stale_sources=",
                "degraded_endpoints=",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        audit,
        "utc_now",
        lambda: audit.datetime.fromisoformat("2026-06-17T03:44:30+00:00"),
    )

    findings: list[audit.Finding] = []
    stations = audit.audit_health(findings)

    assert stations == ["KMIA", "OPKC"]
    assert findings == [
        audit.Finding(
            severity="info",
            area="runtime",
            status="active_cycle",
            detail="status=ok, cycle=running, age=658s, last_success_age=68s, stations=2",
            next_action="keep monitoring active cycle",
        )
    ]


def test_write_reports_includes_machine_readable_summary(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(audit, "OUT_JSON", tmp_path / "audit.json")
    monkeypatch.setattr(audit, "OUT_MD", tmp_path / "audit.md")
    monkeypatch.setattr(audit, "OUT_CSV", tmp_path / "audit.csv")

    payload = audit.write_reports(
        [
            audit.Finding(
                severity="warning",
                area="runtime",
                status="degraded",
                detail="cycle age high",
                next_action="inspect runtime cycle",
            ),
            audit.Finding(
                severity="info",
                area="telegram",
                status="ok",
                detail="no send errors",
                next_action="ok",
            ),
        ]
    )

    assert payload["status"] == "guarded_ok"
    assert payload["summary"] == {
        "overall_status": "guarded_ok",
        "severity_counts": {"warning": 1, "info": 1},
        "critical_findings": 0,
        "warning_findings": 1,
        "info_findings": 1,
        "critical_areas": [],
        "warning_areas": ["runtime"],
        "next_action": "inspect runtime cycle",
    }
    assert (tmp_path / "audit.json").exists()
    assert (tmp_path / "audit.md").exists()
    assert (tmp_path / "audit.csv").exists()


def test_write_reports_summary_is_clean_when_only_info(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(audit, "REPORT_DIR", tmp_path)
    monkeypatch.setattr(audit, "OUT_JSON", tmp_path / "audit.json")
    monkeypatch.setattr(audit, "OUT_MD", tmp_path / "audit.md")
    monkeypatch.setattr(audit, "OUT_CSV", tmp_path / "audit.csv")

    payload = audit.write_reports(
        [
            audit.Finding(
                severity="info",
                area="runtime",
                status="ok",
                detail="cycle ok",
                next_action="ok",
            )
        ]
    )

    assert payload["summary"]["overall_status"] == "ok"
    assert payload["summary"]["next_action"] == "no system consistency action needed"
