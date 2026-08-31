# Вклад в Polymeteo

## Рабочий процесс

1. Создайте ветку от актуального `main`.
2. Ограничьте изменение одной темой: runtime, research, documentation или
   generated-artifact governance.
3. Запустите `bash scripts/developer_quality_gate.sh`.
4. Откройте pull request и заполните safety-раздел шаблона.
5. Не объединяйте PR при красном CI или неясном влиянии на live/runtime.

Рекомендуемые имена веток: `feature/<name>`, `fix/<name>`,
`research/<name>` или `codex/<name>`.

## Границы слоёв

- `core/`, `forecast/`, `evidence/`, `market/`, `trading/`, `gates/` —
  канонический код.
- В корне разрешены только три runtime-контракта из
  `config/root_python_runtime_contracts.txt`. Внутренний код импортируется
  напрямую из доменных пакетов.
- `scripts/` содержит только каталогизированные команды. Новый исполняемый
  скрипт должен получить строку в `docs/script-catalog.md`.
- `work/` — внутренние builders и replayers. На его модули нельзя создавать
  новый публичный runtime-контракт без архитектурного решения.
- Generated evidence хранится локально в игнорируемых каталогах; в Git остаются
  только явно курируемые документы и манифесты.

## Что нельзя коммитить

- `.env`, API keys, private keys, токены и реальные credentials;
- содержимое `data/`, `logs/`, `runtime/`, `backups/` и локальных venv;
- `__pycache__`, `.pytest_cache`, бинарные модели и случайные выгрузки;
- массово сгенерированные отчёты без записи в retention manifest;
- изменения live-флагов, лимитов или order-path вместе с cleanup/refactor.

## Совместимость

Перед перемещением или удалением Python-файла:

1. Проверьте импорты и текстовые ссылки через `rg`.
2. Обновите все внутренние импорты на канонический пакет; новый root-фасад
   требует отдельного архитектурного решения.
3. Добавьте focused regression test.
4. Запустите developer gate и релевантный domain smoke.
5. Для server/runtime-пути отдельно выполните operator quality gate.

## Коммиты и PR

Коммит должен объяснять результат, например `Split forecast calibration
helpers`, а не процесс вроде `cleanup stuff`. Не добавляйте в один коммит
чужие или параллельные изменения из dirty worktree.
