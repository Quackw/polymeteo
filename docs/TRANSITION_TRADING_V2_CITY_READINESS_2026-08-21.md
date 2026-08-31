# Transition Trading V2 — city readiness

Stations: **46**; ready: **0**.

## Простой итог

- 45 станций имеют причинные frozen rows, но пока не имеют прикреплённых
  outcome labels `next reached / not reached`;
- MPMG — единственная станция без исторических causal rows; её forward source
  уже исправлен, но новые естественные atomic bundles ещё не накоплены;
- forecast coverage у действующих causal rows составляет 82.8–100%;
- weather coverage — 91.8–100%;
- heating coverage — 77.8–100%;
- city passport присутствует только в поздней части архива: 7.1–25%;
- полный historical plateau/reheat/reversal block отсутствует у всех 45
  станций, поэтому ни одна строка ещё не проходит строгий full-feature gate.

Это не означает, что погода или exact-next сломаны во всех городах. Это
означает, что causal observation layer уже большой, а отдельные label/history
adapters для честного обучения ещё не завершены. Ослаблять gate нельзя.

| Station | Bundles | Causal | Labels | Forecast | Weather | Heating | Timing | Passport | History | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| CYYZ | 68 | 65 | 0 | 92.3% | 96.9% | 98.5% | 92.3% | 10.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| EDDM | 117 | 115 | 0 | 88.7% | 100.0% | 97.4% | 93.9% | 13.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| EFHK | 72 | 70 | 0 | 90.0% | 100.0% | 97.1% | 94.3% | 15.7% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| EGLC | 77 | 76 | 0 | 96.1% | 100.0% | 100.0% | 96.1% | 11.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| EHAM | 75 | 74 | 0 | 97.3% | 100.0% | 94.6% | 97.3% | 16.2% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| EPWA | 105 | 99 | 0 | 82.8% | 100.0% | 98.0% | 89.9% | 9.1% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| FACT | 79 | 77 | 0 | 92.2% | 98.7% | 93.5% | 96.1% | 16.9% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KATL | 179 | 151 | 0 | 94.0% | 98.7% | 100.0% | 94.0% | 10.6% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KAUS | 204 | 174 | 0 | 94.8% | 94.3% | 100.0% | 94.8% | 10.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KBKF | 202 | 171 | 0 | 95.3% | 97.1% | 99.4% | 95.3% | 15.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KDAL | 138 | 120 | 0 | 93.3% | 96.7% | 98.3% | 93.3% | 12.5% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KHOU | 151 | 128 | 0 | 96.9% | 97.7% | 98.4% | 96.9% | 12.5% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KLAX | 98 | 85 | 0 | 94.1% | 91.8% | 96.5% | 94.1% | 12.9% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KLGA | 92 | 81 | 0 | 93.8% | 98.8% | 95.1% | 93.8% | 12.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KMIA | 114 | 98 | 0 | 96.9% | 99.0% | 94.9% | 96.9% | 10.2% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KORD | 111 | 95 | 0 | 91.6% | 98.9% | 97.9% | 90.5% | 13.7% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KSEA | 157 | 137 | 0 | 96.4% | 97.8% | 100.0% | 96.4% | 16.1% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| KSFO | 152 | 133 | 0 | 93.2% | 94.0% | 99.2% | 93.2% | 12.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| LEMD | 94 | 91 | 0 | 89.0% | 100.0% | 100.0% | 95.6% | 7.7% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| LFPB | 88 | 85 | 0 | 88.2% | 100.0% | 98.8% | 91.8% | 15.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| LIMC | 97 | 96 | 0 | 92.7% | 99.0% | 97.9% | 96.9% | 10.4% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| LLBG | 65 | 64 | 0 | 90.6% | 100.0% | 100.0% | 92.2% | 20.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| LTAC | 106 | 101 | 0 | 92.1% | 100.0% | 99.0% | 96.0% | 18.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| MMMX | 107 | 102 | 0 | 94.1% | 97.1% | 99.0% | 94.1% | 12.7% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| MPMG | 45 | 0 | 0 | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | SOURCE_CHAIN_BLOCKED |
| NZWN | 31 | 27 | 0 | 92.6% | 100.0% | 92.6% | 92.6% | 14.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| OEJN | 64 | 56 | 0 | 89.3% | 100.0% | 98.2% | 89.3% | 14.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| OPKC | 48 | 47 | 0 | 91.5% | 100.0% | 97.9% | 93.6% | 17.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| RCSS | 83 | 80 | 0 | 91.2% | 100.0% | 96.2% | 91.2% | 15.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| RJTT | 58 | 57 | 0 | 91.2% | 100.0% | 96.5% | 91.2% | 19.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| RKPK | 58 | 55 | 0 | 94.5% | 98.2% | 98.2% | 94.5% | 14.5% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| RKSI | 42 | 42 | 0 | 83.3% | 100.0% | 97.6% | 83.3% | 7.1% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| RPLL | 47 | 46 | 0 | 91.3% | 100.0% | 89.1% | 91.3% | 23.9% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| SAEZ | 68 | 57 | 0 | 87.7% | 98.2% | 91.2% | 87.7% | 21.1% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| SBGR | 98 | 88 | 0 | 98.9% | 100.0% | 89.8% | 98.9% | 20.5% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| VILK | 52 | 51 | 0 | 94.1% | 100.0% | 96.1% | 94.1% | 23.5% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| WMKK | 65 | 64 | 0 | 90.6% | 98.4% | 98.4% | 90.6% | 25.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| WSSS | 48 | 47 | 0 | 93.6% | 100.0% | 95.7% | 93.6% | 17.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZBAA | 83 | 81 | 0 | 90.1% | 100.0% | 88.9% | 88.9% | 14.8% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZGGG | 54 | 41 | 0 | 100.0% | 100.0% | 92.7% | 100.0% | 22.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZGSZ | 45 | 45 | 0 | 93.3% | 100.0% | 77.8% | 93.3% | 8.9% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZHHH | 62 | 60 | 0 | 98.3% | 98.3% | 83.3% | 98.3% | 18.3% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZSPD | 31 | 31 | 0 | 96.8% | 100.0% | 80.6% | 96.8% | 22.6% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZSQD | 68 | 66 | 0 | 90.9% | 100.0% | 86.4% | 90.9% | 10.6% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZUCK | 79 | 77 | 0 | 89.6% | 98.7% | 79.2% | 89.6% | 13.0% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |
| ZUUU | 66 | 65 | 0 | 87.7% | 100.0% | 93.8% | 87.7% | 16.9% | 0.0% | CAUSAL_ROWS_PENDING_LABELS |

Read-only diagnostic. No trading authority or decision influence.
