# Milan / LIMC — 2026-08-03 — late reheat and date mismatch

Режим: причинный paper/shadow replay. Live, Telegram, risk и orders не менять.

## Источники истины

- market/settlement station: `LIMC`;
- official settlement path: WU daily history LIMC, whole degrees Celsius;
- aviation context: LIMC METAR/enriched weather, observation-only;
- market: Polymarket event `highest-temperature-in-milan-on-august-3-2026`;
- на момент фиксации событие open, 36°C — provisional market leader.

## Факты, которые replay обязан сохранить

- fast-current: 27°C 07:58, 31°C 10:58, 34°C 12:58 local;
- enriched: 35°C около 14:20; running max 36°C не позднее 15:20;
  повторная current 36°C около 16:50; затем охлаждение;
- сухо, без грозы/дождя; dew point около 15–17°C; ветер 3–8 kt;
- shortwave около 823 W/m² 14:15–14:30, 788 W/m² 15:20,
  694 W/m² 16:40;
- 36 YES: 0.54/0.57 в 12:00, 0.76/0.77 в 15:00,
  0.32/0.35 в 16:00, 0.17/0.49 в 16:30, 0.95/0.98 в 17:00;
- 35 YES: 0.37/0.40 в 12:00, 0.12/0.18 в 15:00,
  0.65/0.67 в 16:00;
- все времена — Europe/Rome; quote и weather timestamps сохраняются отдельно.

## Обязательные проверки

1. Fast-current не может использовать event URL или market date 1 августа для
   наблюдения 3 августа.
2. Ошибка выбора события не прекращает сохранение погоды правильной local date.
3. `weather_snapshot_utc` не может быть позже `decision_utc` в frozen entry
   passport; более поздняя погода пишется только в reassessment.
4. WU running max и METAR running max разделены; aviation context не подменяет
   официальный final.
5. Current YES, current NO, +1 YES, +1 NO и +2 YES имеют одно поколение либо
   явный `source_missing`; ни одно наблюдение не удаляется.
6. Replay использует реальный bid старой позиции и ask новой, глубину, VWAP,
   спред, комиссии и стоимость переключения.
7. Расширение спреда 36 YES около 16:30 не сворачивается в одну mid-price.
8. Сценарии quick/partial/hold/replace считаются параллельно.
9. Официальный payout остаётся `final_not_published`, пока событие не закрыто.

## Ожидаемый причинный вывод

Случай должен распознаваться как поздний повторный прогрев и временный
рыночный переворот 36→35→36. Он не должен засчитывать legacy-вход 36°C от
2 августа как доказанный погодой и не должен считать поздний NO 37°C по
0.999 значимым источником прибыли.

## Результат ремонта 3 августа, 18:15 UTC

Причина подтверждена и технически закрыта в paper/shadow-контуре:

- WU fast-current теперь хранит состояние по `station + local_date`; максимум
  прошлого дня не может стать максимумом нового дня;
- свежая погода LIMC больше не получает market date/event URL от старого
  рынка. При отсутствии рынка пишется `source_missing`, а наблюдение
  продолжает сохраняться;
- время фактического наблюдения проверяется относительно времени стакана.
  Будущая, устаревшая и несовпадающая по дате погода сохраняется в
  `rejected_observation` с `decision_influence=false`;
- WU fast-current включён в то же атомарное поколение, что и все книги
  лестницы, но его сырые C/F не превращаются автоматически в settlement
  bucket;
- два canary-поколения на сервере 68 содержали по 1716 книг, 0 fetch errors и
  разные generation ID. Автоматический verifier вернул `PASS`;
- в проверенном LIMC-поколении WU current был 32°C, running max 34°C,
  `bucket_projection_status=not_permitted`; WU и книги имели один generation
  ID;
- новый бумажный проход завершился успешно. Он сохранил поздние LIMC-факты как
  наблюдения и явно отверг будущие погодные снимки; старые позиции и исходы не
  переписывались;
- локально: `4579 passed`, `21 skipped`, `178 subtests passed`; сервер 174
  подтвердил Python 3.12 compatibility из `/tmp`, исполнительный runtime не
  изменялся.

Live, Telegram, risk и orders не менялись. Это доказывает корректность
технического ремонта, но не прибыльность стратегии и не официальный исход
рынка 3 августа.
