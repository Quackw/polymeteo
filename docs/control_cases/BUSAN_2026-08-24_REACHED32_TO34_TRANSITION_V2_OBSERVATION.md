# Пусан / RKPK — 2026-08-24, прогрев 30→34°C и наблюдения Transition V2

Только paper/shadow forensics. Кейс не разрешает live-сделки и не меняет
формулу, корзину, размер, owner, TP, риск, ордера или Telegram.

## Простой итог

Оперативный источник на расчётной станции RKPK последовательно увидел
30→31→32→33→34°C. После reached32 система получила причинный стакан YES33
примерно по 1.9–2.1¢ и обе оценки Transition V2 считали следующий градус очень
вероятным. После reached33 причинный стакан YES34 также был сохранён примерно по
27¢, но downstream-строка получила `CAUSAL_MARKET_CLOCK_INVALID`. После reached34
обе оценки всё ещё давали заметную вероятность YES35, тогда как скриншот позднее
показывает 34°C около 96% и 35°C около 4%.

Это полезный диагностический день: погодный глаз и atomic capture работали,
32→33 был доставлен полностью, а 33→34 показал старый разрыв порядка времён.
События произошли до boundary `SOURCE_TRIGGER_PRE_LADDER_CAUSAL_CARRY_V1_20260824T054900Z`,
поэтому кейс не засчитывается в новые canary 2/2 и не доказывает сегодняшний
ремонт.

## Причинная хронология

| UTC / Пусан | Оперативный максимум | Atomic / рынок | Transition V2 |
|---|---:|---|---|
| `23:52:20Z` / 08:52 | 30°C | receipt `00:00:06Z` | контекст |
| `00:12:19Z` / 09:12 | 31°C | receipt `00:21:08Z` | контекст |
| `01:02:17Z` / 10:02 | 32°C | book YES33 `01:03:34Z`, bid/ask `0.002/0.019`, hash `6a8c37…` | FULL 94.51%, SIMPLIFIED 93.75%; observation only |
| `01:22:15Z` / 10:22 | 33°C | book YES34 около `01:27Z`, bid/ask `0.24/0.27`, hash `413949…` | FULL 89.25%, SIMPLIFIED 87.38%; `CAUSAL_MARKET_CLOCK_INVALID` |
| `03:02:08Z` / 12:02 | 34°C | book YES35 около `03:11Z`, bid/ask `0.41/0.49`, hash `b991ec…` | FULL 66.38%, SIMPLIFIED 59.96%; observation only |

Все три atomic capture уложились в пять минут после получения источника:
примерно 11.5, 50.7 и 76.2 секунды. Это доказывает скорость atomic-слоя, но не
наличие paper-entry.

## Погода и городской контекст

- Station identity: `RKPK`, timezone `Asia/Seoul`, рынок в °C.
- При reached32 модели давали дневной максимум примерно 32.87–33.92°C; текущая
  строгая станция ещё отставала от быстрого источника.
- При reached33 глобальные прогнозы оставались около 32.56–34.68°C.
- При reached34 городской профиль ещё находился внутри типичного окна пика:
  медиана около 13:09 local, но выборка профиля всего 3 дня.
- Поэтому оценка продолжения к 35°C объяснима, однако её величина выглядит
  завышенной, если официальный итог подтвердит 34°C. Один день не разрешает
  менять модель или пороги.

## Стакан и исполнимость

- YES33 после reached32: ask `0.019`; $1 давал около 46.86 shares. Нормализация
  до 6 shares стоила около $0.114. Причинный стакан и размер доказаны; комиссия
  и чистая доходность не доказаны.
- YES34 после reached33: ask `0.27`; $1 давал около 3.70 shares и не проходил
  внешний минимум 5. Пять shares стоили бы $1.35, но допустимость итогового
  размера по всем cost/risk caps этим кейсом не доказана.
- YES35 после reached34: ladder около `0.49/0.50`; 6 shares стоили около $2.95.
  Это только наблюдение, не позиция.

Графическая линия без bid/depth не считается исполнимым TP. На скриншоте нет
точного курсора, поэтому из него нельзя восстановить причинную цену или выход.

## Сверка результатов

- **Paper-entry Transition V2:** не найден; `economic_action=NONE`.
- **Realized paper TP:** нет.
- **Open mark:** нет позиции Transition V2, значит считать нечего.
- **Official settlement:** `NO_EVIDENCE`; closeout ещё не наступил.
- **Скриншот:** рынок позднее оценивал 34°C примерно в 96%, 35°C примерно в 4%;
  это рыночное мнение, не официальный settlement.

## Dale Proof

- **PROVEN:** точная RKPK identity; последовательность 30→34; три atomic books;
  capture latency <5 минут; полная доставка 32→33 в Transition V2.
- **PARTIAL:** 33→34 — книга и вероятности существуют, но downstream edge был
  отвергнут по causal clock; окончательная исполнимость после всех caps не доказана.
- **NO_EVIDENCE:** официальный победитель, realized PnL, исполнимый TP/выход,
  прибыль Transition V2.
- **CONTRADICTED:** утверждение, что этот день уже является post-boundary canary
  или что Transition V2 открыла прибыльную бумажную позицию.

## Решение по ремонту

Новый модельный ремонт по одному Пусану не нужен. `CAUSAL_MARKET_CLOCK_INVALID`
остаётся контрольной сигнатурой старого, pre-boundary пути. Следующие два
естественных события после boundary должны доказать exact
station/date/generation/token link без этого отказа. Если сигнатура повторится
после boundary, это будет свежим доказательством технического дефекта доставки.

## Learning fingerprint

- `case_id`: `busan-2026-08-24-reached32-to34-transition-v2-observation`
- `failure_layer`: `downstream causal market clock / near-peak calibration`
- `failure_mode`: `reached33 book existed but edge row was invalidated; reached34 continuation probability may be too high`
- `weather_edge`: `strong for 32→33; directionally useful for 33→34`
- `timing_edge`: `atomic capture 11.5–76.2 seconds after receipt`
- `execution_edge`: `YES33 proven; YES34 partial because venue minimum and final caps`
- `repair_hypothesis`: `no new model change; require post-boundary exact-link canaries`
- `repair_test_status`: `preboundary_diagnostic_only`

Скриншот SHA256:
`cc9937beb9cb647daf91097d47a371cc3a41e8ca92dc46811149a09bb9387c67`.
