# Deployment Cleanup Report

Дата: 2026-05-11

Цель: подготовить локальный проект Polymeteo к приватному GitHub-репозиторию и будущему VPS/server deploy.

## Что очищено локально

- Удалены Python-кэши: `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`.
- Удалены `.DS_Store` вне `.git`.
- Удалены временные файлы `.tmp_nightly_source_*.json`.
- Удалён одноразовый установщик `Miniforge3-MacOSX-arm64.sh`.
- Удалены корневые runtime-логи: `polymeteo.log`, `night_runner.log`, `bot_restart.log`, `bot.log`.

## Что оставлено локально, но не пойдёт в GitHub

- `.env` с локальными ключами.
- `data/`, `reports/`, `logs/`, `runtime/`, `backups/`.
- Большие JSONL/CSV/runtime-файлы.
- PDF-исследования и локальные статьи.
- Virtualenv/conda окружения.

## Что усилено в `.gitignore`

- `*.jsonl`
- `*.sqlite`, `*.db`, `*.duckdb`
- `*.parquet`
- `*.grib`, `*.grib2`, `*.idx`, `*.nc`
- `*.pdf`
- `*.gz`
- `*.dmg`, `*.pkg`
- `Miniforge3-*.sh`
- `archive/performance_recovery_*/`

## Secret Scan

Проверены неигнорируемые файлы на очевидные ключи/токены. Найдены только шаблоны:

- `.env.example`
- `ops/polymeteo/systemd/*.env.example`

Реальные значения ключей не должны попадать в GitHub. Для сервера использовать отдельный `.env` только на VPS.

## Проверки

- Deploy-critical smoke tests для auto-bot/live-adapter слоя: проходят.
- Full `pytest` сейчас не зелёный: 1208 passed, 4 skipped, 26 failed.
- Оставшиеся падения не связаны с уборкой и выглядят как старые characterization/card expectations: устаревшие ожидания по карточкам, METAR parser fields, `polymeteo_unified` helper names и один threshold-policy case.
- Перед серверным deploy лучше либо починить эти 26 legacy-тестов, либо явно выделить отдельный deploy-smoke suite как обязательный gate.

## Перед пушем

1. Добавлять код и документацию выборочно.
2. Не делать слепой `git add -A` без проверки.
3. Проверить `git status --short --ignored`.
4. Прогнать тесты.
5. Сейчас Git видит много новых code/doc/test файлов Polymeteo 2.0. Их нужно коммитить отдельным deployment-branch, а не смешивать с runtime/data.
6. Создать приватный репозиторий.
