#!/usr/bin/env python3
"""P8 scorecard for independently proven Telegram paper trades."""
from __future__ import annotations

import csv, json, math, os, statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT=Path(os.environ.get("WEATHER_HUNT_ROOT",Path(__file__).resolve().parents[1])); OUT=ROOT/"outputs"
PNL=OUT/"weather_telegram_paper_pnl.csv"; JOURNAL=OUT/"weather_telegram_signal_proof.jsonl"
TRADES=OUT/"weather_strategy_evidence_trades.csv"; COHORTS=OUT/"weather_strategy_evidence_cohorts.csv"; REPORT=OUT/"weather_strategy_evidence_scorecard.json"; MARKDOWN=OUT/"weather_strategy_evidence_scorecard.md"
TRADE_FIELDS=["alert_key","message_id","sent_at_utc","city","station","market_date","side","bucket","strategy_mode","strategy_family","entry_price_band","entry_ask","current_bid","max_bid_seen","status","closed","win","loss","pnl_per_1usd","herbie_group","herbie_status","herbie_side_probability","proof_quality","independence_key","event_url"]
COHORT_FIELDS=["dimension","cohort","trades","independent_city_days","open","closed","wins","losses","win_rate","realized_pnl_per_1usd","roi_on_closed_stake","average_pnl","median_pnl","evidence_level","decision_allowed"]
def now(): return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
def fnum(x):
    try: return float(x) if x not in (None,"") else None
    except (TypeError,ValueError): return None
def read_csv(path):
    if not path.exists(): return []
    with path.open(encoding="utf-8",newline="") as h:return list(csv.DictReader(h))
def read_jsonl(path):
    try: lines=path.read_text(encoding="utf-8",errors="replace").splitlines()
    except FileNotFoundError:return []
    out=[]
    for line in lines:
        try:v=json.loads(line)
        except json.JSONDecodeError:continue
        if isinstance(v,dict):out.append(v)
    return out
def delivery_index(records):
    out={}
    for r in records:
        if r.get("event")=="telegram_sent" and r.get("telegram_ok") is True:out.setdefault(str(r.get("alert_key") or ""),r)
    return out
def strategy(entry,row):
    text=" ".join(str(entry.get(k) or "") for k in ("hunt_type","hunt_status","triage_status","signal_reason")).lower(); side=str(row.get("side") or "").upper()
    if "source_lag" in text or "wu_official" in text:return "source_lag_receiver"
    if "dying_receiver" in text or "upper_bucket_fade" in text:return "false_middle_no" if "NO" in side else "receiver_break"
    if "preprint" in text or "edge_acceleration" in text:return "intraday_prehit"
    if str(entry.get("lane"))=="paper_edge":return "fast_paper_edge"
    if str(entry.get("lane"))=="ready":return "strict_ready"
    return "scout_no" if "NO" in side else "scout_yes"
def price_band(value):
    p=fnum(value)
    if p is None:return "missing"
    if p<=.01:return "0-1c"
    if p<=.05:return "1-5c"
    if p<=.10:return "5-10c"
    if p<=.25:return "10-25c"
    return "above-25c"
def evidence_level(closed):
    if closed<5:return "COLLECTING"
    if closed<10:return "EARLY"
    if closed<20:return "PRELIMINARY"
    if closed<50:return "DIRECTIONAL"
    return "MATURE_REVIEW"
def normalize(rows,deliveries):
    out=[]
    for r in rows:
        key=str(r.get("alert_key") or ""); entry=deliveries.get(key,{})
        status=str(r.get("status") or ""); closed=status.startswith(("closed","settled")); win=status in {"closed_take_profit","closed_take_profit_depth_proven","settled_win"}; loss=status=="settled_loss"
        herbie_available=str(r.get("herbie_available") or "").lower()=="true"
        out.append({"alert_key":key,"message_id":r.get("message_id"),"sent_at_utc":r.get("sent_at_utc"),"city":r.get("city"),"station":r.get("station"),"market_date":r.get("market_date"),"side":r.get("side"),"bucket":r.get("bucket"),"strategy_mode":r.get("strategy_mode") or entry.get("strategy_mode") or "unclassified","strategy_family":strategy(entry,r),"entry_price_band":price_band(r.get("entry_ask")),"entry_ask":r.get("entry_ask"),"current_bid":r.get("current_bid"),"max_bid_seen":r.get("max_bid_seen"),"status":status,"closed":closed,"win":win,"loss":loss,"pnl_per_1usd":fnum(r.get("pnl_per_1usd")),"herbie_group":"with_herbie" if herbie_available else "without_herbie","herbie_status":r.get("herbie_status") or "missing","herbie_side_probability":r.get("herbie_side_probability"),"proof_quality":r.get("proof_quality"),"independence_key":f"{r.get('station')}|{r.get('market_date')}","event_url":r.get("event_url")})
    return out
