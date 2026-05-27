import polymeteo_unified as pm


def test_console_card_mode_defaults_to_operator(monkeypatch):
    monkeypatch.delenv("POLYMETEO_CONSOLE_CARD_MODE", raising=False)

    assert pm._console_card_mode() == "operator"


def test_console_card_mode_allows_full(monkeypatch):
    monkeypatch.setenv("POLYMETEO_CONSOLE_CARD_MODE", "full")

    assert pm._console_card_mode() == "full"


def test_console_reasons_ignore_plain_waiting_confirm_note():
    reasons = pm._console_card_reasons(
        truth_contract={"decision_ladder": "observed", "alert_status": "proxy_observation_only"},
        market_note=" | рынок ждёт confirm",
        distance_to_boundary=4.5,
        forecast_outcome="≥21°C",
        reference_outcome="≥21°C",
    )

    assert reasons == []


def test_console_reasons_surface_source_boundary_and_forecast_changes():
    reasons = pm._console_card_reasons(
        truth_contract={"decision_ladder": "blocked_by_source_mismatch"},
        market_note=" | mismatch 24.0°C / рынок 25.0°C",
        distance_to_boundary=0.25,
        forecast_outcome="25°C",
        reference_outcome="24°C",
    )

    assert reasons == ["source", "boundary", "forecast"]


def test_console_station_card_uses_operator_labels():
    line_1, line_2 = pm._format_console_station_card(
        cfg={"name": "London"},
        temp_str="29.0°C",
        age_str=" (10мин)",
        src_str="✅AVX",
        day_max_str="30.0°C",
        weather_text="ясно",
        status_label="WATCH",
        reference_outcome="30°C",
        forecast_outcome="31°C",
        distance_str="0.40°C",
        reasons=["boundary", "forecast"],
        market_note=" | рынок ждёт confirm",
    )

    assert line_1 == "  [WATCH] London | T=29.0°C (10мин) ✅AVX | MAX=30.0°C | ясно"
    assert "bucket: 30°C | forecast: 31°C | boundary: 0.40°C | why: boundary, forecast" in line_2
    assert "note: рынок ждёт confirm" in line_2
    assert "Кандидат" not in line_2
    assert "Исход" not in line_2


def test_console_operator_cards_do_not_need_os_module_state(monkeypatch):
    monkeypatch.setenv("POLYMETEO_CONSOLE_CARD_MODE", "unexpected")

    assert pm._console_card_mode() == "operator"
