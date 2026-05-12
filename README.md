# Polymeteo

Рабочий набор скриптов для мониторинга погодных рынков, анализа METAR/TAF и уведомлений в Telegram.

## Что уже улучшено

- секреты вынесены в `.env`
- добавлены общие проектные пути и runtime-инфраструктура
- закрыта локальная структура: `/Users/mac/Documents/Погода` ведёт в canonical Git workspace
- добавлен structure guard для контроля мусора, runtime-файлов и root-level модулей
- добавлен reviewer-facing quality gate: `scripts/project_quality_gate.sh`
- вынесен общий HTTP/Telegram слой
- добавлен аудит в `docs/AUDIT_2026-04-09.md`
- добавлены smoke/full-тесты; последний полный локальный прогон: `1252 passed, 4 skipped`

## Быстрый запуск

1. Создать и заполнить `.env` по примеру `.env.example`
2. Установить зависимости:

```bash
python3 -m pip install -r requirements.txt
```

`requirements.txt` в корне — единственный install target для runtime, LTAC и ensemble/audit-скриптов. Файл `analysis/requirements-ltac.txt` оставлен только как совместимость/памятка и не должен использоваться отдельно.

3. Запустить основной бот:

```bash
python3 polymeteo_unified.py
```

## Основные файлы

- `polymeteo_unified.py` — основной Telegram-бот и unified monitor
- `night_runner.py` — ночной планировщик
- `project_config.py` — конфиг из окружения
- `project_paths.py` — безопасные project-relative пути
- `project_runtime.py` — общий HTTP/Telegram/runtime слой
- `docs/PROJECT_STRUCTURE_MAP.md` — карта структуры проекта
- `docs/LOCAL_PROJECT_STRUCTURE.md` — локальная canonical/legacy структура
- `scripts/project_structure_guard.py` — аудит структуры и tracked junk

## Проверки

Главная быстрая проверка перед push/deploy:

```bash
bash scripts/project_quality_gate.sh
```

Полная проверка:

```bash
bash scripts/project_quality_gate.sh full
```

Legacy unittest:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

Быстрый structural guard:

```bash
python3 scripts/project_structure_guard.py
python3 scripts/local_project_structure_audit.py
```

## Audit Status

Reviewer-facing чеклист: `docs/PROJECT_REVIEW_READINESS.md`.

Последний исторический полный аудит проекта: `reports/audit/09_final_summary.md`.

Текущий локальный health после ревизии:

- `bash scripts/project_quality_gate.sh` зелёный
- full pytest: `1252 passed, 4 skipped`
- `scripts/project_structure_guard.py` зелёный: tracked junk `0`, unexpected root modules `0`

Ремедиация P0/P1 начата и основные блокеры уже закрыты:

- full unittest suite зелёный после фикса station card/trade snapshot consistency
- py_compile cache issue исправлен через безопасный test-local compile cache
- зависимости сведены в единый root `requirements.txt`
- `.gitignore` расширен для runtime/data/log isolation
- preview gate разобран в `reports/audit/10_preview_gate_analysis.md`

## Known Issues

- London остаётся gated для реальной торговли, пока WU/EGLC settlement mismatch не закрыт evidence factory.
- Paris Tmin нельзя повышать до `trading-ready`, пока нет одновременно settlement `>=7/10` и CLOB `>=10` unique snapshots.
- Preview gate безопасен, но строгий: текущие блоки остаются намеренными policy/evidence gates, а не runtime permission.
- Root-level Python-модулей всё ещё много; переносить их нужно маленькими доменными пачками только после зелёных тестов.
- Root-level Python-модули теперь покрыты allowlist-файлом `config/root_python_allowlist.txt`; новый root-модуль должен быть осознанным решением, а не случайным файлом.
