from scripts import asian_history_scraper as scraper


def test_base_config_repair_targets_are_registered() -> None:
    expected = {
        "CYYZ": ("America/Toronto", "ON_ASOS"),
        "KBKF": ("America/Denver", "CO_ASOS"),
        "KSFO": ("America/Los_Angeles", "CA_ASOS"),
        "ZGGG": ("Asia/Shanghai", "CN__ASOS"),
        "ZUCK": ("Asia/Shanghai", "CN__ASOS"),
    }
    for icao, (tz_name, primary_network) in expected.items():
        target = scraper.TARGETS[icao]
        assert target.tz_name == tz_name
        assert target.networks[0] == primary_network
