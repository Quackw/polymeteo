#!/usr/bin/env python3
"""Run the frozen free model, preserve first observations and score resolved tokens."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import fcntl
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import build, fingerprint, number, utc
from core.free_forecast_pair_v1 import unpack, MAX_PAIR_BYTES
from core.asia_remaining_day_context_v1 import attach as attach_remaining_day_context

INPUTS = {"direct": "outputs/free_forecast_shadow_v1/latest.json",
          "aligned": "outputs/free_forecast_aligned_v1/latest.json",
          "passport": "outputs/atomic_probability_passport/latest.json"}
CODE_PATHS = ("core/asia_remaining_day_context_v1.py", "core/free_market_model_v2.py", "core/active_station_scope_v1.py", "core/free_forecast_pair_v1.py", "work/run_free_market_model_v2.py")
PAIR_PATH = "outputs/free_forecast_pair_v1/latest.json"


def encoded(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def atomic(path, data):
    tmp = path.with_suffix(path.suffix + ".incoming")
    tmp.write_bytes(data)
    tmp.replace(path)


def read_bounded(path, limit=16_000_000):
    if path.stat().st_size > limit:
        raise ValueError("input_size_limit:" + path.name)
    with path.open("rb") as handle:
        raw = handle.read(limit+1)
    if len(raw) > limit:
        raise ValueError("input_size_limit:" + path.name)
    return raw, json.loads(raw)


def complete_day_fallback(result, pair_raw, parsed, plan, policy, as_of, output, inputs):
    """Retain whole verified pairs; never splice hours or model cycles."""
    history = output / "forecast_pairs"
    history.mkdir(exist_ok=True)
    _, envelope = unpack(pair_raw, as_of.isoformat())
    cache_path = history / (envelope['pair_id'] + '.json')
    if not cache_path.exists():
        atomic(cache_path, pair_raw)
    candidates = []
    rejected = []
    # Fixed retention bound, including corrupt leftovers. No archive traversal.
    paths = sorted(history.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in paths[4:]:
        path.unlink()
    for path in paths[:4]:
        try:
            raw, _ = read_bounded(path, MAX_PAIR_BYTES)
            bodies, env = unpack(raw, as_of.isoformat())
            if env['pair_id'] == envelope['pair_id']:
                continue
            if (utc(env['cycle_utc']) >= utc(envelope['cycle_utc'])
                    or env['scope_sha256'] != envelope['scope_sha256']):
                raise ValueError('fallback_cycle_or_scope_mismatch')
            candidates.append((utc(env['cycle_utc']), raw, bodies, env))
        except (ValueError, TypeError, KeyError, OSError) as exc:
            rejected.append(str(exc))
    def receipt(raw, env):
        return dict(pair_id=env['pair_id'], cycle_utc=env['cycle_utc'],
                    paired_at_utc=env['paired_at_utc'],
                    envelope_sha256=hashlib.sha256(raw).hexdigest(),
                    input_contract='atomic_pair_v1')
    for _, raw, bodies, env in sorted(candidates, key=lambda x: x[0], reverse=True):
        try:
            older = build(json.loads(bodies['direct']), json.loads(bodies['aligned']),
                          parsed['passport'], plan, policy, as_of.isoformat())
        except (ValueError, TypeError, KeyError) as exc:
            rejected.append(str(exc)); continue
        lookup = {(e['station'],e['local_date'],e['event_slug']): e for e in older['events']}
        used = False
        for i,event in enumerate(result['events']):
            if event.get('reason') != 'hourly_anchor_missing':
                continue
            previous = lookup.get((event['station'],event['local_date'],event['event_slug']))
            if previous is None or previous['status'] != 'forecast_probability_available':
                continue
            previous.update(forecast_cycle_utc=env['cycle_utc'],
                            forecast_pair_receipt=receipt(raw,env),
                            forecast_selection='previous_complete_local_day',
                            latest_pair_unavailable_reason=event['reason'])
            result['events'][i] = previous
            used = True
        if used:
            inputs['forecast_pair_'+env['pair_id']] = raw
    result['summary'] = dict(Counter(e['status'] for e in result['events']),
                             contracts=sum(len(e['contracts']) for e in result['events']))
    result['forecast_selection_contract'] = 'newest_complete_whole_pair_per_event_v1'
    result['fallback_pair_rejections'] = rejected
    result['fallback_event_count'] = sum(e.get('forecast_selection') == 'previous_complete_local_day' for e in result['events'])
    return result


def outcomes(payload, as_of):
    """Accept only finalized per-market outcomes; quarantine conflicting tokens."""
    values, errors = defaultdict(list), Counter()
    for cached in payload.values():
        if not isinstance(cached, dict):
            continue
        event = cached.get("event")
        if not isinstance(event, dict):
            continue
        for market in event.get("markets", []):
            if market.get("closed") is not True or str(market.get("umaResolutionStatus", "")).lower() != "resolved":
                continue
            try:
                settled = utc(market.get("closedTime") or event.get("closedTime"))
                if settled > as_of:
                    raise ValueError("future_resolution")
                tokens = market.get("clobTokenIds", [])
                prices = market.get("outcomePrices", [])
                tokens = json.loads(tokens) if isinstance(tokens, str) else tokens
                prices = json.loads(prices) if isinstance(prices, str) else prices
                if len(tokens) != 2 or len(prices) != 2 or sorted(number(x) for x in prices) != [0., 1.]:
                    raise ValueError("nonbinary_or_ambiguous_resolution")
                for token, payout in zip(tokens, prices):
                    values[str(token)].append(dict(payout=number(payout), settled_at_utc=settled.isoformat(),
                        condition_id=market.get("conditionId"), event_slug=event.get("slug"),
                        market_evidence_sha256=fingerprint(market)))
            except (ValueError, TypeError, KeyError) as exc:
                errors[str(exc)] += 1
    clean = {}
    for token, rows in values.items():
        if len({(r["payout"], r["condition_id"], r["event_slug"]) for r in rows}) != 1:
            errors["conflicting_token_outcome"] += 1
        else:
            clean[token] = min(rows, key=lambda r: r["settled_at_utc"])
    return clean, dict(errors)


def phase(event, as_of):
    local = as_of.astimezone(ZoneInfo(event["timezone"]))
    lead_days = (datetime.fromisoformat(event["local_date"]).date()-local.date()).days
    return "day_ahead_"+str(lead_days) if lead_days else f"same_day_{local.hour//6*6:02d}"


def init_db(db, identity, policy, now):
    db.execute("PRAGMA busy_timeout=5000")
    page_size = db.execute("PRAGMA page_size").fetchone()[0]
    db.execute(f"PRAGMA max_page_count={int(policy['max_database_mib']*1024*1024/page_size)}")
    db.executescript("""
      CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
      CREATE TABLE IF NOT EXISTS inputs (sha TEXT PRIMARY KEY, seen TEXT, body BLOB);
      CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, day TEXT, decision_at TEXT,
        token TEXT, input_ids TEXT, body BLOB);
      CREATE TABLE IF NOT EXISTS resolutions (token TEXT PRIMARY KEY, seen TEXT, body TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO meta VALUES ('identity',?)", (identity,))
    db.execute("INSERT OR IGNORE INTO meta VALUES ('epoch',?)", (now.isoformat(),))
    if db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()[0] != identity:
        raise ValueError("model_changed_use_new_evidence_directory")
    return db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0]


