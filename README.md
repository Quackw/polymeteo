# Polymeteo

[![Developer quality](https://github.com/Quackw/polymeteo/actions/workflows/developer-quality.yml/badge.svg)](https://github.com/Quackw/polymeteo/actions/workflows/developer-quality.yml)

Polymeteo — система наблюдения и исследования погодных рынков. Она объединяет
метеорологические источники, вероятностные модели, снимки рынка, paper/shadow
контуры и Telegram-интерфейс.

По умолчанию проект работает без реальных сделок. Live-capable компоненты
изолированы политиками и требуют отдельной операторской конфигурации; обычный
запуск и CI их не активируют.

## Быстрый старт для разработчика

Требования: Python 3.13 и Git.

```bash
git clone https://github.com/Quackw/polymeteo.git
cd polymeteo
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements/dev.txt
cp .env.example .env
bash scripts/developer_quality_gate.sh
```

Для запуска основного приложения:

```bash
python polymeteo_unified.py
```

Не включайте live-флаги и не добавляйте реальные ключи при знакомстве с
проектом. Значения в `.env.example` являются только шаблоном.

Для production/runtime-окружения без тестовых инструментов используйте
`requirements.txt`.

## Карта проекта

| Путь | Назначение |
| --- | --- |
| `polymeteo_unified.py` | Стабильная точка входа Telegram/weather runtime. |
| `core/` | Общие доменные модели и runtime-логика. |
| `forecast/`, `evidence/` | Прогнозирование, источники истины и quality checks. |
| `market/`, `trading/`, `gates/` | Рыночные адаптеры, paper/live boundaries и политики безопасности. |
| `scripts/` | Каталогизированные operator, audit и research-команды. |
| `work/` | Активные builders/replayers; не является публичным API. |
| `config/` | Версионированные политики и схемы без секретов. |
| `requirements/` | Специализированные наборы зависимостей для разработки и отдельных runtime-профилей. |
| `deploy/`, `ops/` | Серверные unit-файлы и эксплуатационные шаблоны. |
| `tests/` | Регрессионные, контрактные и safety-тесты. |
| `docs/` | Архитектура, решения, evidence и исторические разборы. |

Подробные границы описаны в [архитектуре](docs/ARCHITECTURE.md). Внутренний код
импортируется напрямую из доменных пакетов; новые Python-модули в корне не
добавляются.

## Проверки

Переносимая проверка для локальной разработки и pull request:

```bash
bash scripts/developer_quality_gate.sh
```

Полный pytest:

```bash
bash scripts/developer_quality_gate.sh full
```

Серверная/operator-проверка содержит дополнительные локальные контракты и
запускается только в каноническом runtime workspace:

```bash
bash scripts/project_quality_gate.sh
```

## Правила работы

- Изменения идут через небольшие тематические ветки и pull request.
- Runtime, research и generated artifacts не смешиваются в одном коммите.
- `data/`, `logs/`, `runtime/`, локальные отчёты, кэши и секреты не коммитятся.
- Внутренние импорты используют канонический доменный пакет, например
  `from trading.project_trading import ...`.
- Реальная торговля не включается из тестов, CI или cleanup-задач.

Перед первым изменением прочитайте [CONTRIBUTING.md](CONTRIBUTING.md) и
[SECURITY.md](SECURITY.md).

## Текущие ограничения

- `polymeteo_unified.py` остаётся крупным совместимым фасадом и делится только
  маленькими проверяемыми партиями.
- Research-история объёмна, но отделена от канонических runtime-путей.
- Некоторые проверки в `project_quality_gate.sh` привязаны к серверному
  workspace; для обычного клона используйте developer gate.
