# ТЗ: Local Project Structure Closure Pack

## Роль

`Local Workspace Steward + Path Hygiene Engineer`

## Цель

Закрыть риск работы в неправильной папке и сделать один понятный локальный
источник правды для проекта.

## Scope

Canonical workspace:

`/Users/mac/iCloud Drive (архив)/Documents/Погода`

Legacy path:

`/Users/mac/Documents/Погода`

## Что сделать

1. Зафиксировать canonical Git workspace.
2. Проверить, является ли `/Users/mac/Documents/Погода` отдельной папкой или alias.
3. Если это отдельная папка, сохранить её как legacy-shadow, не удаляя содержимое.
4. Создать alias/symlink `/Users/mac/Documents/Погода` → canonical workspace.
5. Убрать hard-coded legacy path из рабочих Python-скриптов.
6. Добавить audit-команду, которая проверяет структуру после изменений.
7. Проверить, что Git clean, бот работает из canonical workspace, runtime files не пачкают Git.

## Guardrails

- Не удалять legacy-файлы.
- Не перезаписывать runtime truth/state из legacy shadow.
- Не менять thresholds, alerts, Telegram routing, settlement truth или auto-trading.
- Не смешивать generated runtime files с tracked source files.

## Acceptance Criteria

- `/Users/mac/Documents/Погода` ведёт в canonical workspace.
- Старый folder preserved as `Погода_legacy_shadow_<timestamp>`.
- Рабочие market scripts используют `project_paths.BASE_DIR`.
- Есть `docs/LOCAL_PROJECT_STRUCTURE.md`.
- Есть `scripts/local_project_structure_audit.py`.
- Audit report создан и показывает статус структуры.
- `py_compile` и targeted tests проходят.
