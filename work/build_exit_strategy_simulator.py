#!/usr/bin/env python3
"""P10 shadow simulator for executable exit policies over P7 bid evidence."""
from __future__ import annotations
import csv,json,statistics
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/"outputs";PNL=OUT/"weather_telegram_paper_pnl.csv";BIDS=OUT/"weather_telegram_bid_history.jsonl";CSV=OUT/"weather_exit_strategy_simulation.csv";SUMMARY=OUT/"weather_exit_strategy_scorecard.csv";JSON=OUT/"weather_exit_strategy_simulation.json";MD=OUT/"weather_exit_strategy_simulation.md";HAIRCUT=.005
FIELDS=["alert_key","city","side","bucket","entry_ask","strategy","target","status","exit_bid","exit_price_after_haircut","pnl_per_1usd","evidence_quality","triggered_at_utc"]
def fnum(x):
 try:return float(x) if x not in (None,"") else None
 except:return None
def read_csv(path):
 if not path.exists():return []
 with path.open(newline="") as f:return list(csv.DictReader(f))
def read_jsonl(path):
 try:lines=path.read_text(errors="replace").splitlines()
 except FileNotFoundError:return []
 out=[]
 for x in lines:
  try:out.append(json.loads(x))
  except:pass
 return out
def conservative(price):return max(0,price-(HAIRCUT if 0<price<1 else 0))
def result(row,strategy,status,exit_bid=None,target=None,evidence="full_bid_path",when=""):
 entry=fnum(row.get("entry_ask"));exit_price=None if exit_bid is None else conservative(exit_bid);pnl=None if entry in (None,0) or exit_price is None else exit_price/entry-1
 return {"alert_key":row.get("alert_key"),"city":row.get("city"),"side":row.get("side"),"bucket":row.get("bucket"),"entry_ask":entry,"strategy":strategy,"target":target,"status":status,"exit_bid":exit_bid,"exit_price_after_haircut":exit_price,"pnl_per_1usd":pnl,"evidence_quality":evidence,"triggered_at_utc":when}
def threshold(row,path,strategy,multiplier=None,absolute=None):
 entry=fnum(row.get("entry_ask"));target=absolute if absolute is not None else entry*multiplier
 if target is None or target>=1:return result(row,strategy,"unreachable",target=target)
 for snap in path:
  if fnum(snap.get("bid")) is not None and fnum(snap.get("bid"))>=target:return result(row,strategy,"touched_unproven",target,target,"best_bid_touch_no_depth",snap.get("captured_at_utc",""))
 maximum=fnum(row.get("max_bid_seen"))
 if maximum is not None and maximum>=target:return result(row,strategy,"touched_unproven",target,target,"legacy_max_no_depth")
 return result(row,strategy,"open",target=target,evidence="best_bid_path_no_depth" if path else "legacy_max_no_depth")
def trailing(row,path,arm_multiple=1.5,drawdown=.25):
 entry=fnum(row.get("entry_ask"));peak=None;armed=False
 for snap in path:
  bid=fnum(snap.get("bid"));
  if bid is None:continue
  peak=bid if peak is None else max(peak,bid);armed=armed or bid>=entry*arm_multiple
  if armed and bid<=peak*(1-drawdown):return result(row,"trailing_25pct","touched_unproven",bid,entry*arm_multiple,"best_bid_path_no_depth",snap.get("captured_at_utc",""))
 return result(row,"trailing_25pct","open",target=entry*arm_multiple,evidence="best_bid_path_no_depth" if len(path)>=2 else "insufficient_bid_path")
def simulate_trade(row,path):
 out=[threshold(row,path,"take_profit_95",absolute=.95),threshold(row,path,"plus_50pct",multiplier=1.5),threshold(row,path,"two_x",multiplier=2),trailing(row,path)]
 outcome=str(row.get("outcome_status") or "")
 if outcome=="provisional_win":out.append(result(row,"hold_to_outcome","closed",1.0,evidence="official_outcome"))
 elif outcome.startswith("provisional_loss"):out.append(result(row,"hold_to_outcome","closed",0.0,evidence="official_outcome"))
 else:out.append(result(row,"hold_to_outcome","open",evidence="outcome_pending"))
 maximum=fnum(row.get("max_bid_seen"));out.append(result(row,"oracle_max_bid","diagnostic",maximum,evidence="not_actionable_oracle"))
 return out
def aggregate(rows):
 out=[];groups=defaultdict(list)
 for row in rows:groups[row["strategy"]].append(row)
 for strategy,items in sorted(groups.items()):
  actionable=[r for r in items if r["strategy"]!="oracle_max_bid"];closed=[r for r in actionable if r["status"]=="closed" and r["pnl_per_1usd"] is not None];pnls=[r["pnl_per_1usd"] for r in closed]
  out.append({"strategy":strategy,"trades":len(actionable),"closed":len(closed),"open":sum(r["status"]=="open" for r in actionable),"touches_without_depth":sum(r["status"]=="touched_unproven" for r in actionable),"total_pnl_per_1usd":round(sum(pnls),6),"average_pnl":None if not pnls else round(statistics.mean(pnls),6),"positive_rate":None if not pnls else round(sum(x>0 for x in pnls)/len(pnls),6),"decision_allowed":False})
 return out
def main():
 trades=read_csv(PNL);groups=defaultdict(list)
 for s in read_jsonl(BIDS):groups[str(s.get("alert_key"))].append(s)
 for v in groups.values():v.sort(key=lambda x:str(x.get("captured_at_utc")))
 rows=[]
 for t in trades:rows.extend(simulate_trade(t,groups.get(t.get("alert_key"),[])))
 summary=aggregate(rows)
 with CSV.open("w",newline="") as f:w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows({k:r.get(k,"") for k in FIELDS} for r in rows)
 with SUMMARY.open("w",newline="") as f:w=csv.DictWriter(f,fieldnames=list(summary[0].keys()) if summary else ["strategy"]);w.writeheader();w.writerows(summary)
 payload={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"shadow_only":True,"winner_selection_allowed":any(r["decision_allowed"] for r in summary),"strategies":summary,"rows":rows};JSON.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+"\n")
 lines=["# P10 Exit Strategy Simulator","",f"- trades: `{len(trades)}`",f"- winner selection allowed: `{payload['winner_selection_allowed']}`","","No strategy can be promoted before 20 independently closed simulations. Oracle max is diagnostic only.","","| Strategy | Closed | Open | Total PnL | Avg PnL | Positive | Decision |","|---|---:|---:|---:|---:|---:|---|"]
 for r in summary:lines.append(f"| {r['strategy']} | {r['closed']} | {r['open']} | {r['total_pnl_per_1usd']} | {r['average_pnl'] or ''} | {r['positive_rate'] or ''} | `{r['decision_allowed']}` |")
 MD.write_text("\n".join(lines)+"\n");print(json.dumps(payload,ensure_ascii=False,sort_keys=True)[:2000]);return 0
if __name__=="__main__":raise SystemExit(main())
