from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_service_is_paper_only_offline_and_writes_only_its_output() -> None:
    service = (
        ROOT / "deploy/systemd/weather-operator-paper-portfolio-v1.service"
    ).read_text()

    assert "build_operator_paper_portfolio_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "ReadOnlyPaths=/opt/weather-hunt/new-chat/core" in service
    assert "station_jump_transition_lifecycle_v1/latest.json" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/operator_paper_portfolio_v1" in service
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor" in service
    assert "TELEGRAM" not in service
    assert "LIVE_TRADING" not in service
    assert "ORDER" not in service.upper()


def test_airport_success_chains_operator_board_without_formula_change() -> None:
    dropin = (
        ROOT
        / "deploy/systemd/weather-airport-degree-transition-shadow-v1.service.d"
        / "80-operator-paper-portfolio-chain.conf"
    ).read_text()

    assert dropin.strip().endswith(
        "OnSuccess=weather-operator-paper-portfolio-v1.service"
    )


def test_tmpfiles_exist_but_primary_chat_cannot_read_experimental_portfolio() -> None:
    tmpfiles = (
        ROOT / "deploy/tmpfiles/weather-operator-paper-portfolio-v1.conf"
    ).read_text()
    digest = (
        ROOT / "deploy/systemd/weather-paper-operator-digest.service"
    ).read_text()

    assert "outputs/operator_paper_portfolio_v1" in tmpfiles
    assert "weather-operator-paper-portfolio-v1.service" not in digest
    assert "outputs/operator_paper_portfolio_v1" not in digest
