# WU source measurement closure v1 — Dale Proof

## Простой итог

Система теперь сохраняет каждый успешный оперативный WU-опрос, а не только
новый максимум. Отдельная линия обязательно получает окончательную историю
предыдущего и позапрошлого местного дня. Это позволяет различить пропущенный
пик, временное исправленное значение и настоящий итог источника.

Ремонт измерительный: он ничего не разрешает и не запрещает в учебной торговле.

## Что изменено

- append-only журнал `outputs/wu_fast_current_polls/YYYY-MM-DD.jsonl`;
- для каждого опроса: station/date, observation/receipt time, temperature,
  running maximum, реальный интервал, endpoint identity и поколение источника;
- `closing_state.json` хранит компактное состояние D+1/D+2;
- `closing_journal.jsonl` хранит воспроизводимые ответы closing history;
- финализированная station-date повторно не запрашивается;
- обрабатываются только станции, чей контракт требует WU history;
- ошибка создаёт видимый `RECEIPT_ERROR`, но не меняет paper lifecycle.

## Две отдельные границы

1. all-poll journal: `2026-08-20T11:19:19+00:00`;
2. closing history: `2026-08-20T11:19:31+00:00`.

## Dale Proof

### PROVEN

- Первый all-poll canary: 12/12 ответов записаны, включая неизменившиеся
  температуры. Для ротационных MMMX/MPMG/NZWN фактический интервал около
  `290 секунд` стал видимым.
- Closing canary 1: выбранные 12 станций дали 22 финализированные даты; одна
  чужая HKO-цель вернула видимую ошибку.
- Область исправлена до WU-only; следующие canary завершились с `0` ошибок.
- Финальное состояние: `90` финализированных station-day, необработанных
  станций `0`, повторный проход выбрал `0` уже закрытых целей.
- Узкий набор: `72 passed`.
- Полный набор: `6194 passed`, `29 skipped`, `180 subtests passed`.
- Timer fast-current и history-source active; service results success.

### PARTIAL

- Ещё нет нового естественного расхождения после границ, поэтому классификация
  `MISSED_POLL` против `SOURCE_CORRECTION` пока не проверена на новом случае.
- Журнал увеличивает диск примерно линейно; фактический суточный объём надо
  проверить после полного дня и подключить к существующему архивированию.

### NO_EVIDENCE

- Улучшение прибыли не доказано и не заявляется: измерительные линии не имеют
  денежных полномочий.

### CONTRADICTED

- Представление, что старый архив уже позволял восстановить каждый poll и
  финальную D+1/D+2 history, опровергнуто отсутствующими poll rows и history.

## Что намеренно не менялось

Heating, remaining heat, exact-next, bucket selection, price rules, minimum 5
shares, sizing, owner, replacement, TP25/50/90 и позиции не менялись. Live,
orders, risk и Telegram выключены.

## Rollback

Backup:
`/opt/weather-hunt/backups/source_measurement_closure_v1_20260820T110000Z`.
Вернуть два Python-файла, systemd service и manifests, выполнить
`systemctl daemon-reload`. Новые журналы можно оставить как read-only evidence;
их удаление для rollback не требуется.