def aggregate(dimension,cohort,rows):
    closed=[r for r in rows if r["closed"]]; pnl=[r["pnl_per_1usd"] for r in closed if r["pnl_per_1usd"] is not None]; wins=sum(r["win"] for r in closed); losses=sum(r["loss"] for r in closed); level=evidence_level(len(closed))
    return {"dimension":dimension,"cohort":cohort,"trades":len(rows),"independent_city_days":len({r["independence_key"] for r in rows}),"open":len(rows)-len(closed),"closed":len(closed),"wins":wins,"losses":losses,"win_rate":None if not closed else round(wins/len(closed),6),"realized_pnl_per_1usd":round(sum(pnl),6),"roi_on_closed_stake":None if not closed else round(sum(pnl)/len(closed),6),"average_pnl":None if not pnl else round(statistics.mean(pnl),6),"median_pnl":None if not pnl else round(statistics.median(pnl),6),"evidence_level":level,"decision_allowed":len(closed)>=20}
def build(rows):
    cohorts=[aggregate("all","all",rows)]
    for dim in ("strategy_mode","strategy_family","side","herbie_group","herbie_status","station","entry_price_band"):
        groups=defaultdict(list)
        for r in rows:groups[str(r.get(dim) or "missing")].append(r)
        cohorts.extend(aggregate(dim,name,items) for name,items in sorted(groups.items()))
    total=cohorts[0]; summary={"schema_version":1,"generated_at_utc":now(),"proven_trades":total["trades"],"open":total["open"],"closed":total["closed"],"wins":total["wins"],"losses":total["losses"],"realized_pnl_per_1usd":total["realized_pnl_per_1usd"],"evidence_level":total["evidence_level"],"strategy_change_allowed":total["closed"]>=20,"rule":"Only closed, independently proven Telegram trades affect win rate and realized PnL."}
    return cohorts,summary
def write_csv(path,rows,fields):
    with path.open("w",encoding="utf-8",newline="") as h:w=csv.DictWriter(h,fieldnames=fields);w.writeheader();w.writerows({f:r.get(f,"") for f in fields} for r in rows)
def main():
    trades=normalize(read_csv(PNL),delivery_index(read_jsonl(JOURNAL))); cohorts,summary=build(trades); write_csv(TRADES,trades,TRADE_FIELDS);write_csv(COHORTS,cohorts,COHORT_FIELDS)
    REPORT.write_text(json.dumps({"summary":summary,"cohorts":cohorts,"trades":trades},ensure_ascii=False,indent=2,sort_keys=True)+"\n")
    lines=["# P8 Strategy Evidence Scorecard","",f"- generated UTC: `{summary['generated_at_utc']}`",f"- proven/open/closed: `{summary['proven_trades']}/{summary['open']}/{summary['closed']}`",f"- wins/losses: `{summary['wins']}/{summary['losses']}`",f"- realized PnL per $1 entries: `{summary['realized_pnl_per_1usd']}`",f"- evidence level: `{summary['evidence_level']}`",f"- strategy changes allowed: `{summary['strategy_change_allowed']}`","","Open trades do not affect win rate or realized PnL. Cohorts below 20 closed trades are descriptive only.","","| Dimension | Cohort | Trades | Open | Closed | W/L | PnL | Evidence |","|---|---|---:|---:|---:|---:|---:|---|"]
    for c in cohorts:lines.append(f"| {c['dimension']} | {c['cohort']} | {c['trades']} | {c['open']} | {c['closed']} | {c['wins']}/{c['losses']} | {c['realized_pnl_per_1usd']} | `{c['evidence_level']}` |")
    MARKDOWN.write_text("\n".join(lines)+"\n");print(json.dumps(summary,ensure_ascii=False,sort_keys=True));return 0
if __name__=="__main__":raise SystemExit(main())
