"""Build training rows and sampled heating targets with one capture scan.

This preserves the v1 selection and target semantics while avoiding a second
decompression pass over the recorder database.
"""
import collections
import gzip
import hashlib
import json
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, time
from pathlib import Path
from zoneinfo import ZoneInfo

from core.ten_city_heating_targets_v1 import derive
from work.build_ten_city_training_table_v1 import build
from work.record_ten_city_weather_validation_v2 import ZONES


def clock(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _capture_temperatures(capture, received, series, conflicts, current):
    known = clock(received)
    for event in capture["events"]:
        station = event["icao"]
        field = (
            ((event.get("weather") or {}).get("heating_inputs") or {})
            .get("fields", {})
            .get("temperature_c")
            or {}
        )
        try:
            observed = clock(field["observed_at_utc"])
            source_received = clock(field["received_at_utc"])
            captured = clock(event["captured_at_utc"])
            value = field["value"]
            source = field["source"]
            if not (
                field["station"] == station
                and source
                and observed <= source_received <= captured <= known
                and isinstance(value, (float, int))
                and not isinstance(value, bool)
            ):
                continue
            day = observed.astimezone(ZoneInfo(ZONES[station])).date().isoformat()
            if day != event["local_date"]:
                continue
            key = (station, day, source)
            stamp = observed.isoformat()
            if stamp in series[key] and series[key][stamp]["temperature_c"] != value:
                conflicts.add(key)
            series[key].setdefault(
                stamp,
                {
                    "observed_at": stamp,
                    "known_at": max(source_received, known).isoformat(),
                    "temperature_c": value,
                },
            )
            current[(station, day, captured.isoformat())] = (source, stamp)
        except (KeyError, ValueError, TypeError):
            continue


def _sampled_target(row, series, conflicts, current, asof):
    key = (row["station"], row["day"], clock(row["cutoff"]).isoformat())
    origin = current.get(key)
    target = {"status": "NO_SAME_SOURCE_FUTURE_SERIES", "continuous_daily_peak_proven": False}
    if not origin:
        return target, False
    source, stamp = origin
    source_key = (row["station"], row["day"], source)
    past = series[source_key][stamp]
    future = [x for x in series[source_key].values() if clock(x["observed_at"]) > clock(row["cutoff"])]
    if not future or source_key in conflicts:
        return target, False
    peak = max(future, key=lambda x: (x["temperature_c"], -clock(x["observed_at"]).timestamp()))
    target.update(
        status="SAMPLED_FUTURE_TARGET_ONLY",
        source=source,
        future_sample_max_c=peak["temperature_c"],
        gain_above_current_c=max(0, peak["temperature_c"] - past["temperature_c"]),
        sampled_future_peak_at=peak["observed_at"],
        samples=len(future),
        last_observation=max(x["observed_at"] for x in future),
        target_available_at=max(x["known_at"] for x in future),
        complete_day_proven=False,
    )
    cutoff = clock(row["cutoff"])
    end = datetime.combine(
        datetime.fromisoformat(row["day"]).date() + timedelta(days=1),
        time(),
        ZoneInfo(ZONES[row["station"]]),
    )
    points = sorted(clock(x["observed_at"]) for x in future)
    gaps = (
        [(points[0] - cutoff).total_seconds()]
        + [(b - a).total_seconds() for a, b in zip(points, points[1:])]
        + [(end - points[-1]).total_seconds()]
    )
    max_gap = max(gaps)
    target.update(
        local_day_ended=bool(asof and asof >= end),
        max_unobserved_gap_seconds=max_gap,
        sampled_window_coverage_pass=bool(asof and asof >= end and max_gap <= 2100),
        coverage_policy="ended_local_day_max_gap_35min_sampling_only",
    )
    return target, True


def ordered_payloads(db, table):
    """Sort small row keys, never the compressed payloads (over 100 MB)."""
    if table not in ('captures', 'outcomes'):
        raise ValueError('INVALID_TABLE')
    order = 'received,id' if table == 'captures' else 'received'
    keys = db.execute(f'SELECT rowid,received FROM {table} ORDER BY {order}').fetchall()
    for rowid, received in keys:
        body = db.execute(f'SELECT body FROM {table} WHERE rowid=?', (rowid,)).fetchone()[0]
        yield received, body



def compact_input(table, value):
    """Retain exactly the fields read by build, label_for and sampled targets."""
    if table == 'captures':
        events=[]
        for event in value['events']:
            item={k:event[k] for k in ('icao','local_date','captured_at_utc') if k in event}
            item['weather']={'heating_inputs':(event.get('weather') or {}).get('heating_inputs')}
            model=event.get('model') or {}
            item['model']={k:model[k] for k in ('forecast_mean_c','mean_true_tmax_c','forecast_run_provenance') if k in model}
            item['settlement_contract']=event.get('settlement_contract')
            events.append(item)
        return {k:value[k] for k in ('received_at','source_sha256')} | {'events':events}
    fields=('status','source_finalized','station_aligned','date_aligned','station','market_date',
            'settlement_source_identity_status','collected_at_utc','source_payload_sha256',
            'official_daily_max_c','source_url','official_source_family','source_kind')
    result={}
    for key,passport in value.items():
        if not passport:
            result[key]=passport
            continue
        item={k:passport[k] for k in fields if k in passport}
        detail=passport.get('source_detail') or {}
        item['source_detail']={k:detail[k] for k in ('first_daily_max_observation_utc',) if k in detail}
        result[key]=item
    return result


class CompactCache:
    """Rebuildable, content-addressed input cache. Never caches computed targets."""
    def __init__(self, path):
        self.db=None
        self.pending=0
        if path is None:return
        root=Path(__file__).parents[1]
        dependencies=[Path(__file__),root/'work/build_ten_city_training_table_v1.py',
                      root/'core/ten_city_context_validation_v1.py']
        namespace=hashlib.sha256(b''.join(p.read_bytes() for p in dependencies)).hexdigest()
        self.namespace=namespace
        self.db=sqlite3.connect(path)
        self.db.execute('PRAGMA max_page_count=16384')  # 64 MiB with default 4 KiB pages.
        self.db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, body BLOB, sha TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS metadata (namespace TEXT)')
        old=self.db.execute('SELECT namespace FROM metadata').fetchone()
        if old != (namespace,):
            self.db.execute('DELETE FROM cache')
            self.db.execute('DELETE FROM metadata')
            self.db.execute('INSERT INTO metadata VALUES (?)',(namespace,))
            self.db.commit()

    def decode(self, table, blob):
        if self.db is None:return json.loads(gzip.decompress(blob))
        key=table+':'+hashlib.sha256(blob).hexdigest()
        cached=self.db.execute('SELECT body,sha FROM cache WHERE key=?',(key,)).fetchone()
        if cached and hashlib.sha256(cached[0]).hexdigest()==cached[1]:
            return json.loads(gzip.decompress(cached[0]))
        value=compact_input(table,json.loads(gzip.decompress(blob)))
        body=gzip.compress(json.dumps(value,allow_nan=True).encode(),compresslevel=1,mtime=0)
        self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',
                        (key,body,hashlib.sha256(body).hexdigest()))
        self.pending+=1
        if self.pending>=16:
            self.db.commit();self.pending=0
        return value

    def close(self):
        if self.db:
            self.db.commit();self.db.close()


