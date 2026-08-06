"""Parsers for finalized Hong Kong Observatory climate history.

The ordinary Daily Extract can be published before the last day of a month
and then remain incomplete.  HKO's later monthly meteorological report is an
independent official final source for the missing day.  This module keeps the
fallback narrow: it accepts only a report whose year/month and HKO station
identity are explicit in the payload.
"""

from __future__ import annotations

import calendar
import json
import math
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any


DAILY_EXTRACT_URL = (
    "https://www.weather.gov.hk/cis/dailyExtract/"
    "dailyExtract_{year}{month:02d}.xml"
)
MONTHLY_METEOROLOGICAL_REPORT_URL = (
    "https://www.weather.gov.hk/wxinfo/pastwx/metob{year}{month:02d}.htm"
)
HKO_FINAL_SOURCE_CONTRACT_VERSION = "hko_final_sources_v2_monthly_fallback"


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_daily_extract(raw_json: str, target_date: date) -> float | None:
    payload = json.loads(raw_json)
    for month in payload.get("stn", {}).get("data", []):
        if int(month.get("month", -1)) != target_date.month:
            continue
        for row in month.get("dayData", []):
            if not isinstance(row, list) or len(row) < 3:
                continue
            day = str(row[0]).strip()
            if day.isdigit() and int(day) == target_date.day:
                return _number(row[2])
    return None


class _TableRows(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[dict[str, Any]]] = []
        self._row: list[dict[str, Any]] | None = None
        self._cell: dict[str, Any] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "tr":
            self._row = []
        elif tag.lower() in {"td", "th"} and self._row is not None:
            self._cell = {"attrs": dict(attrs), "text": []}

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell["text"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"td", "th"} and self._cell is not None:
            self._cell["text"] = " ".join(
                " ".join(self._cell["text"]).split()
            )
            if self._row is not None:
                self._row.append(self._cell)
            self._cell = None
        elif tag.lower() == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None
            self._cell = None


def parse_monthly_meteorological_report(
    raw_html: str,
    target_date: date,
) -> dict[str, Any] | None:
    """Return the finalized HKO row for ``target_date`` from ``metob``.

    The parser deliberately rejects a wrong month/year or a table that does
    not identify Hong Kong Observatory.  It never derives a result from the
    market payout or from a nearby regional/airport station.
    """

    month_name = calendar.month_name[target_date.month]
    if not re.search(
        rf"\b{re.escape(month_name)}\s+{target_date.year}\b",
        raw_html,
        flags=re.IGNORECASE,
    ):
        return None
    if not re.search(
        r"Hong(?:\s|&nbsp;|&#160;)+Kong(?:\s|&nbsp;|&#160;)+Observatory",
        raw_html,
        flags=re.IGNORECASE,
    ):
        return None

    parser = _TableRows()
    parser.feed(raw_html)
    target_id = f"d{target_date.day}"
    for row in parser.rows:
        date_cell = next(
            (
                cell
                for cell in row
                if str(cell["attrs"].get("id") or "") == target_id
                and str(cell.get("text") or "").strip() == str(target_date.day)
            ),
            None,
        )
        if date_cell is None:
            continue
        values: dict[str, Any] = {}
        for cell in row:
            headers = set(str(cell["attrs"].get("headers") or "").split())
            for field in ("pp", "tma", "tme", "tmi", "dp", "rh", "ca", "rf"):
                if field in headers:
                    values[field] = str(cell.get("text") or "").strip()
        maximum = _number(values.get("tma"))
        if maximum is None:
            return None
        return {
            "date": target_date.isoformat(),
            "station": "HKO",
            "station_name": "Hong Kong Observatory",
            "maximum_temp_c": maximum,
            "mean_temp_c": _number(values.get("tme")),
            "minimum_temp_c": _number(values.get("tmi")),
            "mean_dew_point_c": _number(values.get("dp")),
            "mean_relative_humidity_pct": _number(values.get("rh")),
            "mean_cloud_amount_pct": _number(values.get("ca")),
            "total_rainfall_mm": _number(values.get("rf")),
            "mean_pressure_hpa": _number(values.get("pp")),
            "source_finalized": True,
        }
    return None
