# Polymeteo paper/shadow repair status — 2026-08-03

This is the operator truth registry for the current repair.  `Closed` means
code, regression tests and a fresh server cycle agree.  `Observed` means the
evidence is retained but is not yet a proven paper rule.  Missing proof is
reported as `NO_EVIDENCE`; it is never rendered as green.

## Safety boundary

- Scope: paper and shadow only.
- Live trading, orders, risk and Telegram were not changed.
- v11 remains frozen.  v12 is a separate read-only comparison and cannot write
  to the paper accountant.
- All four alternatives and all source failures remain in the journal.

## Closed technical repairs

| Area | Status | Proof |
|---|---|---|
| Atomic current YES / current NO / +1 YES / +2 YES | Closed | one capture generation id; four retained roles; server v12 output |
| Stale quote entry | Closed | quote older than five minutes is observation-only and not executable |
| Missing bid | Closed | retained as missing; no fabricated exit or recovery PnL |
| Replacement economics | Closed in code | old real bid versus new real ask, depth, spread, fee and switch cost; actual new replacement evidence still required |
| WU / METAR source roles | Closed in code | WU operational and daily-history fields are separate; METAR is aviation context and cannot move a WU basket |
| Wrong/future source date | Closed | retained with explicit mismatch status and cannot move the market reference |
| WU current versus official result | Closed in schema | current temperature, operational high-water, open daily summary and finalized daily result are separate fields |
| Probability ladder | Closed in shadow | one mutually exclusive normalized surface; mass equals 1; conditioned below the observed source maximum |
| v12 decision isolation | Closed | `decision_influence=false`; one optional shadow hypothesis; no v11/accountant mutation |
| Timing causality | Closed in shadow | source cutoff controls causality; later processing time is a visible warning, not false future evidence |
| WeatherBuck 2 memory | Closed operationally | successful cycles under the existing 500 MiB limit; no limit increase |
| False-green health | Closed | daily invariant board uses `PROVEN`, `NO_EVIDENCE`, `BROKEN` |

## City/source items still awaiting evidence

These are not reasons to discard observations and are not new trading filters.

| City / station | Current state | Required evidence |
|---|---|---|
| Hong Kong / HKO | HKO live, HKO final and VHHH context are separated | new official HKO final plus causal replay |
| Beijing / ZBAA | stale/wrong-date source cannot influence the basket | fresh operational trajectory and official final |
| Chongqing / ZUCK | observations retained | fresh station-day trajectory and official final |
| Lucknow / VILK | late summary exists without full causal path | full intraday source replay and official final |
| London / EGLC | WU operational and open daily summary are now explicit; the 29°C screenshot was not yet an official final | finalized WU row and Polymarket payout before labelling the winning degree |
| Amsterdam / EHAM | WU and non-settlement aviation maxima are separated | finalized WU row and payout |
| Milan / LIMC | old-date source is rejected; late reheating remains visible | finalized WU row and causal book replay |
| Busan / RKPK | 38°C source path retained; current NO requires calibrated timing | official payout and causal four-book replay |

## Daily automated evidence map

The server writes `outputs/PAPER_EVIDENCE_HEALTH.json` every day and on demand.
It verifies:

1. weather to atomic four-book generation;
2. v12 four-way retention and generation linkage;
3. fresh executable entry evidence;
4. real replacement evidence;
5. official outcome to paper accounting;
6. paper/live safety boundary;
7. shadow → replay → separate paper-version change gate.

The v12 promotion invariant remains `NO_EVIDENCE` by design until a causal
replay is complete and at least 20 new official closures are observed.  Old or
damaged HKO/WU cases do not count without causal reconstruction.

## Remaining acceptance work

1. Finish the screenshot replay set with archived, same-time books rather than
   screenshots alone.
2. Join each case to a finalized official station result and payout.
3. Compare frozen v11 and isolated v12 on identical events.
4. Observe at least 20 new official closures over at least three independent
   days before creating a separate paper v12.
5. Keep upstream-provider error, between-poll depth loss and unseen weather
   regimes listed as permanent blind spots; the health board detects missing
   proof but cannot guarantee future profit.
