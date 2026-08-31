# WEATHERBUCK_PORTFOLIO_AUDIT_V1

```yaml
TOTAL POSITION RECORDS: 1146
UNIQUE POSITION IDS: 996
DUPLICATE EXTRA RECORDS: 150
OPEN: 884
CLOSED: 262
SETTLED: 25

REALIZED TP PNL: lanes are separate; see table below
SETTLEMENT PNL: $-24.0909

PROVEN: 0
PARTIAL: 886
NO_EVIDENCE: 260

BEST GROUP: 40¢+ / $+0.0591 / n=2
WORST GROUP: 0–5¢ / $-11.5500 / n=11

OPEN >7 DAYS: 884
OPEN BUT SHOULD BE SETTLED: 884

WEATHERBUCK EDGE: NOT_PROVEN
```

## Вердикт

WeatherBuck содержит интересное подтверждение того, что ранняя цена иногда
даёт исполнимый TP, но доказанного торгового преимущества портфеля нет.
TP-дорожки являются параллельными контрфактическими сценариями и не могут
складываться. Official settlement доказан только для 25 из 1146 строк, а все 884
runtime-open уже старше своей market date. Поэтому красивый TP PnL нельзя
считать доказанной доходностью стратегии.

## Идентичность snapshot

- as-of: `2026-08-26T11:43:53.185169+00:00`
- state SHA256: `d266aed4216eb58f7399db4860a3f3038a4387c8457b2719cb36c05c81fedc08`
- source SHA256: `8a84e0c34a79b797bb76286c3170eb0da0ecee8b63df1e09ebd950f11fd6e284`
- journal SHA256: `0891ace14c249aae9f22cf230a2d2768dd669439539fb24d9532e9a7da006e28`
- entry mode: `CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN`
- malformed journal lines: `0`

## Эксклюзивная классификация

Категория ledger-строки определяется один раз по верхнеуровневому
lifecycle; параллельные exit lanes в неё не подмешиваются. Все записи
с неуникальным position ID получают NO_EVIDENCE.

| Категория | Позиций |
|---|---:|
| OPEN | 0 |
| TP_CLOSED | 0 |
| SETTLED_WIN | 0 |
| SETTLED_LOSS | 7 |
| UNRESOLVED | 879 |
| NO_EVIDENCE | 260 |

Отдельно runtime хранит `884` open, `237` closed_replaced и `25` closed_official.
`closed_replaced` — не TP: это смена модельного лидера.
Найдено `80` повторяющихся ID: `230` строк / `150` лишних записей. Экономика ниже
сначала показывает identity-safe срез; старый raw aggregate вынесен
отдельно и имеет только PARTIAL статус.
Единственный official winner не попал в SETTLED_WIN: у его entry нет
достаточного причинного доказательства, поэтому категория честно
остаётся NO_EVIDENCE.

## Identity-safe PARTIAL экономика — не складывать строки

| Дорожка | Закрыто | PnL | Win rate | ROI | Без TOP-1 | Без TOP-3 | Без TOP-10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Quick | 379 | $+130.3856 | 98.94% | 32.76% | $+100.7189 | $+91.4550 | $+76.8723 |
| TP25 | 296 | $+217.3491 | 100.00% | 69.93% | $+187.6824 | $+167.2742 | $+150.0610 |
| TP75 | 219 | $+305.3832 | 100.00% | 132.80% | $+275.7165 | $+255.3083 | $+233.9778 |
| Physical | 25 | $+4.6087 | 16.00% | 17.56% | $-0.1779 | $-6.1382 | $-6.1140 |
| Official settlement/HOLD | 25 | $-24.0909 | 4.00% | -91.77% | $-25.2000 | $-23.1000 | $-15.7500 |
| Replacement close | 57 | $-25.2678 | 8.77% | -42.22% | $-31.8970 | $-36.6326 | $-37.6781 |

Raw записанный paper capital: `$1203.3000`; identity-safe capital: `$930.3000`; средняя полная стоимость позиции: `$1.0500`.
Replacement, Quick, TP25, TP75, Physical и HOLD — разные сценарии;
суммировать их между собой запрещено.

### Старый raw aggregate (PARTIAL, содержит повторные ID)

| Дорожка | Cases | PnL | Без TOP-1 | Без TOP-3 | Без TOP-10 |
|---|---:|---:|---:|---:|---:|
| Quick | 427 | $+162.6246 | $+132.9580 | $+106.7955 | $+90.0911 |
| TP25 | 329 | $+262.0228 | $+232.3561 | $+198.4104 | $+176.1938 |
| TP75 | 245 | $+353.8145 | $+324.1478 | $+290.2021 | $+265.2738 |
| Physical | 45 | $+14.8361 | $+2.9027 | $-6.3941 | $-12.4901 |
| Replacement close | 237 | $-85.4598 | $-105.3098 | $-117.9043 | $-128.0111 |

## Возраст 884 runtime-open

| Возраст | Позиций |
|---|---:|
| <24h | 0 |
| 1–3 days | 0 |
| 3–7 days | 0 |
| 7–14 days | 178 |
| >14 days | 706 |
| NO_EVIDENCE | 0 |

