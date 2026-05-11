# Polymeteo Deployment Workflow

Этот документ фиксирует простую и безопасную operational-модель для Polymeteo без тяжёлого CI/CD.

Цель:

- не путать локальные правки и код на сервере;
- не смешивать staging и production;
- выкатывать production осознанно;
- уметь быстро откатываться;
- минимизировать ручные правки прямо на боевом VPS.

## 1. Модель окружений

### Local

Для чего:

- разработка;
- agent-driven code changes;
- unit tests;
- calibration / post-analysis;
- runtime fixes;
- experimental branches.

Правила:

- можно делать любые безопасные изменения и эксперименты;
- можно запускать локальные скрипты анализа и backtest;
- нельзя считать локальный код автоматически production-ready;
- локальный `.env` не должен содержать production secrets.

### Staging

Для чего:

- предбоевой прогон;
- smoke checks;
- проверка restart / health / minute loop;
- проверка Telegram behavior на отдельном боте и отдельном чате.

Правила:

- отдельный кодовый checkout;
- отдельный `.env` или внешний env file;
- отдельный Telegram bot token / chat id;
- отдельные `runtime/`, `logs/`, `data/`;
- staging не должен писать в production runtime/state;
- staging не должен отправлять сообщения в боевой чат.

### Production

Для чего:

- live bot и live runtime.

Правила:

- только проверенные изменения;
- deploy — отдельное осознанное действие;
- ручные правки на сервере запрещены, кроме emergency hotfix;
- rollback должен занимать минуты, а не часы.

## 2. Рекомендуемая структура директорий

Из-за того, что Polymeteo хранит `data/`, `runtime/` и `logs/` относительно `BASE_DIR`, самый безопасный и дешёвый вариант — отдельный checkout на каждую среду.

### Рекомендованная схема

```text
/opt/polymeteo/
  prod/
    app/          # git checkout production
  staging/
    app/          # git checkout staging

/etc/polymeteo/
  prod.env
  staging.env
```

Что это даёт:

- у `prod` и `staging` автоматически раздельные `data/`, `runtime/`, `logs/`;
- не нужно переделывать `project_paths.py`;
- rollback и restart проще;
- меньше шанс случайно смешать runtime файлы между средами.

### Что хранить где

- код:
  - `/opt/polymeteo/prod/app`
  - `/opt/polymeteo/staging/app`
- env files:
  - `/etc/polymeteo/prod.env`
  - `/etc/polymeteo/staging.env`
- runtime/log/data:
  - внутри каждого checkout:
    - `runtime/`
    - `logs/`
    - `data/`

## 3. Service layout

### Рекомендованные unit names

- production:
  - `polymeteo-bot.service` — оставить как текущий live unit для backward compatibility
- staging:
  - `polymeteo-staging.service`

Если позже захочется симметрии, можно мигрировать на:

- `polymeteo-prod.service`
- `polymeteo-staging.service`

Но это не нужно делать до первого стабильного staging flow.

## 4. Branch model

Рекомендуемая простая схема:

- `main` = production-ready branch
- `staging` = pre-production integration branch
- `feature/...` или `codex/...` = локальная работа

### Правила

- staging деплоится только из `staging`
- prod деплоится только из `main`
- feature branches не деплоятся напрямую в prod
- merge в `main` делается только после staging smoke

### Hotfix

- обычный hotfix:
  - branch от `main`
  - тесты
  - при возможности короткий staging pass
  - merge в `main`
  - deploy в prod
- emergency hotfix прямо на проде допускается только при инциденте и с обязательной синхронизацией обратно в git

## 5. Deploy flow

### Local -> Staging

1. Сделать изменения локально в feature branch
2. Прогнать:
   - unit tests
   - relevant smoke tests
   - analysis/calibration scripts, если менялись аналитические части
   - `scripts/polymeteo_deploy_smoke.sh`
3. Merge/rebase в `staging`
4. На staging сервере:

```bash
cd /opt/polymeteo/staging/app
git fetch origin
git switch staging
git pull --ff-only origin staging
sudo systemctl restart polymeteo-staging.service
```

5. Проверить:
   - `systemctl status polymeteo-staging.service`
   - `journalctl -u polymeteo-staging.service -f`
   - `check_health.sh`
   - `scripts/polymeteo_minute_runtime_check.py`
   - `scripts/polymeteo_deploy_smoke.sh`
   - Telegram staging bot / staging chat

### Staging -> Production

1. Убедиться, что staging smoke прошёл
2. Merge `staging -> main`
3. Поставить release tag
   - пример: `prod-2026-04-19-01`
