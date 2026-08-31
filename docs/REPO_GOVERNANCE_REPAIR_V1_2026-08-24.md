# Repo Governance Repair v1 — 2026-08-24

## Простой итог

Git был безопасным и синхронизированным, но свежий обязательный аудит нашёл
реальную административную очередь: `27` программ не были зарегистрированы в
каталоге и `2` постоянных контрольных разбора лежали в каталоге генерируемых
отчётов.

Исправлены только эти доказанные нарушения. Рабочие модули, импорты, systemd,
runtime, модель и торговые контракты не перемещались и не менялись.

## Что изменено

- Все `27` программ добавлены в `docs/script-catalog.md` с явными статусами,
  владельцами, безопасностью запуска и наличием systemd/cron-потребителя.
- `JULY24_FIVE_CITY_FORENSIC_REPLAY.md` и
  `WEATHERBUCK2_18_CASE_FORENSIC_2026-07-30.md` перенесены из
  `reports/analysis/` в `docs/control_cases/` без потери содержания.
- `docs/control_cases/README.md` теперь объясняет назначение этих двух
  постоянных контрольных материалов.

## Что намеренно не менялось

- `80` корневых Python-файлов не перемещались: структура guard доказывает
  `3` runtime contracts, `77` compatibility wrappers и `0` неожиданных файлов.
- Два оставшихся высокорисковых импорта из `polymeteo_unified.py` не трогались:
  у них уже есть canonical legacy implementations и проверенные root wrappers;
  перенос импорта не устраняет пользовательскую проблему, но затрагивает
  главный runtime.
- Крупные tests/scripts/docs остаются review queue, а не разрешением на
  удаление или механическое дробление.

## Проверка

- `repo_hygiene_audit`: `issues=0`.
- `repo_hygiene_status_board`: `blocker_surfaces=0`, `total_blockers=0`.
- `script_catalog_inventory`: `uncataloged=0`, stale entries `0`.
- `project_structure_guard`: tracked junk `0`, unexpected root Python `0`,
  missing contracts/wrappers/allowlist `0`.
- `docs_inventory`: governance gaps `0`.
- `reports_analysis_inventory`: governance gaps `0`, archive candidates `0`.
- `git diff --cached --check`: clean.

Итоговый статус hygiene — `review`, а не `blocker`: оставшиеся `38` строк —
это контролируемые обзоры размера тестов, программ, документов и пакетов. Они
не доказывают неправильную раскладку и не должны запускать массовый refactor.

## Влияние на торговлю

- Количество paper-входов: без изменений.
- Выбор корзины, FULL/SIMPLIFIED, sizing, TP и owner: без изменений.
- Позиции, cohort и PnL: без изменений.
- Server68/Server174, systemd и activation boundaries: без изменений.
- Live trading, orders, risk и Telegram остаются выключенными.

## Rollback

Откат ограничен тремя документальными операциями: удалить добавленные строки
каталога и вернуть два markdown-файла в прежние пути. Runtime rollback не
нужен, потому что runtime не менялся.
