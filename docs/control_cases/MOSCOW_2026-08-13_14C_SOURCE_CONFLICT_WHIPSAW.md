# Москва / UUWW — 2026-08-13, исполнимые качели 14/15/16°C и конфликт источника

Paper/shadow forensic only. Этот разбор не разрешает live-торговлю и не
меняет production-формулу по одному удачному исходу.

## Проверяемое утверждение и вердикт

**Утверждение:** поздние переключения между 14°C, 15°C и 16°C были реальными
исполнимыми движениями, и Polymeteo успел причинно купить eventual displayed
winner 14°C до финального ухода рынка к 99%.

**Вердикт: PARTIAL.** Рыночная часть **PROVEN**: точные двухсторонние книги
несколько раз меняли лидера, а paper-линия `EARLY_RUN_MATCHED` купила YES14
ещё `2026-08-12 06:05:48 UTC` по average ask `10¢`. На следующий день она
закрыла TP25, TP50 и TP90 по реальным bid-ladders и оставила HOLD с
исполняемым mark `+8.60904 USD` на условный stake `$1`.

Погодная часть пока **CONTRADICTED / official pending**: в поздних книгах
операционный авиационный контур UUWW сохранял running max `15°C`, тогда как
рынок YES14 уже стоял `96.7/98.7¢`, а UI показывает 14°C около99%. Официальный
closeout NOAA WRH для UUWW ещё не был due/final. Поэтому нельзя утверждать,
что 14°C уже доказан как официальный winner или что ранний вход был следствием
правильного settlement-сигнала. Он был удачным ранним forecast/value входом.

## Источники и градация доказательств

| Источник | Что подтверждает | Grade |
|---|---|---|
| Screenshot SHA256 `fe6d63e3…` | 14°C около99%, поздние качели 14/15/16 | observed / high для UI |
| `temperature_ladder_books/books_2026-08-13.jsonl` | реальные bid/ask, repeated leader switches, same token | corroborated / high |
| `weather_reprice_strategy_lab_v1/latest.json` | entry10¢, TP receipts, HOLD mark, no real orders | corroborated / high |
| `weather_source_authority_audit_v1/latest.json` | поздний authorized max15, special aviation adapter, GREEN | corroborated / high |
| `official_weather_closeouts/latest.json` | official UUWW closeout не due/final | corroborated / high |
| Polymarket official resolution | ещё отсутствует | unknown |

## Причинная временная линия

Время UTC / Москва (`UTC+3`). Точный timezone шкалы графика и cursor-time
неизвестны, поэтому исполнимость привязана к серверным книгам.

| UTC / Москва | Известная погода | Исполнимый рынок | Действие |
|---|---|---|---|
| 12-Aug 06:05 / 09:05 | early run; P14=`11.7567%` | YES14 bid/ask `9/10¢` | `EARLY_RUN_MATCHED` paper-entry, 10 shares, total cost `$1.045` |
| 13-Aug 00:00 / 03:00 | running max12 | leader16: 14=`7/11¢`, 15=`28/30¢`, 16=`37/40¢` | рынок смотрит выше |
| 11:15 / 14:15 | operational max15 | 14=`9/14¢`, 15=`35/46¢`, 16=`33/41¢` | достигнут15, лидер15 |
| 11:32 / 14:32 | max15 | executable bid14 около15.642¢ | TP25 закрыт `+$0.45322` |
| 11:41 / 14:41 | max15 | executable bid14 `16.5¢` | TP50 закрыт `+$0.53611` |
| 12:06 / 15:06 | max15 | executable bid14 `49¢` | TP90 закрыт `+$3.73005` |
| 12:10 / 15:10 | max15 | 14=`64/70¢`, 15=`21/35¢`, 16=`3/8¢` | лидер неожиданно переходит к14 |
| 12:35 / 15:35 | max15 | 14=`24/64¢`, 15=`37/60¢` | лидер возвращается к15 |
| 13:05 / 16:05 | max15 | 14=`73/80¢`, 15=`20/23¢` | снова лидер14 |
| 13:50 / 16:50 | max15 | 14=`17/36¢`, 15=`59/73¢` | ещё один возврат к15 |
| 14:15 / 17:15 | max15 | 14=`80/83¢` | финальный устойчивый переход к14 начинается |
| 15:30 / 18:30 | max15 по aviation proxy | 14=`98/99.9¢` | UI почти определился; official ещё pending |
| 16:11 / 19:11 | official всё ещё pending | HOLD exit average bid `96.7¢` | mark `+$8.60904`, не realized settlement |

## Что здесь действительно поймано