def persist(db, result, inputs, as_of):
    input_ids = {k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()}
    added = 0
    for event in result["events"]:
        cohort = phase(event, as_of)
        for contract in event["contracts"]:
            case_id = fingerprint([result["policy_sha256"], event["station"], event["local_date"],
                                   contract["token_id"], cohort])
            row = dict(station=event["station"], local_date=event["local_date"],
                       event_slug=event["event_slug"], phase=cohort, decision_at_utc=as_of.isoformat(),
                       forecast_cycle_utc=event.get("forecast_cycle_utc", result["forecast_cycle_utc"]),
                       capture_generation_id=result["capture_generation_id"],
                       contract_context_sha256=event["contract_context_sha256"], **contract)
            if result.get('forecast_pair_receipt'):
                row['forecast_pair_receipt'] = event.get('forecast_pair_receipt', result['forecast_pair_receipt'])
            row['forecast_selection'] = event.get('forecast_selection', 'latest_pair')
            cursor = db.execute("INSERT OR IGNORE INTO cases VALUES (?,?,?,?,?,?)",
                (case_id, event["local_date"], as_of.isoformat(), contract["token_id"],
                 json.dumps(input_ids, sort_keys=True), gzip.compress(encoded(row), mtime=0)))
            added += cursor.rowcount
    if added:
        for name, raw in inputs.items():
            db.execute("INSERT OR IGNORE INTO inputs VALUES (?,?,?)",
                       (input_ids[name], as_of.isoformat(), gzip.compress(raw, mtime=0)))
    return added


