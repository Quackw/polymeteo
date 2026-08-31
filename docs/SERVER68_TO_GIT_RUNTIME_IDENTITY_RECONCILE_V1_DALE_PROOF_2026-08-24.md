# Server68 → Git Runtime Identity Reconcile v1 — Dale Proof

Дата: 24 августа 2026 года

## Простой итог

Закрыт последний persistence-хвост после большого Transition V2 checkpoint.
Расхождение `11` runtime-файлов оказалось не отставанием Server68, а обратным
дрейфом: активная серверная версия содержала более новые safety-ремонты, а Git
сохранял более старые варианты этих файлов.

Правильным ремонтом стало копирование exact активной Server68 identity обратно
в Git. Server68 не менялся и не перезапускался.

## Root cause

Серверные узкие ремонты прошлых этапов были установлены и отражены в обоих
runtime manifests, но соответствующие версии `11` файлов не были возвращены в
локальную ветку. Поэтому:

- Server68 и manifests совпадали;
- локальные файлы отличались;
- полный suite честно падал на runtime dependency closure;
- будущий deploy из Git мог снять серверные защиты.

## Восстановленные защиты

- `weather-reprice-strategy-lab-v1` и
  `weather-station-jump-transition-lifecycle-v1` сохраняют `--closeout-only`;
- старые лаборатории не получают право на новые экономические позиции;
- source-authority fail-closed причины и blocked admissions сохраняются;
- settlement refresh продолжает сопровождать старые reprice-позиции;
- WeatherBuck закрывает settlement cases и ограничивает terminal history;
- WU collector сохраняет bounded ceiling `12`, priority rotation, row
  quarantine и ожидание settlement authority;
- forward cohort сохраняет проверенный увеличенный timeout.

## Evidence

- Все `11` локальных файлов byte-for-byte совпадают со скачанными read-only
  копиями `/opt/weather-hunt/new-chat` Server68.
- Runtime manifests до ремонта уже содержали Server68 hashes; их не
  переписывали и не подгоняли.
- Профильный suite: `303 passed`.
- Полный suite: `6091 passed`, `29 skipped`, `180 subtests`, failures `0`.
- Отдельный regression обновлён под уже установленный bounded WU ceiling `12`;
  CLI всё равно не может поднять его выше code-level cap.

## Safety

- Server68 mutations: `0`;
- service restarts: `0`;
- trading mutations: `0`;
- formula, FULL/SIMPLIFIED, bucket, sizing, TP, owner, positions, cohort и PnL
  не менялись;
- live trading, orders, risk и Telegram не включались.

Новая activation boundary не требуется, потому что runtime остался тем же.
Это repository persistence boundary: Git теперь фиксирует уже активную и
ранее проверенную серверную identity.

## Backup / rollback

До замены локальных файлов создан snapshot:

`/private/tmp/polymeteo-local-runtime-drift-before-reconcile-20260824T0810Z.tar.gz`

sha256:
`030ea47d597297641200b38e0db03fbc800f06d362a359db0ae85a909008ecc5`.

Откат Git выполнять только новым revert commit. Возврат старых локальных
версий не рекомендуется: он снова создаст доказанный риск снятия server safety.

## Verdict

`PROVEN` — runtime identity closure восстановлен без server/trading mutations;
профильный и полный suites зелёные.
