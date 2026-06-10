from __future__ import annotations

import importlib


WRAPPER_TARGETS = {
    "project_ankara_manual_pilot_policy": "experiments.project_ankara_manual_pilot_policy",
    "project_ankara_pilot_log": "experiments.project_ankara_pilot_log",
    "project_ankara_recent_archive_repair": "legacy.project_ankara_recent_archive_repair",
    "project_ankara_settlement_refresh": "legacy.project_ankara_settlement_refresh",
    "project_fix_next_cities": "legacy.project_fix_next_cities",
    "project_moscow_live_archive": "legacy.project_moscow_live_archive",
    "project_night_evidence_autopilot": "experiments.project_night_evidence_autopilot",
    "project_paris_dual_readiness": "legacy.project_paris_dual_readiness",
    "project_paris_tmin_evidence_refresh": "legacy.project_paris_tmin_evidence_refresh",
    "project_paris_tmin_forecast_calibration": "legacy.project_paris_tmin_forecast_calibration",
    "project_paris_tmin_market": "legacy.project_paris_tmin_market",
    "project_paris_tmin_market_intelligence": "legacy.project_paris_tmin_market_intelligence",
    "project_paris_tmin_settlement_verification": "legacy.project_paris_tmin_settlement_verification",
    "project_paris_tmin_telegram": "legacy.project_paris_tmin_telegram",
}


def public_exports(module) -> set[str]:
    return {name for name in dir(module) if not name.startswith("_")}


def test_root_compatibility_wrappers_reexport_canonical_modules() -> None:
    for wrapper_name, target_name in WRAPPER_TARGETS.items():
        wrapper = importlib.import_module(wrapper_name)
        target = importlib.import_module(target_name)
        wrapper_exports = set(getattr(wrapper, "__all__", public_exports(wrapper)))

        assert wrapper_exports, wrapper_name
        for name in sorted(wrapper_exports):
            assert hasattr(target, name), f"{target_name}.{name}"
            assert getattr(wrapper, name) is getattr(target, name), f"{wrapper_name}.{name}"
