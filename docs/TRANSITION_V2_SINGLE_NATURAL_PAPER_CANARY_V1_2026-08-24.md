# Transition V2 single natural paper canary v1

## Итог

После disabled provenance gate `2/2` на Server68 включена отдельная
paper-only boundary ровно для одной естественной позиции. Первая позиция
создалась автоматически по первой подходящей карточке; город вручную не
выбирался. Multi-station режим не активирован.

## Activation boundary

- contract:
  `TRANSITION_V2_NATURAL_PAPER_SINGLE_CANARY_V1_20260824T153803Z`;
- status: `ACTIVE_SINGLE_NATURAL_CANARY`;
- activated at: `2026-08-24T15:38:03Z`;
- maximum new positions: `1`;
- baseline cards: `647`;
- pre-activation processed cards: `17`.

Backup:
`/opt/weather-hunt/backups/transition-v2-single-natural-paper-canary-v1-20260824T153803Z/`.

## Первая естественная позиция

- station-day: `LLBG | 2026-08-24`;
- reached: `33°C`;
- exact-next: `YES 34°C`;
- book time: `2026-08-24T15:41:52.444155Z`;
- generation:
  `8ef9cf33-8813-4df3-bc66-5fbd9b51d63c`;
- token:
  `69703894578080109535702057933727723692608025081575128712724271401176714061117`;
- book hash: `dd581aee3fa7539317668ba4c5751fa689b38d03`;
- best ask / executable VWAP: `0.003 / 0.003`;
- best bid at entry: отсутствовал;
- gross paper cost: `$1.00`;
- shares: `333.33333333`;
- observed fee: `$0.04985`;
- total paper cost: `$1.04985`;
- FULL_CONTROL calibrated P(next): `0.0138520507454031`;
- FULL_CONTROL net value/share: `0.010702500745401603`, `VALUE_PASS`;
- SIMPLIFIED_SHADOW P(next): `0.00893247258303439`, economic influence
  `false`;
- receipt: `ONE_NATURAL_PAPER_CANARY_FILLED`;
- owner count / position count: `1 / 1`;
- live order mutations: `0`.

Identity доказана одной цепочкой:

`source request = reached event → generation → exact token → same book hash →
frozen execution → fee → FULL value`.

Новый/ближайший/поздний стакан не искался.

## Что это пока не доказывает

- Open executable mark отсутствует: bid на момент входа не было.
- Realized paper TP отсутствует.
- Official settlement отсутствует.
- Прибыль и преимущество стратегии этой позицией ещё не доказаны.
- Multi-station owner isolation доказан тестами, но natural multi режим не
  активирован до полного lifecycle этой позиции.

## Tests и runtime

- Targeted activation tests: `67 passed`.
- Full suite: `6121 passed`, `29 skipped`, `180 subtests`, failures `0`.
- Runtime topology: `111/111 PROVEN`.
- Canonical entrypoints: `120 matched`, `0 unregistered`, `0 mismatch` до
  activation; activation files добавлены в оба manifests.
- Runtime identity: `PROVEN`.
- `systemctl --failed`: пуст.

## Safety

- FULL_CONTROL — единственный economic owner.
- SIMPLIFIED_SHADOW не создаёт позицию и не спасает отклонённый FULL.
- Formula, heating, exact-next, value threshold, sizing, TP, settlement и
  действующая старая cohort не менялись.
- Новая позиция хранится в отдельном bridge state и не смешивается со старым
  paper portfolio/PnL.
- Live trading, real orders, production risk и Telegram decision influence
  выключены. Server174 не менялся.

## Dale Proof

- single-natural activation boundary: **PROVEN**;
- exact causal-book identity: **PROVEN**;
- FULL/SIMPLIFIED isolation: **PROVEN**;
- one-position cap: **PROVEN BY CONTRACT/TEST**, natural second eligible card
  ещё не появилась;
- zero live mutations: **PROVEN**;
- paper lifecycle: **PARTIAL** — entry есть, mark/TP/official close нет;
- strategy profit: **NO_EVIDENCE**;
- multi-station natural evidence: **NO_EVIDENCE / NOT ACTIVATED**.

## Следующий gate

Сопровождать только эту позицию до доказанного executable mark/TP либо
official closeout, не смешивая виды результата. После полного lifecycle
зафиксировать `single_canary_proof_id`. Только затем отдельной boundary можно
снять глобальный cap, сохранив `1 owner per station-day`.
