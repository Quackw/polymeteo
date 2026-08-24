# Transition causal chain — forward 2/2

## Простой итог

После технической границы
`TRANSITION_CAUSAL_CLOCK_FEATURE_DIAGNOSTICS_V1_20260824T124649Z`
появились два независимых новых station-day, которые прошли полный путь
`оперативное наблюдение → reached → atomic → FULL/SIMPLIFIED → тот же
причинный стакан → исполнимый edge` быстрее пяти минут.

Строгая техническая приёмка закрыта: `2/2 PROVEN`. Это не доказательство
прибыли и не разрешение на paper-entry. Обе карточки остались read-only с
`economic_action=NONE` и `paper_entry_allowed=false`.

## Первые два независимых случая

| Station-day | Reached | Источник наблюдал | Коллектор получил | Edge готов | Наблюдение→edge | Получение→edge |
|---|---:|---|---|---|---:|---:|
| KMIA / 2026-08-24 | 83°F | 13:02:41Z | 13:04:11Z | 13:04:49.772093Z | 128.772s | 38.772s |
| LFPB / 2026-08-24 | 26°C | 13:04:21Z | 13:05:12Z | 13:05:40.745228Z | 79.745s | 28.745s |

Оба случая возникли после границы 12:46:49Z и относятся к разным станциям и
разным экономическим station-day. Повторные generations одного reached не
использовались для выполнения `2/2`.

## Identity и причинный стакан

### KMIA

- request/reached id:
  `4a6d390999e6b5eb1704bc6059c73af3cc9dff9fe0bda47b81e77e7bf40c0e18`;
- generation:
  `d7e32349-bfab-48b4-a863-c5aa1dc9ce46`;
- target token:
  `66259700167912930356452587017978733170026378298571037788158449815354475686484`;
- book hash: `d1fe13f96c25d6de8b385bb9753449f04018e959`;
- causal book captured: `13:04:40.907249Z`;
- bid/ask: `0.001 / 0.008`, bid levels `1`, ask levels `10`;
- edge adapter: `ATOMIC_CAUSAL_BOOK_EXACT_MATCH`;
- edge verdict: `ACCEPTED / CAUSAL_EXECUTABLE_RAW_EDGE_PROVEN`.

### LFPB

- request/reached id:
  `95daa0c80c7ba37c06381a6dcdb5971544ab45111660bbf1f53c832e262edaee`;
- generation:
  `9e84c1e2-0610-4049-adb5-8714b1101b85`;
- target token:
  `29903791488646696718992224577987777359505489881612547256874007146604592277485`;
- book hash: `ea6310f6384618a4c6dd4e1b2e145f1ce59bfba4`;
- causal book captured: `13:05:25.767746Z`;
- bid/ask: `0.55 / 0.59`, bid levels `10`, ask levels `10`;
- edge adapter: `ATOMIC_CAUSAL_BOOK_EXACT_MATCH`;
- edge verdict: `ACCEPTED / CAUSAL_EXECUTABLE_RAW_EDGE_PROVEN`.

Дополнительный запас доказательства: SAEZ и EGLC позднее также дали независимые
двусторонние exact-book строки быстрее пяти минут. Они не нужны для выполнения
первых `2/2`.

## Почему счёт раньше был 0/2

До 13:04Z после границы ещё не существовало двух независимых новых station-day
со всеми обязательными признаками. Более ранние карточки либо занимали больше
пяти минут, либо были повторными generations того же station-day, либо имели
односторонний стакан без bid и поэтому не доказывали исполнимый edge.

Ноль был корректным срезом на тот момент. Он не означал, что цепочка перестала
работать; необходимые естественные события появились позднее.

## Связь с Кейптауном

FACT 17→18 и 18→19 произошли до границы 12:46:49Z и поэтому не могут быть
пересчитаны как forward-приёмка. Они остаются диагностическими. Новые KMIA и
LFPB доказывают, что тот же класс clock/delivery-дефекта после ремонта больше
не воспроизводится: downstream получил именно atomic book без nearest/later
fallback.

## Dale Proof

- **PROVEN:** два независимых новых station-day прошли полный причинный путь
  быстрее 300 секунд от source observation до edge.
- **PROVEN:** station/date/generation/token и book hash сохранены; adapter
  использовал `ATOMIC_CAUSAL_BOOK_EXACT_MATCH` без fallback.
- **PROVEN:** bid, ask и depth присутствовали; edge рассчитан как исполнимый.
- **PROVEN:** trading mutations `0`; positions, owner, sizing, TP и PnL не
  менялись; live/orders/risk/Telegram выключены.
- **NO_EVIDENCE:** прибыльность Transition V2, официальный результат этих
  переходов и realised paper TP.
- **CONTRADICTED:** утверждение, что после repair нет ни одного полного
  естественного случая.

## Вердикт

`PROVEN — FORWARD_CAUSAL_CHAIN_2_OF_2`

Следующая модельная или paper-граница должна быть отдельным решением. Этот
отчёт сам ничего не активирует.