`884` из них имеют market date раньше as-of и должны рассматриваться как
lifecycle/settlement хвост, а не как реально ожидающие рынки.

## TP против official settlement

Таблица использует только 25 позиций с exact-token official settlement.

| Lane | TP→win | TP→loss | no TP→win | no TP→loss |
|---|---:|---:|---:|---:|
| Quick | 1 | 3 | 0 | 21 |
| TP25 | 1 | 3 | 0 | 21 |
| TP75 | 1 | 1 | 0 | 23 |

## Entry price против settlement

| Цена входа | Cases | PnL | Win rate | ROI |
|---|---:|---:|---:|---:|
| 40¢+ | 2 | $+0.0591 | 50.00% | 2.81% |
| 20–40¢ | 4 | $-4.2000 | 0.00% | -100.00% |
| 5–10¢ | 4 | $-4.2000 | 0.00% | -100.00% |
| 10–20¢ | 4 | $-4.2000 | 0.00% | -100.00% |
| 0–5¢ | 11 | $-11.5500 | 0.00% | -100.00% |

### Transition direction против settlement

| Группа | Cases | PnL | Win rate | ROI |
|---|---:|---:|---:|---:|
| up | 7 | $-7.3500 | 0.00% | -100.00% |
| early_model_value | 18 | $-16.7409 | 5.56% | -88.58% |

### Model probability против settlement

| Группа | Cases | PnL | Win rate | ROI |
|---|---:|---:|---:|---:|
| 40¢+ | 7 | $-5.1909 | 14.29% | -70.62% |
| 10–20¢ | 5 | $-5.2500 | 0.00% | -100.00% |
| 5–10¢ | 5 | $-5.2500 | 0.00% | -100.00% |
| 20–40¢ | 8 | $-8.4000 | 0.00% | -100.00% |

### Model edge против settlement

| Группа | Cases | PnL | Win rate | ROI |
|---|---:|---:|---:|---:|
| 20–40pp | 4 | $-2.0409 | 25.00% | -48.59% |
| 10–20pp | 7 | $-7.3500 | 0.00% | -100.00% |
| 0–10pp | 14 | $-14.7000 | 0.00% | -100.00% |

### Time to settlement против settlement

| Группа | Cases | PnL | Win rate | ROI |
|---|---:|---:|---:|---:|
| 12–24h | 6 | $-6.3000 | 0.00% | -100.00% |
| 6–12h | 6 | $-6.3000 | 0.00% | -100.00% |
| 24h+ | 13 | $-11.4909 | 7.69% | -84.18% |

По городам и станциям нет ни одной повторной official-группы с n≥2;
сравнивать их как устойчивые группы нельзя. Raw temperature targets
также нельзя объединять между °C/°F рынками без отдельной semantics
identity, поэтому задним числом такая группировка не строилась.

## Качество доказательств

- PROVEN: `0`
- PARTIAL: `886`
- NO_EVIDENCE: `260`
- exact journal entry receipts: `1146/1146`
- unique journal entry IDs: `996/996`
- duplicated journal entry ID groups: `80`
- model probability coverage: `1146/1146`
- model edge coverage: `1146/1146`
- official settlement receipts: `25/1146`
- runtime-open rows still present in source: `884/884`
- runtime-open source rows with official payout: `0/884`
- все позиции имеют weather evidence warnings; старые warnings и timestamp
  gaps не исправлялись и не реконструировались задним числом.

## Наиболее важные закономерности

1. Все позиции — YES; WeatherBuck не содержит независимой NO-выборки.
2. 80 position IDs повторяются; 150 дополнительных строк нельзя считать
   независимыми позициями или повторно связывать с одним exit.
3. 884 runtime-open уже календарно разрешимы: это lifecycle gap. Все 884 ещё
   присутствуют в source, но ни одна source-строка не несёт official payout;
   closeout-only нечего применить.
4. TP25/TP75 положительны по определению только среди достигших TP;
   незакрытые позиции нельзя считать нулевыми или победившими.
5. Официальная выборка слишком мала: 25 settlement из 1146 строк.
6. Концентрация показана строками без TOP-1/TOP-3/TOP-10; вывод должен
   опираться именно на них, а не на общий TP PnL.
7. `closed_replaced` — 237 записанных paper-закрытий из-за смены лидера,
   а не TP и не official settlement.
8. Model probability/edge покрыты, но все legacy позиции имеют weather
   evidence warnings, а у 56 отсутствует exact book timestamp.
9. TP против settlement можно честно сравнить только на 25 exact-token
   settlement; это диагностическая, не достаточная выборка.
10. Единственный official winner — `EPWA` / Warsaw 🇵🇱 / entry `44.0¢`;
    его entry evidence всё равно NO_EVIDENCE, а лучший price-band содержит
    всего два случая.

## Следующая гипотеза — только forward

Если WeatherBuck исследовать дальше, нужен отдельный frozen forward-тест
одной заранее выбранной TP-дорожки с exact entry book, continuous exact-token
lifecycle и official settlement. Старый портфель не должен определять фильтры
основной стратегии и не даёт разрешения на live.

## Safety

`runtime_writes=0`, `position_mutations=0`, `live_order_mutations=0`,
`strategy_changes=0`. WeatherBuck остаётся `closeout-only`.
