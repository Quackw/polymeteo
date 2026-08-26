# Архитектура Polymeteo

## Поток данных

```text
weather providers / station observations / market books
                         |
                         v
              source and evidence adapters
                         |
                         v
              forecast + probability layers
                         |
                         v
              policy and safety gates
                         |
             +-----------+-----------+
             |                       |
             v                       v
      paper/shadow evidence     operator interfaces
                                  Telegram/reports
```

Live-capable execution существует за отдельной границей и не является
продолжением обычного developer/CI-потока.

## Слои

### Канонический код

- `core/` — общие модели, contracts и orchestration primitives;
- `forecast/` — погодные признаки и вероятностные расчёты;
- `evidence/` — source truth, settlement и quality evidence;
- `market/` — чтение рынков и quote semantics;
- `trading/` — paper/live execution surfaces;
- `gates/` — разрешения, блокировки и safety policy.

### Стабильные фасады

`polymeteo_unified.py`, `project_config.py` и `project_paths.py` остаются
root runtime-контрактами. Остальные разрешённые root Python-файлы в основном
сохраняют старые import/entrypoint-пути и направляют вызов в канонический пакет.
Их наличие — контролируемая совместимость, а не приглашение добавлять новый код
в корень.

### Исследования и эксплуатация

- `scripts/` — команды с владельцем и safety-классом в script catalog;
- `work/` — versioned builders/replayers без обещания стабильного API;
- `analysis/`, `experiments/`, `regional_model_lab/` — исследовательские слои;
- `deploy/`, `ops/` — шаблоны server runtime;
- `legacy/` — сохранённые совместимые реализации, не место для новых features.

### Данные и артефакты

Исходные данные, runtime-state, логи, кэши и массовые отчёты не являются
исходным кодом и игнорируются Git. В репозитории остаются только компактные
конфиги, схемы, curated control cases и retention manifests.

## Инварианты

1. Developer/CI запуск не торгует и не отправляет сообщения.
2. Старый import или operator path не исчезает без compatibility-перехода.
3. Решение не считается доказанным только по screenshot/late outcome.
4. Generated runtime state не становится source of truth в Git.
5. Изменение safety policy отделено от refactor/cleanup.
