# Polymeteo server layout, systemd, deploy, rollback

> Этот каталог содержит только старые примеры production/staging deployment.
> Единственный канонический источник Server68 paper/shadow units —
> `deploy/systemd`. Server68 units сюда не копируются.

Этот каталог нужен для реального VPS layout с отдельными `production` и `staging`.

Ниже зафиксирована конкретная схема без shared runtime/data/env между средами.

## 1. Целевая структура на сервере

### Code checkouts

```text
/opt/polymeteo/prod/app
/opt/polymeteo/staging/app
```

### Environment files

```text
/etc/polymeteo/common.env
/etc/polymeteo/prod.env
/etc/polymeteo/staging.env
```

### Persistent state

```text
/var/lib/polymeteo-prod/data
/var/lib/polymeteo-prod/runtime
/var/lib/polymeteo-staging/data
/var/lib/polymeteo-staging/runtime
```

### Logs

```text
/var/log/polymeteo-prod
/var/log/polymeteo-staging
```

Что это изолирует:

- `telegram_offset.txt`
- `.pid` / `.lock`
- healthcheck files
- minute snapshots / alerts
- generated local data/state
- runtime snapshots and watchdog output

## 2. Env files

Используй:

- [common.env.example](/Users/mac/Documents/Погода/ops/polymeteo/systemd/common.env.example)
- [prod.env.example](/Users/mac/Documents/Погода/ops/polymeteo/systemd/prod.env.example)
- [staging.env.example](/Users/mac/Documents/Погода/ops/polymeteo/systemd/staging.env.example)

### Обязательные различия между prod и staging

- `APP_ENV`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `TRADING_TELEGRAM_BOT_TOKEN`
- `TRADING_TELEGRAM_CHAT_ID`
- `POLYMETEO_DATA_DIR`
- `POLYMETEO_RUNTIME_DIR`
- `POLYMETEO_LOG_DIR`

Staging никогда не должен использовать production token/chat id.

## 3. systemd units

### Production

- [polymeteo-prod.service](/Users/mac/Documents/Погода/ops/polymeteo/systemd/polymeteo-prod.service)

### Staging

- [polymeteo-staging.service](/Users/mac/Documents/Погода/ops/polymeteo/systemd/polymeteo-staging.service)

Оба unit используют:

- отдельный `WorkingDirectory`
- `EnvironmentFile=`
- отдельные `/var/lib/...` и `/var/log/...`
- `Restart=always`
- journald output
- мягкие hardening options

## 4. Install / setup commands

### Подготовить пользователя и директории

```bash
sudo useradd --system --home /opt/polymeteo --shell /usr/sbin/nologin polymeteo || true

sudo mkdir -p /opt/polymeteo/prod /opt/polymeteo/staging
sudo mkdir -p /etc/polymeteo
sudo mkdir -p /var/lib/polymeteo-prod/data /var/lib/polymeteo-prod/runtime
sudo mkdir -p /var/lib/polymeteo-staging/data /var/lib/polymeteo-staging/runtime
sudo mkdir -p /var/log/polymeteo-prod /var/log/polymeteo-staging

sudo chown -R polymeteo:polymeteo /opt/polymeteo /var/lib/polymeteo-prod /var/lib/polymeteo-staging /var/log/polymeteo-prod /var/log/polymeteo-staging
sudo chmod 750 /etc/polymeteo
```

### Развернуть код

```bash
sudo -u polymeteo git clone <repo-url> /opt/polymeteo/prod/app
sudo -u polymeteo git clone <repo-url> /opt/polymeteo/staging/app
```

### Установить env files

```bash
sudo cp /opt/polymeteo/prod/app/ops/polymeteo/systemd/common.env.example /etc/polymeteo/common.env
sudo cp /opt/polymeteo/prod/app/ops/polymeteo/systemd/prod.env.example /etc/polymeteo/prod.env
sudo cp /opt/polymeteo/staging/app/ops/polymeteo/systemd/staging.env.example /etc/polymeteo/staging.env
sudo chmod 640 /etc/polymeteo/*.env
sudo chown root:polymeteo /etc/polymeteo/*.env
```

### Установить units

```bash
sudo cp /opt/polymeteo/prod/app/ops/polymeteo/systemd/polymeteo-prod.service /etc/systemd/system/
sudo cp /opt/polymeteo/staging/app/ops/polymeteo/systemd/polymeteo-staging.service /etc/systemd/system/
sudo systemctl daemon-reload
```

## 5. Migration plan from current single-prod service

Предположим, что live service сейчас называется `polymeteo.service`.

### Step 1. Backup current production state