def score(db, resolved, now):
    groups = defaultdict(list)
    counters = Counter()
    for _, _, decision, token, _, raw in db.execute("SELECT * FROM cases"):
        row = json.loads(gzip.decompress(raw))
        truth = resolved.get(token)
        if truth is None:
            counters["pending_cases"] += 1
            continue
        if (not utc(decision) < utc(truth["settled_at_utc"]) <= now
                or truth["condition_id"] != row["condition_id"]
                or truth["event_slug"] != row["event_slug"]):
            counters["resolution_identity_or_time_rejected"] += 1
            continue
        # Keep an explicit evidence receipt; scores are recomputed from finalized
        # source outcomes, never guessed from the last observed temperature.
        db.execute("INSERT OR REPLACE INTO resolutions VALUES (?,?,?)", (token, now.isoformat(), json.dumps(truth, sort_keys=True)))
        pset = dict(row["probabilities"], current_model=row["baseline_probability"], market_mid=row["market_mid"])
        y = truth["payout"]
        for name, p in pset.items():
            if p is None:
                continue
            p = number(p)
            if not 0 <= p <= 1:
                continue
            clipped = min(1-1e-12, max(1e-12, p))
            metric = dict(brier=(p-y)**2,
                log_loss=-(y*math.log(clipped)+(1-y)*math.log1p(-clipped)),
                event=(row["station"], row["local_date"], row["event_slug"]), day=row["local_date"],
                # Paired skill comparison uses exactly the same contract/cutoff.
                delta_full=(p-y)**2-(row["probabilities"]["full"]-y)**2,
                delta_current=None if row["baseline_probability"] is None else (p-y)**2-(row["baseline_probability"]-y)**2,
                delta_market=None if row["market_mid"] is None else (p-y)**2-(row["market_mid"]-y)**2)
            groups[name, row["phase"], "ALL"].append(metric)
            groups[name, row["phase"], row["station"]].append(metric)
        counters["scored_cases"] += 1
    metrics = []
    for (variant, cohort, station), rows in sorted(groups.items()):
        paired = {}
        for key in ("delta_full", "delta_current", "delta_market"):
            xs = [r[key] for r in rows if r[key] is not None]
            paired[key] = dict(n=len(xs), mean=None if not xs else sum(xs)/len(xs))
        metrics.append(dict(variant=variant, phase=cohort, station=station, contracts=len(rows),
            station_days=len({r["event"] for r in rows}), dates=len({r["day"] for r in rows}),
            brier=sum(r["brier"] for r in rows)/len(rows), log_loss=sum(r["log_loss"] for r in rows)/len(rows),
            paired_brier=paired))
    return dict(counters, metrics=metrics, promotion_allowed=False,
                notes=["YES_NO_and_adjacent_buckets_are_correlated", "first_observation_per_token_and_phase",
                       "descriptive_scores_not_statistical_significance", "no_real_or_simulated_portfolio_pnl",
                       "negative_ablation_delta_full_means_removal_improved_brier_on_this_sample"])


