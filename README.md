# Polymeteo

Рабочий набор скриптов для мониторинга погодных рынков, анализа METAR/TAF и уведомлений в Telegram.

## Что уже улучшено

- секреты вынесены в `.env`
- добавлены общие проектные пути и runtime-инфраструктура
- вынесен общий HTTP/Telegram слой
- добавлен аудит в `docs/AUDIT_2026-04-09.md`
- добавлены базовые smoke-тесты

## Быстрый запуск

1. Создать и заполнить `.env` по примеру `.env.example`
2. Установить зависимости:

```bash
python3 -m pip install -r requirements.txt
```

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

## Проверки

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```