Это одна physical paper-entry group, а не четыре независимые сделки:

- TP25: `+$0.45322` after costs;
- TP50: `+$0.53611` after costs;
- TP90: `+$3.73005` after costs;
- HOLD: свежий исполнимый mark `+$8.60904`, официальный settlement отсутствует;
- split 50/25/25: две частичные продажи и остаток дают mark `+$3.32867`.

Эти результаты сравнивают exit policies. Их нельзя складывать. Live-order не
отправлялся: `orders_sent=false`, `paper_only=true`, `decision_influence=false`.

## Почему возникли качели

Прямая причина действий участников рынка неизвестна. Данные подтверждают более
важный факт: рынок и наш operational source рассказывали разные истории.

1. Авиационный high-water UUWW достиг15°C и больше не мог уменьшиться.
2. Тем не менее рынок неоднократно переводил капитал из15 в14 и обратно, а
   затем почти полностью выбрал14.
3. Значит участники ориентировались на другой resolution/source interpretation,
   исправление/округление или обновление, которого наш aviation proxy не
   отражал. Это не объясняется одной ошибочной свечой: книги были повторными и
   двухсторонними.
4. Текущий source-authority audit назвал состояние `GREEN`, хотя официальный
   NOAA receipt ещё отсутствовал, а market/source divergence был огромным.
   Это архитектурный пробел контроля источника.

## Сравнение с прошлыми PSF-кейсами

- Moscow 11-Aug: достигнутая26°C была пропущена observer-ом. Текущий случай
  лучше: winner14 был куплен заранее и exit lifecycle сработал.
- Warsaw 12-Aug: fast-source и settlement-source расходились. Москва13 — тот
  же failure family, но конфликт ещё сильнее: immutable aviation max15 против
  рыночного14 около99%.
- Istanbul 13-Aug: reached27 и cooling согласовались с winner; это положительный
  source-coherent control. Москва не проходит такую проверку.
- Paris 13-Aug: рынок двигался раньше физического receipt. Москва показывает,
  что ранний forecast/value вход может принести TP даже при недоказанном
  settlement path, но не подтверждает универсальную стратегию.

## Decision audit

### Что сработало

- exact station/date/unit/token identity: UUWW / 13-Aug / Celsius14;
- ранний run-matched entry был до движения и по реальному ask10¢;
- книги и глубина позволили доказать все три paper-exit;
- TP90/HOLD сохранили существенно больше движения, чем TP25/TP50;
- никакого live/risk/Telegram trading action не было.

### Что требует ремонта

- `special_settlement_adapter_aviation` нельзя объявлять GREEN, когда
  authoritative NOAA receipt отсутствует и рынок на десятки пунктов противоречит
  immutable high-water;
- official pending нельзя подписывать как доказанный weather edge;
- графические переключения нельзя автоматически покупать: нужен exact book,
  источник и независимый forward cohort;
- слабые поздние experimental линии YES17 и YES13 не должны смешиваться с
  удачным entry14 и создавать ложную картину портфеля.

## Следующий честный paper-тест

Добавить fail-closed проверку в shadow/source-authority контур, не в live:

1. Если settlement receipt отсутствует, special aviation adapter остаётся
   `NO_EVIDENCE`, а не `GREEN`, для новых positive-entry permissions.
2. Сохранять отдельный `MARKET_SOURCE_DIVERGENCE` event, если favorite bucket
   лежит ниже immutable operational max и имеет executable probability >80%.
3. Три mirror-линии без влияния на решение: `no-trade`, early forecast/value
   entry, source-coherent receiver. Сравнивать по official closeout и after-cost
   bids.
4. Promotion только после минимум20 независимых station-day, положительного
   результата без крупнейшего winner и нулевых station/source substitutions.
5. Stop/rollback: divergence rule начинает разрешать входы без authoritative
   receipt либо ухудшает source-coherent control cohort.

## Learning fingerprint

- `case_id`: `moscow-2026-08-13-14c-source-conflict-whipsaw`
- `weather_regime`: operational max15, market eventually favors14
- `information_trigger`: repeated executable leader switches 16→15→14→15→14
- `market_behavior`: multi-hour whipsaw followed by vertical14→99%
- `failure_layer`: settlement-source authority / proxy disagreement
- `opportunity_status`: early YES14 paper opportunity captured
- `weather_edge`: unproven pending official resolution
- `timing_edge`: proven early forecast/value capture
- `execution_edge`: proven for $1 paper entry and TP exits
- `evidence_grade`: market/execution proven; official weather result pending
- `repair_hypothesis`: fail-closed special-source authority plus divergence cohort