def run(root, output, now=None, input_dir=None):
    output.mkdir(parents=True, exist_ok=True)
    with (output/"run.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if now and input_dir is None:
            raise ValueError("explicit_time_requires_offline_input_directory")
        plan_raw, plan = read_bounded(root/"config/free_forecast_plan_v1.json")
        policy_raw, policy = read_bounded(root/"config/free_market_model_v2.json")
        inputs, parsed = {}, {}
        pair_envelope = None
        if input_dir is None:
            pair_raw, _ = read_bounded(root/PAIR_PATH, MAX_PAIR_BYTES)
            pair_inputs, pair_envelope = unpack(pair_raw)
            inputs.update(pair_inputs)
            inputs['forecast_pair'] = pair_raw
            parsed.update({key: json.loads(raw) for key, raw in pair_inputs.items()})
        for key, relative in INPUTS.items():
            if key in parsed:
                continue
            inputs[key], parsed[key] = read_bounded(input_dir/(key+".json") if input_dir else root/relative)
        # A prospective decision happens after its actual inputs have been read.
        as_of = utc(now or datetime.now(timezone.utc).isoformat())
        if parsed["aligned"].get("base_payload_sha256") != hashlib.sha256(inputs["direct"]).hexdigest():
            raise ValueError("aligned_base_receipt_mismatch")
        result = build(parsed["direct"], parsed["aligned"], parsed["passport"], plan, policy, as_of.isoformat())
        if pair_envelope is not None:
            result['forecast_pair_receipt'] = dict(pair_id=pair_envelope['pair_id'],
                cycle_utc=pair_envelope['cycle_utc'],paired_at_utc=pair_envelope['paired_at_utc'],
                envelope_sha256=hashlib.sha256(pair_raw).hexdigest(), input_contract='atomic_pair_v1')
        if pair_envelope is not None:
            result = complete_day_fallback(result, pair_raw, parsed, plan, policy, as_of, output, inputs)
        result = attach_remaining_day_context(result, parsed["passport"], parsed["direct"], plan, as_of.isoformat())
        # --root selects data/configuration, not the code currently executing.
        code = {p: hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in CODE_PATHS}
        result["code_identity"] = code
        result["input_sha256"] = {k: hashlib.sha256(v).hexdigest() for k, v in inputs.items()}
        result["input_sha256"].update(plan=hashlib.sha256(plan_raw).hexdigest(), policy=hashlib.sha256(policy_raw).hexdigest())
        inputs.update(plan=plan_raw, policy=policy_raw)
        identity = fingerprint(dict(code=code, policy=policy, coordinate_scope=result["coordinate_scope_sha256"],
                                    evaluation_mode="offline" if input_dir else "prospective"))
        result["model_identity"] = identity
        if input_dir:
            result["evaluation_mode"] = "offline_replay_not_prospective"
        else:
            result["evaluation_mode"] = "prospective_shadow"
        # A changed delivery policy starts its own evidence epoch; prior DB is retained.
        evidence_dir = output / 'evidence_remaining_day_context_v2' if pair_envelope is not None else output
        evidence_dir.mkdir(parents=True, exist_ok=True)
        result['evidence_directory'] = str(evidence_dir)
        with sqlite3.connect(evidence_dir/"evidence.sqlite") as db:
            result["epoch_utc"] = init_db(db, identity, policy, as_of)
            db.execute('CREATE TABLE IF NOT EXISTS remaining_day_cases (id TEXT PRIMARY KEY, day TEXT, body BLOB)')
            context_added = 0
            for event in result['events']:
                context = event.get('remaining_day_context')
                if context is None: continue
                record = dict(station=event['station'],local_date=event['local_date'],
                    event_slug=event['event_slug'],context=context,
                    capture_generation_id=result['capture_generation_id'],
                    model_identity=identity,input_sha256=result['input_sha256'])
                cursor = db.execute('INSERT OR IGNORE INTO remaining_day_cases VALUES (?,?,?)',
                    (fingerprint(record),event['local_date'],gzip.compress(encoded(record),mtime=0)))
                context_added += cursor.rowcount
            db.execute('DELETE FROM remaining_day_cases WHERE day < ?',
                ((as_of-timedelta(days=7)).date().isoformat(),))
            result['new_remaining_day_cases'] = context_added
            result["new_cases"] = persist(db, result, inputs, as_of)
            settlements = input_dir/"settlements.json" if input_dir else root/"outputs/pair_market_settlement_cache.json"
            try:
                raw, payload = read_bounded(settlements, 24_000_000)
                labels, rejected = outcomes(payload, as_of)
                result["settlement_source_sha256"] = hashlib.sha256(raw).hexdigest()
                result["rejected_outcomes"] = rejected
            except (OSError, ValueError) as exc:
                labels = {}
                result["settlement_error"] = str(exc)
            result["scoreboard"] = score(db, labels, as_of)
            cutoff = (as_of-timedelta(days=policy["retention_days"])).date().isoformat()
            db.execute("DELETE FROM cases WHERE day < ?", (cutoff,))
            used = set()
            for (body,) in db.execute("SELECT DISTINCT input_ids FROM cases"):
                used.update(json.loads(body).values())
            for (sha,) in db.execute("SELECT sha FROM inputs"):
                if sha not in used:
                    db.execute("DELETE FROM inputs WHERE sha=?", (sha,))
            db.execute("DELETE FROM resolutions WHERE token NOT IN (SELECT token FROM cases)")
            result["stored_cases"] = db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        if any('remaining_day_context' in e for e in result['events']):
            context_dir = output / 'remaining_day_context'
            context_dir.mkdir(exist_ok=True)
            context = dict(generated_at_utc=as_of.isoformat(), code_identity=code,
                input_sha256=result['input_sha256'],
                events=[e['remaining_day_context'] for e in result['events'] if 'remaining_day_context' in e],
                decision_influence=False)
            atomic(context_dir / 'latest.json', encoded(context)+b"\n")
        atomic(output/"latest.json", encoded(result)+b"\n")
        lines = ["# Бесплатная модель POLYMETEO v2", "", "Статус: параллельный эксперимент; вероятности ещё не откалиброваны.",
                 "", "| Станция | Дата | Прогноз, °C | Диапазон 10–90%, °C | Контрактов |", "|---|---|---:|---:|---:|"]
        for event in result["events"]:
            f = event["variants"].get("full")
            if f:
                q = f["quantiles_c"]
                lines.append(f"| {event['station']} | {event['local_date']} | {f['mean_c']:.2f} | {q['0.1']:.2f}–{q['0.9']:.2f} | {len(event['contracts'])} |")
        lines += ["", "Интервал 10–90% относится к модели; его фактическое покрытие ещё не проверено.",
                  "", "Новых записей: "+str(result["new_cases"])+". Всего записей: "+str(result["stored_cases"])+".",
                  "", "Реальных сделок и подтверждённой прибыльности этот отчёт не заявляет."]
        atomic(output/"latest.md", ("\n".join(lines)+"\n").encode())
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--as-of")
    parser.add_argument("--input-dir", type=Path)
    args = parser.parse_args()
    output = args.output or args.root/"outputs/free_market_model_v2"
    try:
        result = run(args.root, output, args.as_of, args.input_dir)
    except Exception as exc:
        output.mkdir(parents=True, exist_ok=True)
        atomic(output/"health.json", encoded(dict(status="error", error=type(exc).__name__+": "+str(exc),
            generated_at_utc=datetime.now(timezone.utc).isoformat(), decision_influence=False)))
        raise
    atomic(output/"health.json", encoded(dict(status="ok", generated_at_utc=result["generated_at_utc"],
        model_identity=result["model_identity"], summary=result["summary"], decision_influence=False)))
    print(json.dumps({k: result[k] for k in ["generated_at_utc", "model_identity", "summary", "new_cases", "stored_cases", "scoreboard"]}))


if __name__ == "__main__":
    main()
