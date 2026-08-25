# Тайбэй 25 августа 2026 — ранний YES29 занял день, выигрышный YES30 остался наблюдением

## Проверяемое утверждение

После достижения RCSS 29°C контур Transition V2 причинно и исполнимо увидел
YES30 до поздней финальной переоценки рынка, но новую paper-позицию не создал,
поскольку `RCSS|2026-08-25` уже принадлежал более ранней позиции YES29.

Вердикт: **PARTIAL**. Причинное наблюдение YES30 и его стакан доказаны. Скрин и
открытая строка WU history указывают на максимум 30°C, но официальный settlement
ещё не финализирован. Поэтому это доказанный пропуск paper-наблюдения, а не
доказанная упущенная прибыль.

## Якорь скриншота

- Файл сохранён: `2026-08-25T12:14:52+03:00` (proxy, не время точки графика).
- SHA256: `d0ba90610f4d92b945e06e705877a6d21ea91d128b8240f7a2c95cfe87bf2e54`.
- Видно: 30°C — 99.9%; 31°C и 32°C — ниже 1%; поздний резкий переход 30°C
  к почти 100%.
- Скрин не доказывает точное время движения, глубину стакана, fill или
  официальный settlement.

## Погода и причинная временная шкала

Станция рынка: `RCSS`, часовой пояс `Asia/Taipei`, единица рынка °C.

Оперативный источник `wu_fast_current` записал последовательность reached:

| Reached | Наблюдение UTC | Local | Готовая оценка после ingest |
|---|---:|---:|---:|
| 27°C | 18:18:41 | 02:18:41 | 22.70 s; признаки модели неполны |
| 28°C | 23:18:22 | 07:18:22 | 28.68 s |
| 29°C | 23:48:19 | 07:48:19 | 36.06 s |
| 30°C | 01:18:07 | 09:18:07 | 24.67 s |
| 31°C | 01:28:07 | 09:28:07 | 26.33 s |

После ingest контур работал быстро. Но source observation → ingest занимал
231, 564, 32, 243 и 306 секунд. `source_first_seen_at` отсутствует, поэтому
полная latency от первого появления у провайдера не доказана.

Строгая WU history на `2026-08-25T09:33:09Z` показывает открытый daily max
30°C (`current_day_summary_open`, не finalized). Получасовые RCSS наблюдения
также доходят до 30°C в 09:00 local и затем снижаются. При этом быстрый источник
удерживает provisional max 31°C, хотя его текущий `temp_max_24h_native=30` и
observation ID/name отсутствуют. Следовательно, reached31 нельзя использовать
как официальный факт до закрытия дня.

## Модели, стакан и исполнение

После reached28 был создан paper owner на YES29:

- вход: 5 shares × 20¢ = $1.00;
- комиссия: $0.04; total cost $1.04;
- FULL calibrated P(next): 91.15%; SIMPLIFIED: 92.77%;
- exact generation `20a0df6f-cff8-4d17-bacf-aa9100fcba8f`;
- exact causal book hash `3c365aa23733df7ec082bcffd96240273ee07f2a`;
- статус позиции: OPEN; realized TP отсутствует;
- лучший доказанный executable bid в lifecycle: 17¢, поэтому TP25 не достигнут;
- последний open mark: `-$1.03525` при bid 0.1¢.

После reached29 обе модели увидели YES30:

- решение: `2026-08-24T23:49:17.755498Z` = 07:49:17 local;
- causal book: bid 22¢ / ask 30¢; 25 shares на ask 30¢;
- minimum order 5 shares, tick 1¢;
- исследовательский fill 6 shares × 30¢ = $1.80;
- FULL calibrated 84.35%, raw edge +48.43 п.п.;
- SIMPLIFIED calibrated 86.12%, raw edge +49.74 п.п.;
- exact token и book matched, fallback отсутствовал.

Однако economic action этого calibration-слоя был `NONE`, а natural bridge
не мог создать второго владельца того же station-day. Поэтому выигрышный по
текущему графику YES30 остался причинным наблюдением, а не второй paper-сделкой.

После reached30 оценки YES31 были заметно слабее: FULL 59.51% и SIMPLIFIED
57.75% при causal ask 37¢. Поздний независимый ladder-radar правильно оставил
31/32 только WATCH_ONLY: дождь, near-peak, grade D, trust 0.17, IFS/AIFS против,
WU/METAR divergence 2°C. Ни 31, ни 32 не дали положительного TP.

## Сверка производителей

- `Transition V2 FULL_CONTROL`: создал единственную paper-позицию YES29.
- `SIMPLIFIED_SHADOW`: записал сравнимую вероятность, economic influence false.
- `Transition calibration edge`: доказал exact-book YES30/31/32, action NONE.
- `Natural paper lifecycle`: сопровождал только exact token YES29; TP не было.
- `Ladder regime radar`: 31/32 WATCH_ONLY, без позиции и без ордера.
- `Airport degree transition shadow`: сохранил физические наблюдения, но
  обнаружил конфликт operational31 против strict30; decision influence false.
- `Paper harvest board`: увидел 30°C только поздно по 99.95¢ и справедливо
  пометил `NO_MONEY/missing_depth`.

Производители не складываются в одну стратегию. Live order mutations: 0.

## Сравнение с прежними случаями

- Карачи 22.08: тот же паттерн полезного X→X+1 и ложного operational X+2, но
  там дополнительно был конфликт station identity и отсутствовал downstream
  executable book. В Тайбэе book-link уже работает.
- Лондон 22.08 и Кейптаун 24.08: ранняя exact-next ступень была полезна, а
  следующая ступень возле пика стала отрицательной calibration row.
- Пусан 24.08: похожая near-peak overconfidence, но в Тайбэе уже существует
  настоящая natural paper-позиция и доказанный lifecycle.

## Решение и незакрытые доказательства

По одному Тайбэю нельзя разрешать второго owner или менять TP. Нужен отдельный
shadow-тест политики: сравнить `first station-day owner` с последовательным
`latest reached exact-next observer` на независимых днях, не создавая второй
paper-entry. Отдельно следует считать source31 как conflict row и не размечать
31→32 до finalized settlement source.

Остаётся получить:

1. finalized WU daily history и официальный Polymarket settlement;
2. точный максимальный executable bid YES29 после входа из полного lifecycle;
3. независимую статистику: сколько first-owner позиций проигрывают, когда
   следующая причинная карточка того же дня указывает на финального победителя;
4. forward identity для оперативного источника с observation ID/name.

До этого прибыль Тайбэя: **не доказана**. Реальная paper-линия сейчас имеет
open mark `-$1.03525`, realized TP `0`, official settlement `0`.
