# Weather architecture repair shadow v3 — 2026-08-13

## Зачем он нужен

Скриншоты Чикаго, Торонто, Хельсинки, Чэнду, Москвы, Уханя и Манилы повторили
четыре
разных пробела, которые нельзя исправлять одним ослаблением фильтров:

1. `CENTRAL_RECEIVER` — система должна отдельно видеть достигнутую или
   физически ближайшую корзину, а не позволять дешёвому дальнему хвосту
   выигрывать ранжирование только из-за payout.
2. `REACHED_BUCKET_RECEIVER` — settlement-authorized достигнутая корзина
   фиксируется отдельной строкой и никогда не заменяется `next-degree` из-за
   более высокой внутренней probability surface. Направление прогрева для этой
   paper/shadow-линии диагностическое; свежие timing и settlement receipts,
   стакан, minimum, комиссия и положительный after-cost edge остаются
   обязательными.
3. `CONDITIONAL_OVERSHOOT` — следующий градус рассматривается только после
   точного reached high и только при причинно подтверждённом продолжении
   прогрева. Рыночный скачок сам по себе погодным доказательством не является.
4. `ADAPTIVE_MINIMUM_RECEIVER` — если `$1` не проходит exchange minimum,
   отдельный observer считает ровно минимальное количество акций, полный VWAP,
   комиссию и after-cost edge при общем cash cap `$5`. Фиксированный `$1`
   контроль не переписывается.

## Граница второго цикла

`work/build_weather_architecture_repair_shadow_v1.py` не импортирует состояние
действующего 55-line reprice portfolio и ничего в нём не меняет. При
`--initialize` текущая atomic generation только становится baseline. Записи
начинаются с первой generation, captured строго после activation boundary.
Поэтому вчерашние скриншоты и уже известные исходы не могут стать входами
задним числом.

Новый output содержит observation receipts, а не сделки:

- exact station/date/generation;
- settlement-station binding и exact-generation source-authority receipt;
- settlement-authorized max как единственную величину для выбора корзины;
- operational/fast max только как индикатор с `decision_influence=false`;
- current/next native bucket interval;
- exact token/book hash, best bid/ask и order minimum;
- minimum-share VWAP, fee, total cash и expected official-hold PnL;
- полный список fail-closed причин.

## Fail-closed правила

Любой station substitution, stale/non-causal settlement receipt,
settlement/operational conflict,
missing timing, не causal heating, generation mismatch, неполный стакан,
cash выше `$5` или неположительный after-cost edge оставляет строку в
`NO_EVIDENCE`. Повтор того же family/station/date/token/generation/book hash не
создаёт вторую строку.

Fast-source clock/status сам по себе не выбирает корзину и не разрешает вход.
Он сохраняется только для объяснения движения. Свежесть и причинность решения
доказывает `weather_source_authority_audit_v1` той же atomic generation.

## Safety

Контур `paper_only + shadow_only`, `decision_influence=false`. У него нет сети,
Telegram, order API, live/risk permission или доступа к credentials. Файлы
systemd связывают цепочку двумя completion-сигналами:
`atomic_probability_passport -> source_authority_audit -> architecture_repair`.
Это запрещает source-authority стартовать до атомарной записи нового
atomic passport. Если за время CPU-bounded audit появился следующий atomic
latest, observer читает immutable archive ровно того generation, который
указан в authority receipt. Подмена на плавающий latest запрещена.
File-level path и timer обоих downstream-ступеней на
сервере отключаются как гоночные/дублирующие scheduler.
Контролируемая серверная активация требует freeze, резервной копии, identity
manifest и двух естественных Dale Proof runtime canary.

## Что это пока не доказывает

Ремонт доказывает, что четыре гипотезы будут наблюдаться честно и раздельно. Он не
доказывает их прибыльность. Для продвижения нужны независимые official closes,
after-cost HOLD/TP, результат без крупнейшего winner и минимум 20 station-days
на гипотезу.
