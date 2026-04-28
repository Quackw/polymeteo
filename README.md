# Polymeteo

Рабочий набор скриптов для мониторинга погодных рынков, анализа METAR/TAF и уведомлений в Telegram.

## Что уже улучшено

- секреты вынесены в `.env`
- добавлены общие проектные пути и runtime-инфраструктура
- закрыта локальная структура: `/Users/mac/Documents/Погода` ведёт в canonical Git workspace
- добавлен structure guard для контроля мусора, runtime-файлов и root-level модулей
- вынесен общий HTTP/Telegram слой
- добавлен аудит в `docs/AUDIT_2026-04-09.md`
- добавлены базовые smoke-тесты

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

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

Быстрый structural guard:

```bash
python3 scripts/project_structure_guard.py
python3 scripts/local_project_structure_audit.py
```