```bash
sudo systemctl status polymeteo.service
sudo tar -czf /root/polymeteo-pre-migration-$(date +%F-%H%M%S).tar.gz /opt/polymeteo || true
```

Если текущий live checkout хранит state внутри repo, перенеси его в новые persistent paths:

```bash
sudo rsync -a /opt/polymeteo/data/ /var/lib/polymeteo-prod/data/
sudo rsync -a /opt/polymeteo/runtime/ /var/lib/polymeteo-prod/runtime/
sudo rsync -a /opt/polymeteo/logs/ /var/log/polymeteo-prod/
sudo chown -R polymeteo:polymeteo /var/lib/polymeteo-prod /var/log/polymeteo-prod
```

### Step 2. Поднять staging

```bash
sudo systemctl enable --now polymeteo-staging.service
sudo systemctl status polymeteo-staging.service
journalctl -u polymeteo-staging.service -f
```

Проверить staging:

```bash
sudo -u polymeteo /opt/polymeteo/staging/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/staging/app/scripts/polymeteo_minute_runtime_check.py
sudo -u polymeteo /opt/polymeteo/staging/app/scripts/polymeteo_deploy_smoke.sh
```

### Step 3. Подготовить production unit

Не останавливая текущий live service, установить новый prod unit:

```bash
sudo cp /opt/polymeteo/prod/app/ops/polymeteo/systemd/polymeteo-prod.service /etc/systemd/system/
sudo systemctl daemon-reload
```

### Step 4. Cutover production

Во время короткого окна:

```bash
sudo systemctl stop polymeteo.service
sudo systemctl enable --now polymeteo-prod.service
sudo systemctl status polymeteo-prod.service
```

### Step 5. Post-cutover verification

```bash
journalctl -u polymeteo-prod.service -n 100
sudo -u polymeteo /opt/polymeteo/prod/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/prod/app/scripts/polymeteo_minute_runtime_check.py
sudo -u polymeteo /opt/polymeteo/prod/app/scripts/polymeteo_deploy_smoke.sh
```

## 6. Staging deploy

```bash
cd /opt/polymeteo/staging/app
sudo -u polymeteo git fetch origin
sudo -u polymeteo git switch staging
sudo -u polymeteo git pull --ff-only origin staging
sudo systemctl restart polymeteo-staging.service
sudo systemctl status polymeteo-staging.service
journalctl -u polymeteo-staging.service -n 100
sudo -u polymeteo /opt/polymeteo/staging/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/staging/app/scripts/polymeteo_minute_runtime_check.py
sudo -u polymeteo /opt/polymeteo/staging/app/scripts/polymeteo_deploy_smoke.sh
```

## 7. Production deploy

```bash
cd /opt/polymeteo/prod/app
sudo -u polymeteo git fetch origin --tags
sudo -u polymeteo git switch main
sudo -u polymeteo git pull --ff-only origin main
sudo systemctl restart polymeteo-prod.service
sudo systemctl status polymeteo-prod.service
journalctl -u polymeteo-prod.service -n 100
sudo -u polymeteo /opt/polymeteo/prod/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/prod/app/scripts/polymeteo_minute_runtime_check.py
sudo -u polymeteo /opt/polymeteo/prod/app/scripts/polymeteo_deploy_smoke.sh
```

## 8. Rollback

```bash
cd /opt/polymeteo/prod/app
sudo -u polymeteo git fetch origin --tags
sudo -u polymeteo git checkout <last-known-good-tag>
sudo systemctl restart polymeteo-prod.service
sudo systemctl status polymeteo-prod.service
journalctl -u polymeteo-prod.service -n 100
sudo -u polymeteo /opt/polymeteo/prod/app/check_health.sh
```

Если rollback требует вернуть и env:

```bash
sudo cp /etc/polymeteo/prod.env.bak /etc/polymeteo/prod.env
sudo systemctl restart polymeteo-prod.service
```

## 9. Verify commands

### Staging

```bash
systemctl status polymeteo-staging.service
journalctl -u polymeteo-staging.service -f
sudo -u polymeteo /opt/polymeteo/staging/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/staging/app/scripts/polymeteo_minute_runtime_check.py
```

### Production

```bash
systemctl status polymeteo-prod.service
journalctl -u polymeteo-prod.service -f
sudo -u polymeteo /opt/polymeteo/prod/app/check_health.sh
sudo -u polymeteo python3 /opt/polymeteo/prod/app/scripts/polymeteo_minute_runtime_check.py
```

## 10. Important notes

- `production` и `staging` не делят ни env, ни chat ids, ни tokens, ни runtime/data/log paths
- обычные ручные правки на production VPS запрещены
- если был emergency hotfix, его нужно вернуть обратно в git
- deploy идёт только через git-controlled checkout + systemd restart
