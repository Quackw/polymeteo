from datetime import datetime, timezone

from scripts.full_project_audit_outputs import render_audit_readme, render_final_summary


def test_render_audit_readme_lists_artifacts_and_guardrail():
    text = render_audit_readme(datetime(2026, 6, 11, 6, 0, tzinfo=timezone.utc))
    assert "# Wearher / Polymeteo Full Audit" in text
    assert "`09_final_summary.md`" in text
    assert "Guardrail:" in text


def test_render_final_summary_includes_component_table_and_verdict():
    text = render_final_summary(
        code={"env_missing": set(), "monitoring_rows": [], "missing_local_imports": []},
        tests={"status": "PASS", "mode": "operator", "ran": 12},
        deps={"missing_from_req": [], "ltac_missing_from_main": []},
        docs={"missing_refs": [], "docs": 5},
        prod={"systemd_results": [("runner", True)]},
    )
    assert "## Component Table" in text
    assert "| Главный бот |" in text
    assert "## Verdict" in text
    assert "Можно деплоить как runtime/monitoring версию" in text