4. На production сервере:

```bash
cd /opt/polymeteo/prod/app
git fetch origin --tags
git switch main
git pull --ff-only origin main
sudo systemctl restart polymeteo-bot.service
```

5. Проверить:
   - `systemctl status polymeteo-bot.service`
   - `journalctl -u polymeteo-bot.service -f`
   - `check_health.sh`
   - `scripts/polymeteo_minute_runtime_check.py`
   - `scripts/polymeteo_deploy_smoke.sh`
   - live Telegram bot replies

## 6. Как фиксировать deployed version

Минимальный обязательный набор:

- production deploy всегда привязан к commit SHA
- перед продовым deploy ставится git tag
- в release notes фиксируется:
  - tag
  - commit SHA
  - кто деплоил
  - зачем деплой

Самый простой вариант:

```bash
git tag -a prod-2026-04-19-01 -m "Polymeteo production deploy"
git push origin prod-2026-04-19-01
```

Для проверки deployed version на сервере:

```bash
cd /opt/polymeteo/prod/app
git rev-parse HEAD
git describe --tags --always
```

## 7. Rollback plan

Rollback должен выполняться в production checkout, а не на локальной машине.

### Быстрый rollback

1. Найти last-known-good tag
2. На production сервере:

```bash
cd /opt/polymeteo/prod/app
git fetch origin --tags
git checkout <last-known-good-tag>
sudo systemctl restart polymeteo-bot.service
```

3. Проверить:
   - `systemctl status polymeteo-bot.service`
   - `journalctl -u polymeteo-bot.service -n 100`
   - `check_health.sh`
   - bot replies in live chat

### После rollback

- зафиксировать инцидент
- понять, какой commit сломал прод
- вернуть `main` в нормальное состояние отдельным фиксом

## 8. Emergency hotfix policy

### Базовое правило

Production server — не место для обычной разработки и экспериментов.

### Разрешено только при инциденте

- ручной hotfix прямо на VPS;
- restart/rollback руками;
- временное изменение systemd/env, если это нужно для восстановления сервиса.

### Обязательные действия после emergency hotfix

1. Зафиксировать, что именно было изменено
2. Снять diff:

```bash
git status
git diff
```

3. Сразу после стабилизации:
   - перенести hotfix в normal git branch локально
   - закоммитить
   - задокументировать
   - синхронизировать с `main`

Если hotfix остался только на VPS и не вернулся в git — это считается незавершённым инцидентом.

## 9. Secrets policy

- local не использует production secrets
- staging использует только staging secrets
- production использует только production secrets
- env files хранятся вне git, через:
  - `/etc/polymeteo/prod.env`
  - `/etc/polymeteo/staging.env`

Polymeteo теперь поддерживает внешний env file через переменную:

- `POLYMETEO_ENV_FILE`

Это позволяет не класть боевые секреты внутрь checkout.

## 10. Operational checklists

### Before staging deploy

- feature branch собран
- unit tests зелёные
- relevant smoke tests зелёные
- нет незакоммиченных локальных правок
- staging env не совпадает с prod env
- staging chat/token не совпадают с production

### Before prod deploy

- staging smoke прошёл
- known issues зафиксированы
- release tag подготовлен
- понятен rollback target
- нет ручных несинхронизированных правок на production сервере

### After prod deploy

- `systemctl status polymeteo-bot.service`
- `journalctl -u polymeteo-bot.service -n 100`
- `check_health.sh`
- `scripts/polymeteo_minute_runtime_check.py`
- проверить обычный city reply
- проверить detailed reply
- проверить callback/menu flow
- проверить, что minute loop жив и fresh data приходит после restart

### Rollback checklist

- определить last-known-good tag
- checkout tag на prod
- restart service
- проверить health
- проверить live bot reply
- зафиксировать rollback в release notes

### Emergency hotfix checklist

- подтвердить, что это именно incident, а не обычная задача
- сделать минимальный fix
- проверить сервис
- сохранить diff
- перенести fix обратно в git
- задокументировать, что было изменено

## 11. Постепенная migration plan

Чтобы не ломать текущий production path:

### Phase 1

- оставить текущий `polymeteo-bot.service` как production
- добавить `POLYMETEO_ENV_FILE`
- поднять отдельный staging checkout и `polymeteo-staging.service`

### Phase 2

- начать деплоить staging только из `staging` branch
- production только из `main`

### Phase 3

- ввести обязательные release tags
- запретить обычные ручные правки на VPS

Этого достаточно, чтобы убрать основную путаницу между local/staging/prod без большой перестройки проекта.
