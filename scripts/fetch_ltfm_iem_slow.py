from __future__ import annotations

import csv
import os
import subprocess
import time
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data/raw/iem_metar"
START = date(2023, 1, 1)
END = date(2026, 4, 28)
SLEEP_SECONDS = float(os.environ.get("LTFM_FETCH_SLEEP", "8"))
FINAL_PATH = RAW_DIR / "ltfm_iem_2023_2026.csv"
STATUS_PATH = RAW_DIR / "ltfm_iem_slow_fetch_status.csv"


def month_starts(start: date, end: date) -> list[date]:
    months: list[date] = []
    current = date(start.year, start.month, 1)
    while current < end:
        months.append(current)
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    return months


def next_month(day: date) -> date:
    if day.month == 12:
        return date(day.year + 1, 1, 1)
    return date(day.year, day.month + 1, 1)


def url_for(start: date, end: date) -> str:
    return (
        "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?"
        "station=LTFM"
        "&data=tmpc&data=dwpc&data=mslp&data=sknt&data=drct&data=vsby"
        "&data=skyc1&data=skyc2&data=skyc3&data=metar"
        f"&year1={start.year}&month1={start.month}&day1={start.day}"
        f"&year2={end.year}&month2={end.month}&day2={end.day}"
        "&tz=Etc/UTC&format=onlycomma&latlon=no&elev=no&missing=empty"
        "&trace=null&direct=no&report_type=1&report_type=2"
    )


def valid_csv(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 100:
        return False
    head = path.read_text(encoding="utf-8", errors="replace")[:200]
    return head.startswith("station,valid,") and "Too many requests" not in head


def fetch_month(month: date) -> dict[str, str]:
    end = min(next_month(month), END)
    out = RAW_DIR / f"ltfm_iem_{month.year}_{month.month:02d}.csv"
    if valid_csv(out):
        return {"month": month.isoformat(), "status": "cached", "path": str(out), "rows": str(count_rows(out))}
    cmd = ["curl", "-L", "-o", str(out), url_for(month, end)]
    proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=120)
    status = "downloaded" if valid_csv(out) else "failed_or_rate_limited"
    return {
        "month": month.isoformat(),
        "status": status,
        "path": str(out),
        "rows": str(count_rows(out) if valid_csv(out) else 0),
        "stderr_tail": proc.stderr[-180:].replace("\n", " "),
    }


def count_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return max(0, sum(1 for _ in handle) - 1)


def combine(monthly_paths: list[Path]) -> int:
    rows_written = 0
    header: list[str] | None = None
    with FINAL_PATH.open("w", encoding="utf-8", newline="") as out_handle:
        writer: csv.writer | None = None
        for path in monthly_paths:
            if not valid_csv(path):
                continue
            with path.open("r", encoding="utf-8", newline="") as in_handle:
                reader = csv.reader(in_handle)
                current_header = next(reader, None)
                if current_header is None:
                    continue
                if header is None:
                    header = current_header
                    writer = csv.writer(out_handle)
                    writer.writerow(header)
                if current_header != header or writer is None:
                    continue
                for row in reader:
                    writer.writerow(row)
                    rows_written += 1
    return rows_written


def write_status(rows: list[dict[str, str]]) -> None:
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fields = ["month", "status", "path", "rows", "stderr_tail"]
    with STATUS_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    status_rows: list[dict[str, str]] = []
    months = month_starts(START, END)
    for index, month in enumerate(months):
        result = fetch_month(month)
        status_rows.append(result)
        write_status(status_rows)
        print(f"{result['month']} {result['status']} rows={result.get('rows', '0')}", flush=True)
        if result["status"] == "failed_or_rate_limited":
            print("stopping after rate-limit/failed month; partial cache preserved", flush=True)
            break
        if index < len(months) - 1:
            time.sleep(SLEEP_SECONDS)
    valid_paths = [RAW_DIR / f"ltfm_iem_{month.year}_{month.month:02d}.csv" for month in months]
    rows = combine(valid_paths)
    print(f"combined_rows={rows} output={FINAL_PATH}", flush=True)


if __name__ == "__main__":
    main()
