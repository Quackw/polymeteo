# Мюнхен, 25 августа 2026 — поздние 17°C и граница источника

## Короткий вердикт

Скриншот показывает, что рынок в конце сосредоточился на 17°C, но не доказывает ни официальный settlement, ни исполнимую возможность Polymeteo до переоценки. Быстрый контур WU увидел 17°C на EDDM в 17:20 local, а Polymeteo получил это значение через 10 минут 8 секунд. Для данного market/event официальный источник в правилах — NOAA WRH, поэтому WU не имел права автоматически менять authoritative reached. Fail-closed защита сработала: paper-entry и подмена источника не произошли.

Статус кейса: `НЕ ДОКАЗАНО` для утверждения «Polymeteo мог причинно и исполнимо купить YES17 до роста рынка».

## Что видно на скриншоте

- рынок: максимальная температура в Мюнхене 25 августа;
- видимые корзины: 16°C, 17°C, 18°C, 19°C;
- на момент скриншота: 17°C — 99.6%, остальные — менее 1%;
- в конце графика 17°C быстро поднимается почти к 100%;
- скриншот не содержит точного курсорного времени, книги заявок, глубины, minimum order, позиции или официальной отметки resolution.

Поэтому график — доказательство позднего рыночного консенсуса, но не причинной цены входа.

## Погодная хронология, доступная сейчас

Источник ниже — сохранённый WU intraday для EDDM. Он полезен как FAST/оперативное наблюдение, но не является authoritative для этого конкретного рынка.

| Время EDDM local | Температура |
|---|---:|
| 10:20–10:50 | 16°C |
| 11:20–14:20 | в основном 15°C |
| 14:50–16:50 | 15–16°C |
| 17:20 | впервые 17°C |
| 17:50–18:50 | 17°C |
| 19:20 | 16°C |

Это не ровный дневной прогрев, а позднее восстановление после долгого плато. Последний шаг был обычным `16 → 17`, без пропуска промежуточного градуса.

- source observation: `2026-08-25T15:20:00Z`;
- first seen Polymeteo: `2026-08-25T15:30:08Z`;
- observation-to-receipt: `608 секунд`;
- WU day high: 17°C, но дневная сводка ещё была open/provisional;
- официальный NOAA closeout: `NO_EVIDENCE — station_day_registered_closeout_not_due`.

## Граница источника

Runtime source identity для точного события `highest-temperature-in-munich-on-august-25-2026` доказывает:

- station: EDDM;
- unit: whole °C;
- timezone: Europe/Berlin;
- authoritative provider: NOAA WRH timeseries, колонка Temp;
- прежний passport/configured provider: WU;
- обнаруженный конфликт: `source_family_mismatch:WU!=NOAA_WRH`;
- требуется event-level hard override;
- settlement station identity сама по себе совпадает: EDDM.

То есть физическая станция та же, но провайдер расчёта рынка другой. Матчить только по городу или ICAO недостаточно.

## Сверка контуров

Для `EDDM | 2026-08-25` проверены актуальные поверхности:

| Контур | Результат |
|---|---|
| Transition V2 Canary cards | 0 |
| Natural paper bridge receipts/lifecycle | 0 |
| OWNER_BLOCKED_SHADOW receipts/lifecycle | 0 |
| Source divergence shadow receipts/lifecycle | 0 |
| Operational edge shadow receipts | 0 |
| Station max jump atomic requests/results | 0 |

Следовательно, нет exact-token causal book, model probability, executable edge, paper-entry, TP или PnL, которые можно честно приписать этому дню.

## Что сработало и что осталось неизвестным

Сработало:

- WU не стал authoritative только потому, что первым увидел 17°C;
- source-family mismatch был обнаружен;
- не создана фиктивная paper-позиция;
- торговых mutations — 0.

Не доказано:

- точное время первого NOAA WRH подтверждения 17°C;
- совпало ли оно с движением рынка;
- какая была исполнимая цена YES17 до движения;
- была ли достаточная глубина и minimum order;
- официальный финальный outcome.

## Сравнение с предыдущим Мюнхеном

В реестре есть Мюнхен 20 августа, где исследовался оперативный WU-сигнал и причинный YES25. Текущий день нельзя механически объединять с ним: станция EDDM совпадает, но market-level provider contract 25 августа указывает NOAA WRH. Это повторно подтверждает необходимость event-specific source contract.

## Решение

`ПОКА НАБЛЮДАЕМ`.

Transition V2, вероятности, корзины и пороги по одному скриншоту не менять. На следующем полном EDDM market-day после source-authority boundary нужно forward-доказать:

`NOAA authoritative reached → atomic exact-token book → Transition V2 evaluation → executable edge`

WU при этом остаётся FAST/shadow-сигналом. Если NOAA позже подтверждает то же значение, отдельно измеряется lead time; если нет — фиксируется FAST unconfirmed.

## Следующий проверяемый вопрос

Успевает ли event-specific NOAA WRH reached для EDDM породить точный causal book до основной переоценки рынка, а WU — дать измеримый lead time без влияния на authoritative reached?
