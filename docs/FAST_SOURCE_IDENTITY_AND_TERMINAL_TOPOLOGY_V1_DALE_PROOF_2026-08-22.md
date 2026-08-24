# Fast Source Identity + Terminal Market Topology v1 — Dale Proof

## Простой итог

Два узких технических дефекта исправлены и установлены на Server68 отдельными
границами. Оперативное погодное наблюдение больше не может породить причинный
`reached`, если удостоверение settlement-источника конфликтует или не доказано.
Отсутствующая более горячая корзина теперь принимается только как явно
доказанная граница рынка, а не как молчаливо потерянный стакан.

Формула прогрева, remaining heat, FULL/SIMPLIFIED, выбор корзины, sizing,
owner, replacement, TP, позиции и PnL не менялись. Live, orders, risk и
Telegram выключены.

## Claim

После двух технических границ Server68 должен fail-closed отделять сырой
оперативный источник от причинного reached при конфликте settlement identity и
должен различать настоящую terminal market topology от скрыто отсутствующего
стакана, не добавляя торговых фильтров и не меняя экономический lifecycle.

## Verified scope

- target: Server68, `/opt/weather-hunt/new-chat`;
- source identity boundary:
  `server68-fast-source-identity-fail-closed-v1-20260822T192504Z`;
- terminal topology boundary:
  `server68-terminal-market-topology-v1-20260822T192754Z`;
- installed hashes:
  - `work/capture_wu_fast_current.py` —
    `84f1601447b105cf0b812a412fafe1dd46971e16a1c908733013546f61b695dc`;
  - `work/capture_station_max_jump_atomic_v1.py` —
    `4398a315420c1e2544dd1f23f2b0970c3e49f385491495ad1db4e4b3fee8b0c4`;
  - `work/wu_registry.py` —
    `a8d318988fb684e021bf25cb6b5265c0fe56af811a651b2bd9a31af94b710f64`.

## Verdict

`PARTIAL`

Технический контракт, установка, отрицательные случаи и совместимость со
штатным runtime доказаны. Естественное новое ZGSZ/OPKC identity-событие и
естественный terminal-событие после соответствующих границ ещё не наблюдались;
синтетические canary не подменяют это forward-доказательство.

## Atomic claims

- ZGSZ без exact settlement observation id `45035` не создаёт причинный jump —
  `PROVEN`: server canary дал `SOURCE_IDENTITY_MISSING`; другой id дал
  `SOURCE_IDENTITY_CONFLICT`; exact `45035` дал `PROVEN`.
- OPKC при доказанном конфликте `OPMR / Masroor` против `OPKC / Jinnah`
  остаётся доступным как raw observation, но причинный jump подавляется —
  `PROVEN`: server canary сохранил raw `31.0°C`, status
  `SOURCE_IDENTITY_CONFLICT`, request отсутствует.
- downstream atomic не доверяет одному upstream-флагу — `PROVEN`: registry
  повторно проверяется, OPKC отклоняется с `source_identity_conflict`, ZGSZ без
  exact identity — с `source_identity_not_proven`.
- явно несуществующая hotter market role допустима только при одновременных
  `market_unavailable_roles` и `market_bucket_not_listed` — `PROVEN`: server
  canary дал `PROVEN` для явной terminal topology.
- скрыто отсутствующая или соседняя роль не получает fallback — `PROVEN`:
  отрицательный server canary дал `NO_EVIDENCE` и
  `required_role_missing:higher_step_2_yes`.
- штатный runtime принимает установленный код — `PROVEN`: после границ
  `weather-wu-fast-current.service` и
  `weather-station-max-jump-atomic-v1.service` завершились с
  `Result=success`, `ExecMainStatus=0`; timer/path active+enabled.
- runtime identity — `PROVEN`: свежий Server68 audit `214/214 PROVEN`, topology
  `119/119` hash-matched.
- отсутствие влияния на все будущие естественные события — `UNPROVEN`: после
  границ ещё нет естественного события именно нужных identity/terminal классов.

## Tests

- feature/runtime targeted: `43 passed`;
- отдельные завершённые срезы во время ремонта: `57 passed`, затем
  `154 passed`, terminal slice `48 passed`;
- полный suite до финального локального manifest follow-up:
  `6056 passed, 29 skipped, 180 subtests` и один manifest-closure failure;
- повторный closure-slice: `43 passed`, `1 failed`.

Последний failure не относится к трём изменённым runtime-файлам: локальный
большой dirty package содержит другие уже изменённые source-файлы, чьи старые
хеши всё ещё заморожены в локальном canonical manifest. Они не были
перерегистрированы вслепую и не были очищены или сброшены.

## Runtime and health

- оба изменённых наблюдателя после границ завершились успешно;
- RAM available около `3.1 GiB`, swap used около `67 MiB`;
- disk `84%`, около `13 GiB` свободно;
- pre-existing WeatherBuck timeout не воспроизвёлся: следующий штатный
  `--closeout-only` цикл at `19:42:09Z` завершился `Result=success` примерно в
  `19:43:37Z`. Timeout/config/code не менялись;
- итоговый topology `PROVEN`: `119/119` matched, failed units `0`; paper
  evidence health и freshness health завершились `Result=success`.

## Backups and rollback

- source identity backup:
  `/opt/weather-hunt/backups/fast-source-identity-fail-closed-v1-20260822T192504Z`;
- terminal topology backup:
  `/opt/weather-hunt/backups/terminal-market-topology-v1-20260822T192754Z`.

Rollback выполняется раздельно: восстановить только файлы соответствующей
границы и её runtime manifests. Торговые службы для rollback не нужны.

## Next decisive check

Дождаться первого естественного нового события каждого класса после его
границы и доказать в сохранённом пакете exact station/date/generation/token:

1. identity conflict/missing не создаёт causal reached;
2. terminal role принимается только с явным `market_bucket_not_listed`.
