from __future__ import annotations

from scripts import polymeteo_source_upgrade_package as package
from scripts import polymeteo_source_upgrade_package_inputs as inputs


def test_source_upgrade_input_helpers_are_available_from_helper_and_orchestrator() -> None:
    assert inputs.build_source_freshness_outputs.__name__ == "build_source_freshness_outputs"
    assert inputs.ensure_backfilled_verification_rows.__name__ == "ensure_backfilled_verification_rows"
    assert package.build_source_freshness_outputs is inputs.build_source_freshness_outputs
    assert package.ensure_backfilled_verification_rows is inputs.ensure_backfilled_verification_rows
