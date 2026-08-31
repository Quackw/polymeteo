# Paper Entry Normalization v1 — Dale Proof (2026-08-21)

claim: маленькая новая paper-позиция больше не исчезает только из-за исходного
размера; она минимально увеличивается до честно исполнимого размера, после чего
повторно проходит depth/cost/cash gates. Bucket, weather model, owner, TP,
действующая cohort и Transition shadow models не меняются.

verified scope: локальный dirty worktree
`codex/missed-ledger-projection-v1@a4c7ee689f0e3dc9c670b23a6ad0e0382d6aa75d`
и узкая установка двух файлов на Server68 без ручного запуска/restart unit.

verdict: **PROVEN** для локальной реализации, server code identity, двух
изолированных canary и первого естественного runtime-цикла. Наличие будущего
реального кандидата, которому потребуется normalization, остаётся **UNPROVEN**.

## External contract

- Polymarket CLOB отдаёт `min_order_size` как per-market размер в shares.
- Правило `$1 notional OR venue minimum shares` официальными материалами не
  подтверждено. Поэтому `$1` не обходит внешний минимум.
- Внутренний safety contract отделён от внешнего:

```text
final_shares >= venue_min_order_size
AND
(final_notional >= $1 OR final_shares >= 6)
```

`venue_min_order_size` берётся из causal quote; fallback `5` сохраняет
явную provenance существующего exchange contract. `6` — только внутренний
buffer.

## Implementation

- Новый чистый нормализатор:
  `core/paper_entry_normalization_v1.py`.
- Константы: `MIN_NOTIONAL_USD=1.0`, `SAFE_MIN_SHARES=6`,
  `DEFAULT_VENUE_MIN_SHARES=5.0`, adaptive total-cost cap `$5`.
- Уже допустимая заявка остаётся точно неизменной, включая fractional shares.
- Недопустимая заявка увеличивается до минимального целого размера, который
  одновременно проходит внешний minimum и внутренний `$1 OR 6` contract.
- После увеличения повторно проверяются ask depth, total-cost cap, available
  paper cash и существующие execution economics.
- Cap failure имеет явный reason
  `entry_normalization_hard_total_cost_cap_exceeded`; старый самостоятельный
  `entry_minimum_shares_not_met` больше не блокирует нормализуемую заявку.
- Receipt сохраняет original/final shares, notional, fee, cap, venue minimum и
  safety flags.

## Control examples

- `2 × $0.60` и `4 × $0.30` становятся `5 shares`, поскольку `$1` не отменяет
  внешний venue minimum.
- `5 × $0.15` становится `6 shares`.
- `3 × $0.20` становится `5 shares = $1`.
- `1 × $0.70` становится `5 shares`; при cap `$3` отклоняется именно по cap.
- Нормальная `5.25 × $0.20` остаётся без изменения.

## Safety proof

- Normalizer имеет `decision_influence=false`,
  `bucket_selection_changed=false`, `shadow_model_influence=false`.
- `FULL_CONTROL` и `SIMPLIFIED_SHADOW` targeted tests прошли; их registry,
  features, calibration и activation boundary не менялись.
- Existing `operator_experimental_paper_contract_v3` сохранён, поэтому текущая
  cohort не мигрируется и не помещается в legacy quarantine.
- Runtime manifests фиксируют новый transitive execution dependency; Server68
  не синхронизировался.
- Live, orders, risk и Telegram не включались.

## Tests

Targeted:

```text
88 passed
```

Full repository:

```text
5887 passed, 29 skipped, 180 subtests passed
```

Ten warnings are existing `datetime.utcnow()` deprecations.

## Server68 deployment boundary

- Backup:
  `/opt/weather-hunt/backups/paper-entry-normalization-v1-20260821T111531Z`.
- Boundary: `server68-paper-entry-normalization-v1-20260821T111858Z`.
- Installed hashes: operator `2f08797c...359c`, normalizer
  `fd677b33...0c70`; server-native manifests were edited narrowly rather than
  replaced by local manifests.
- Runtime identity audit: `397/397 PROVEN`, reason
  `all_runtime_hashes_match_frozen_manifest`.
- Isolated canary 1 retained `5.25 × $0.20` unchanged. Canary 2 minimally
  normalized a sub-venue request to `5 × $0.26 = $1.30`.
- A natural upstream-triggered run occurred at `11:17:15Z—11:17:42Z` after
  code installation. It completed successfully with `new_actions=0`:
  active positions `108→108`, closed `463→463`, cash unchanged at
  `$29.45596478`, realized paper PnL unchanged at `-$2.60676522`, and no
  position IDs added or removed. Only capture generation/timestamp changed.
- Safety remained `paper_only=true`, `shadow_only=true`,
  `decision_influence=false`, `orders_sent=false`, `live_changed=false`,
  `risk_changed=false`, `telegram_sent=false`.
- Resources after activation: 3021 MB available RAM, 57 MB swap used, disk
  84% used / 13 GB free. Existing failed health units are outside this repair.

## Coverage boundary

Proof does not claim real-order acceptance, profitability or forward economic
improvement. The decisive remaining evidence is the first future candidate
that actually requires normalization and then continues through the ordinary
paper lifecycle.