def export_with_targets(database: Path, out: Path, selection="first_usable", cache_path=None):
    if selection not in ("first_seen", "first_usable"):
        raise ValueError("INVALID_SELECTION")
    out.mkdir(parents=True, exist_ok=False)
    seen = set()
    skipped = Counter()
    counts = Counter()
    eligible = Counter()
    issues = Counter()
    dates = {station: set() for station in ZONES}
    rows = []
    series = collections.defaultdict(dict)
    conflicts = set()
    current = {}

    cache=CompactCache(cache_path)
    try:
      return _export(database,out,selection,cache)
    finally:
      cache.close()


def _export(database,out,selection,cache):
    seen=set();skipped=Counter();counts=Counter();eligible=Counter();issues=Counter()
    dates={station:set() for station in ZONES};rows=[]
    series=collections.defaultdict(dict);conflicts=set();current={}
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        latest = {}
        received_by_key = {}
        outcome_received = []
        for received, blob in ordered_payloads(db, "outcomes"):
            outcome_received.append(received)
            for key, passport in cache.decode("outcomes",blob).items():
                latest[key] = passport
                received_by_key[key] = received
        if not outcome_received:
            raise ValueError("OUTCOMES_MISSING")
        outcome = {"received": max(outcome_received), "passports": latest}
        asof = clock(outcome["received"])
        for received, blob in ordered_payloads(db, "captures"):
            capture = cache.decode("captures",blob)
            _capture_temperatures(capture, received, series, conflicts, current)
            for row in build({"captures": [capture], "outcomes": [outcome]}):
                key = (row["station"], row["day"], row["hour"])
                if key in seen:
                    continue
                if selection == "first_usable" and (
                    any(issue != "TARGET_FAMILY_MISMATCH" for issue in row["issues"])
                    or not row["predictions"]
                ):
                    skipped[row["station"]] += 1
                    continue
                seen.add(key)
                counts[row["station"]] += 1
                issues.update(row["issues"])
                if row["target"]:
                    row["target"]["archived_received_at_utc"] = received_by_key.get(
                        row["station"] + "|" + row["day"]
                    )
                if row["training_eligible"]:
                    eligible[row["station"]] += 1
                    dates[row["station"]].add(row["day"])
                row["derived_targets"] = derive(row)
                row["cohort"] = selection
                rows.append(row)

    sampled_targets = 0
    coverage_pass_rows = 0
    with (out / "training_rows.jsonl").open("w") as training, (out / "heating_rows.jsonl").open("w") as heating:
        for row in rows:
            training.write(json.dumps(row, allow_nan=False) + "\n")
            target, sampled = _sampled_target(row, series, conflicts, current, asof)
            row["sampled_heating_target"] = target
            heating.write(json.dumps(row, allow_nan=False) + "\n")
            sampled_targets += int(sampled)
            coverage_pass_rows += int(bool(target.get("sampled_window_coverage_pass")))

    report = {
        "schema_version": "ten_city_training_snapshot_export_v1",
        "rows": sum(counts.values()),
        "cities": [
            {
                "station": station,
                "rows": counts[station],
                "eligible": eligible[station],
                "eligible_dates": sorted(dates[station]),
            }
            for station in ZONES
        ],
        "issues": dict(issues),
        "heldout_validation": False,
        "weights_deployed": False,
        "source_database_sha256": hashlib.file_digest(database.open("rb"), "sha256").hexdigest(),
        "target": "saved_finalized_source_temperature_not_automatic_market_payout",
        "selection": selection,
        "skipped_unusable_snapshots": dict(skipped),
        "heating": {
            "rows": len(rows),
            "sampled_targets": sampled_targets,
            "continuous_peak_targets": 0,
            "weights_deployed": False,
        },
        "coverage_pass_rows": coverage_pass_rows,
    }
    (out / "latest.json").write_text(json.dumps(report, indent=2) + "\n")
    return report
