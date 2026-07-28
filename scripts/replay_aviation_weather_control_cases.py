#!/usr/bin/env python3
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from core.aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather
except ModuleNotFoundError:
    from aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather


BASE = dict(
    observed_at_utc="2026-07-23T12:00:00Z", source_cutoff_utc="2026-07-23T12:00:00Z",
    source_age_minutes=3, current_temp_c=25, observed_max_c=25, remaining_gain_c=.8,
    trend_30m_c=.4, cloud_category="FEW", shortwave_wm2=700,
    clear_sky_shortwave_wm2=850, humidity_pct=45, dew_point_c=12,
    wind_speed_kt=7, precip_mm_h=0, cape_jkg=100, lifted_index=2,
    t850_c=14, minutes_to_window_end=90,
)


def case(city, icao, expected, **changes):
    payload = dict(BASE, city=city, icao=icao, local_date="2026-07-23")
    payload.update(changes)
    result = evaluate_aviation_weather(AviationWeatherSnapshot(**payload))
    return {"pass": result.verdict == expected, "expected": expected, "actual": result.verdict,
            "gate": result.recommended_gate, "blocks": result.hard_blocks}


def main():
    cases = {
        "Moscow continuation": case("Moscow", "UUWW", "HEATING_CONTINUES"),
        "Ankara continuation": case("Ankara", "LTAC", "HEATING_CONTINUES", humidity_pct=30, dew_point_c=8),
        "Kuala Lumpur storm cap": case("Kuala Lumpur", "WMKK", "COOLING_STARTED",
            humidity_pct=91, dew_point_c=29, precip_mm_h=2, phenomena=("TSRA",),
            trend_30m_c=-.5, current_temp_c=31, observed_max_c=32),
        "Taipei convection risk": case("Taipei", "RCTP", "HEATING_LIMITED",
            cape_jkg=1800, lifted_index=-3, humidity_pct=86, dew_point_c=27,
            remaining_gain_c=.3, trend_30m_c=0),
        "Istanbul sea breeze": case("Istanbul", "LTFM", "COOLING_STARTED",
            sea_breeze_arrived=True, trend_30m_c=-.4, current_temp_c=27, observed_max_c=27.7),
        "Helsinki cloud cap": case("Helsinki", "EFHK", "HEATING_LIMITED",
            cloud_category="OVC", low_cloud_pct=90, shortwave_wm2=150,
            trend_30m_c=0, remaining_gain_c=.3),
        "Denver dry heating": case("Denver", "KBKF", "HEATING_CONTINUES",
            current_temp_c=31, observed_max_c=31, humidity_pct=22, dew_point_c=4,
            t850_c=17, shortwave_wm2=760),
    }
    output = {
        "schema_version": "aviation_weather_control_replay_v1",
        "replay_only": True, "prospective_sample": False,
        "passed": sum(row["pass"] for row in cases.values()), "total": len(cases),
        "cases": cases,
        "safety": {"orders_sent": False, "telegram_sent": False,
                   "risk_limits_changed": False, "live_flags_changed": False},
    }
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    raise SystemExit(0 if output["passed"] == output["total"] else 1)


if __name__ == "__main__":
    main()
