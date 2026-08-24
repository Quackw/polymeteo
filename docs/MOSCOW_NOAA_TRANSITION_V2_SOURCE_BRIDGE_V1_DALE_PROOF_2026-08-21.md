# Moscow NOAA → Transition V2 source bridge v1 — Dale Proof (2026-08-21)

## Простой итог

Технический разрыв закрыт: доказанный новый максимум NOAA settlement-станции
теперь может создать существующий atomic request, сохранить причинную
последовательность температуры и передать один неизменяемый снимок обеим
теневым оценкам Transition V2.

Это не создаёт paper-сделку и не меняет корзину, прогноз, sizing, owner, TP,
cohort или PnL. Естественного нового reached-события UUWW после границы пока
не было, поэтому runtime-вердикт всей московской цепочки остаётся `PARTIAL`.

## Claim

`NOAA/UUWW observation → proven station-day high-water jump → atomic request →
exact-next atomic evidence bundle → FULL_CONTROL + SIMPLIFIED_SHADOW`, без
экономического влияния и без исторического backfill.

## Target

- локальная ветка: `codex/missed-ledger-projection-v1`;
- локальный HEAD до незакоммиченного ремонта: `a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`;
- runtime: Server68 `68.183.9.4:/opt/weather-hunt/new-chat`;
- boundary:
  `server68-moscow-noaa-transition-v2-source-bridge-v1-20260821T135541Z`;
- backup:
  `/opt/weather-hunt/backups/moscow-noaa-transition-v2-source-bridge-v1-20260821T135347Z`.

## Atomic claims

### PROVEN — причина разрыва

Существующий request producer и atomic validator принимали только станции из
`WU_META`. `UUWW` обслуживается каноническим NOAA WRH source passport и потому
никогда не мог пройти этот контракт.

### PROVEN — producer/consumer identity

- новый bridge принимает только `NOAA_WRH_SETTLEMENT_STATIONS`;
- требует полное равенство market/settlement/live/aviation station;
- требует `date_aligned=true`, `status=PROVEN`, предыдущий и новый high-water,
  причинные clocks и station-local date;
- atomic worker теперь принимает только канонические WU или NOAA settlement
  routes и повторно проверяет C/F, timezone, date и request hash;
- HKO и неоднозначные identity остаются запрещены.

### PROVEN — обе модели получают один снимок

Короткая same-station последовательность температур сохраняется в causal
high-water evidence и копируется в immutable request. Transition adapter
использует её только когда WU sequence отсутствует и provenance имеет статус
`PROVEN`. Тест создаёт ровно две роли: `FULL_CONTROL` и
`SIMPLIFIED_SHADOW`, `same_immutable_snapshot=true`.

### PROVEN — fail closed / no economic influence

Недоказанный jump на Server68 canary дал `emitted=0`, reason
`high_water_evidence_not_proven`. Bridge safety:
`paper_only=true`, `shadow_only=true`, `decision_influence=false`,
`orders_sent=false`, `risk_changed=false`, `telegram_sent=false`.

### PARTIAL — естественный UUWW post-boundary путь

Первый реальный цикл после boundary завершился успешно, но для UUWW вернул
`station_max_did_not_advance`. Это правильный нулевой результат, но он не
доказывает фактическое прохождение нового московского reached-события через
atomic bundle и обе вероятности.

## Primary signals

- targeted scope: `115 passed`;
- full suite: `5913 passed, 29 skipped, 180 subtests`; три старых
  `station_card_consistency` теста падают только в полном порядке из-за общего
  mutable state и отдельно проходят `11/11`;
- Server68 positive canary: proven synthetic UUWW `20→21`, `emitted=1`;
- Server68 negative canary: same unproven jump, `emitted=0`;
- real ladder cycle: `Result=success`, bridge `Result=success`, UUWW
  `OBSERVATION_ONLY / station_max_did_not_advance`;
- atomic worker после сохранения нового City Passport contract:
  `Result=success`, `ExecMainStatus=0`, `2 PROVEN / 2 NO_EVIDENCE`;
- installed hashes нового bridge/adapter/worker совпали с manifest entries.

## Incident caught during canary

Первая узкая установка обнаружила runtime drift: Server68 worker уже имел
`--city-passport` и шестичасовой pending retry, которых не было в локальной
копии. Backup позволил восстановить контракт; итоговый worker объединяет
City Passport, 6-hour retry и NOAA support. Финальный service result — success.

## Runtime health

- RAM available около `2959 MB`;
- swap `68/2047 MB`;
- disk `63/77 GB`, `82%`;
- bridge и ladder: success, `NRestarts=0`;
- общий runtime identity остаётся `BROKEN 164/186` из-за 22 ранее известных
  drift paths; все четыре новые entry напрямую имеют статус `PROVEN`.

## Rollback

1. Удалить только новый OnSuccess drop-in и service.
2. Восстановить три изменённых source-файла и два manifests из backup.
3. Выполнить `systemctl daemon-reload`.
4. Не восстанавливать runtime journals/state поверх более новых естественных
   данных.

## Verdict

`PARTIAL`

Реализация, safety и обе модели доказаны локально и isolated на Server68.
Следующий решающий сигнал — первый естественный post-boundary UUWW max advance,
который должен дать atomic bundle и одну пару FULL/SIMPLIFIED либо явную
причину отказа.
