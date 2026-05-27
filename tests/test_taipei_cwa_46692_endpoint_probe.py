from __future__ import annotations

from scripts.probe_taipei_cwa_46692_endpoint import parse_current_24h


def test_parse_current_24h_extracts_station_and_temperature_range() -> None:
    html = """
    <tr data-cstname="臺北" data-estname="Taipei" data-countyid="63">
      <th scope="row" headers="time" class="is_show">05/27<br class="visible-md"> 13:00</th>
      <td headers="temp" class="is_show"><span class="tem-C is-active">37.2</span></td>
    </tr><tr>
      <th scope="row" headers="time" class="is_show">05/27<br class="visible-md"> 12:50</th>
      <td headers="temp" class="is_show"><span class="tem-C is-active">36.8</span></td>
    </tr>
    """

    parsed = parse_current_24h(html)

    assert parsed["station_name"] == "Taipei"
    assert parsed["row_count"] == 2
    assert parsed["max_temp_c"] == 37.2
    assert parsed["min_temp_c"] == 36.8
