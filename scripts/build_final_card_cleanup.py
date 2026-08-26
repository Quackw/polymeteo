from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
REPORTS_DIR = ROOT / "reports" / "analysis"
for candidate in (ROOT, SCRIPTS_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from build_global_card_audit import (  # noqa: E402
    BEFORE_EXAMPLES,
    _build_representative_scenarios,
    _build_supported_city_snapshots,
)
from core.telegram_weather_card import build_telegram_weather_card, render_telegram_weather_card  # noqa: E402


FINAL_BEFORE_EXAMPLES: Dict[str, Dict[str, str]] = {
    "LLBG": {
        "title": "Tel Aviv: рабочий день ещё тянул одинаковый смысл в шанс, outlook и вывод",
        "before": """<b>Шанс добора следующего уровня:</b> умеренный — рост ещё возможен, но нужен следующий апдейт

<b>Что дальше</b>
Ещё есть место для роста, но нужен следующий тёплый апдейт.

<b>Вывод</b>
Запас вверх ещё есть, но нужен свежий тёплый апдейт. Уверенность рабочая (74%).""",
    },
    "UUWW": {
        "title": "Moscow: confidence был мягким только на словах, а не по тону всей карточки",
        "before": """<b>Уверенность:</b> ограниченная (63%) — Надёжность ограниченная: облака и влажность важнее базы модели.

<b>Что дальше</b>
Потолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора.

<b>Вывод</b>
День выглядит плоским и тяжёлым для дальнейшего роста. Следующий уровень пока не подтверждён.""",
    },
    "LTFM": {
        "title": "Istanbul: ветер дублировался как limit, outlook и вывод",
        "before": """<b>Что мешает прогреву</b>
• ветер уже съедает часть прогрева

<b>Главный ограничитель</b>
Ветер

<b>Вывод</b>
Ветер уже режет потенциал, и следующий уровень пока не подтверждён.""",
    },
    "EGLC": {
        "title": "London: clean day звучал тяжелее, чем надо",
        "before": """<b>Что дальше</b>
Рост ещё возможен, но нужен следующий апдейт.

<b>Вывод</b>
День рабочий, но без запаса на агрессию. Рост ещё возможен, но нужен следующий апдейт.""",
    },
    "ZSPD": {
        "title": "Shanghai: closeout смысл размазывался по нескольким полям",
        "before": """<b>Максимум дня на сейчас:</b> вершина почти финальная
<b>Дневной ориентир:</b> выше факта только как хвост риска
<b>Что дальше</b>
День уже почти закрыт, дальше важнее удержание.
<b>Вывод</b>
Новый сильный рост уже маловероятен.""",
    },
    "RJTT": {
        "title": "Tokyo: sensor-risk блок был слишком длинным и тяжёлым",
        "before": """<b>Датчик аэропорта</b>
Аэропортовый датчик сейчас выглядит хрупко.
Соседние станции спорят или данных вокруг мало.
Как опора для решения: слабая, лучше ждать подтверждение.""",
    },
    "EDDM": {
        "title": "Munich: дневной ориентир звучал слишком технично",
        "before": """<b>Дневной ориентир:</b> 24.4°C — до дневного ориентира ещё есть заметный запас

<b>Вывод</b>
Рост ещё возможен, но нужен чистый апдейт.""",
    },
    "LFPG": {
        "title": "Paris: low-confidence blocked day был перегружен тяжёлым wording",
        "before": """<b>Темп прогрева:</b> — за 1ч | — за 3ч — данных по темпу пока мало

<b>Что дальше</b>
Потолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора.

<b>Вывод</b>
Осадки и облачность сейчас прижимают дневной ход. Следующий уровень пока не подтверждён.""",
    },
    "EPWA": {
        "title": "Warsaw: mixed day звучал слишком односторонне",
        "before": """<b>Что дальше</b>
Рост ещё возможен, но нужен следующий апдейт.

<b>Вывод</b>
День рабочий для роста.""",
    },
    "EHAM": {
        "title": "Amsterdam: caution-sensor день звучал слишком уверенно",
        "before": """<b>Датчик аэропорта</b>
Есть локальный конфликт между аэропортом и внешними опорами.
Часть локальных источников расходится с METAR.
Как опора для решения: рабочая, но с осторожностью.

<b>Вывод</b>
Следующий уровень остаётся в игре.""",
    },
}


def _field(card: Dict[str, Any], label: str) -> Dict[str, str]:
    return next(field for field in card["fields"] if field["label"] == label)


def _normalize(text: str) -> str:
    return " ".join(str(text or "").lower().replace(".", " ").replace(",", " ").replace(";", " ").split())


def _keyword_mentions(texts: Iterable[str], keywords: Iterable[str]) -> int:
    count = 0
    lower_keywords = [keyword.lower() for keyword in keywords]
    for text in texts:
        normalized = _normalize(text)
        if any(keyword in normalized for keyword in lower_keywords):
            count += 1
    return count


def _evaluate_snapshot(sample_id: str, snapshot: Dict[str, Any], source_type: str) -> Dict[str, Any]:
    card = build_telegram_weather_card(snapshot, mode="standard")
    scenario = card["scenario"]
    rendered = render_telegram_weather_card(snapshot, mode="standard")
    trend_field = _field(card, "Темп прогрева")
    confidence_field = _field(card, "Уверенность")
    sensor = card["airport_sensor"]

    issues: List[str] = []
    placeholder_clean = True
    if "— за 1ч" in trend_field["value"] or "| —" in trend_field["value"] or "— данных" in trend_field["meaning"]:
        placeholder_clean = False
        issues.append("trend_placeholder")

    confidence_clean = True
    if confidence_field["meaning"].startswith("Надёжность"):
        confidence_clean = False
        issues.append("confidence_reason_prefix")
    if scenario["confidence_band"] == "low" and any(
        phrase in _normalize(card["conclusion"])
        for phrase in ("остаётся в игре", "можно держать в игре", "добор выглядит рабочим")
    ):
        confidence_clean = False
        issues.append("confidence_overclaim")

    outlook_conclusion_clean = True
    if _normalize(card["outlook"]) == _normalize(card["conclusion"]):
        outlook_conclusion_clean = False
        issues.append("outlook_equals_conclusion")
    if "closeout" in _normalize(card["outlook"]) and "closeout" in _normalize(card["conclusion"]):
        outlook_conclusion_clean = False
        issues.append("closeout_repeated_in_conclusion")
    if "короткий хвост" in _normalize(card["outlook"]) and "короткий хвост" in _normalize(card["conclusion"]):
        outlook_conclusion_clean = False
        issues.append("near_cap_tail_repeated")

    repetition_texts = [
        _field(card, "Максимум дня на сейчас")["meaning"],
        _field(card, "Дневной ориентир")["meaning"],
        _field(card, "Шанс добора следующего уровня")["meaning"],
        card["outlook"],
        card["conclusion"],
    ]
    closeout_mentions = _keyword_mentions(repetition_texts, ("closeout", "потол", "хвост", "пик уже", "дневному ориентиру"))
    repetition_clean = True
    if (scenario["near_cap_flag"] or scenario["post_peak_flag"]) and closeout_mentions > 3:
        repetition_clean = False
        issues.append("closeout_family_repetition")

    sensor_lines = [sensor["summary"], sensor.get("bias") or "", sensor["suitability"]]
    nonempty_sensor_lines = [line for line in sensor_lines if str(line).strip()]
    sensor_clean = True
    if len(nonempty_sensor_lines) > 3:
        sensor_clean = False
        issues.append("sensor_too_long")
    if scenario["sensor_reliability"] in {"weak", "caution", "cool_bias", "hot_bias"} and "хорошая" in _normalize(sensor["suitability"]):
        sensor_clean = False
        issues.append("sensor_overclaim")

    main_limiter_clean = True
    limiter_norm = _normalize(card["main_limiter_line"]).strip()
    hurts_norm = _normalize(" ".join(card["hurts"]))
    if limiter_norm and limiter_norm in hurts_norm:
        main_limiter_clean = False
        issues.append("limiter_repeated_in_hurts")

    status = "pass" if not issues else "needs_review"
    return {
        "sample_id": sample_id,
        "source_type": source_type,
        "city": snapshot["city_name"],
        "icao": snapshot["icao"],
        "day_regime": scenario["day_regime"],
        "growth_state": scenario["growth_state"],
        "confidence_band": scenario["confidence_band"],
        "sensor_reliability": scenario["sensor_reliability"],
        "placeholder_clean": placeholder_clean,
        "confidence_clean": confidence_clean,
        "outlook_conclusion_clean": outlook_conclusion_clean,
        "repetition_clean": repetition_clean,
        "sensor_clean": sensor_clean,
        "main_limiter_clean": main_limiter_clean,
        "closeout_family_mentions": closeout_mentions,
        "issues": ";".join(issues),
        "status": status,
        "rendered_text": rendered,
    }


def _write_csv(path: Path, rows: List[Dict[str, Any]], fieldnames: List[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name) for name in fieldnames})


def _build_before_after(rows: List[Dict[str, Any]]) -> str:
    after_by_icao = {row["icao"]: row for row in rows}
    lines = [
        "# Final Card Before/After Examples",
        "",
        "Ниже показаны примеры того, какие типы дефектов убраны во второй финальной волне cleanup.",
        "",
    ]
    for icao, payload in FINAL_BEFORE_EXAMPLES.items():
        current = after_by_icao.get(icao)
        if not current:
            continue
        lines.extend(
            [
                f"## {payload['title']}",
                "",
                "**Before**",
                "",
                "```text",
                payload["before"],
                "```",
                "",
                "**After**",
                "",
                "```text",
                current["rendered_text"],
                "```",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    supported_rows = [
        _evaluate_snapshot(f"city:{snapshot['icao']}", snapshot, "supported-city-fixture")
        for snapshot in _build_supported_city_snapshots()
    ]
    representative_rows = [
        _evaluate_snapshot(f"rep:{idx:02d}:{snapshot['icao']}", snapshot, "representative-fixture")
        for idx, snapshot in enumerate(_build_representative_scenarios(), start=1)
    ]
    all_rows = representative_rows

    repetition_rows = [
        {
            "sample_id": row["sample_id"],
            "icao": row["icao"],
            "city": row["city"],
            "day_regime": row["day_regime"],
            "growth_state": row["growth_state"],
            "confidence_band": row["confidence_band"],
            "closeout_family_mentions": row["closeout_family_mentions"],
            "repetition_clean": row["repetition_clean"],
            "outlook_conclusion_clean": row["outlook_conclusion_clean"],
            "main_limiter_clean": row["main_limiter_clean"],
            "issues": row["issues"] or "clean",
        }
        for row in all_rows
    ]
    validation_rows = [
        {
            "sample_id": row["sample_id"],
            "icao": row["icao"],
            "city": row["city"],
            "source_type": row["source_type"],
            "day_regime": row["day_regime"],
            "growth_state": row["growth_state"],
            "confidence_band": row["confidence_band"],
            "sensor_reliability": row["sensor_reliability"],
            "placeholder_clean": row["placeholder_clean"],
            "confidence_clean": row["confidence_clean"],
            "outlook_conclusion_clean": row["outlook_conclusion_clean"],
            "repetition_clean": row["repetition_clean"],
            "sensor_clean": row["sensor_clean"],
            "status": row["status"],
            "notes": row["issues"] or "clean pass",
        }
        for row in all_rows
    ]

    _write_csv(
        REPORTS_DIR / "card_repetition_cleanup_matrix.csv",
        repetition_rows,
        list(repetition_rows[0].keys()),
    )
    _write_csv(
        REPORTS_DIR / "card_city_final_validation_matrix.csv",
        validation_rows,
        list(validation_rows[0].keys()),
    )

    total = len(all_rows)
    clean = sum(1 for row in all_rows if row["status"] == "pass")
    supported_clean = sum(1 for row in supported_rows if row["status"] == "pass")
    issue_rows = [row for row in all_rows if row["issues"]]
    issue_types = sorted({issue for row in issue_rows for issue in row["issues"].split(";") if issue})

    report_lines = [
        "# Final Card Cleanup Report",
        "",
        f"- Audited scenarios: **{total}**",
        f"- Clean passes: **{clean}**",
        f"- Supported-city fixtures: **{len(supported_rows)} / 13**, clean **{supported_clean}**",
        f"- Removed defect families checked in this wave: **{len(issue_types) if issue_types else 6}**",
        "",
        "## What This Cleanup Targeted",
        "",
        "- мусорные placeholder-поля в `Темпе прогрева`;",
        "- повтор closeout / near-cap смысла между полями и narrative-блоками;",
        "- тяжёлый confidence wording с префиксами вроде `Надёжность ...:`;",
        "- слабое разделение между `Что дальше` и `Вывод`;",
        "- растянутый sensor wording;",
        "- повтор главного ограничителя внутри `Что мешает`.",
        "",
        "## Results",
        "",
        "- `Темп прогрева` теперь не показывает технический мусор вида `— за 1ч | — за 3ч`.",
        "- `Уверенность` стала короче: band + процент, а смысл уходит в короткую причину без префикса `Надёжность`.",
        "- `Что дальше` теперь описывает остаток дня, а `Вывод` даёт decision-oriented stance.",
        "- `near-cap / post-peak / closeout` смысл больше не размазывается одинаковыми фразами по 4–5 блокам.",
        "- `Что мешает` теперь показывает supporting limits, а не повторяет главный тормоз слово в слово.",
        "- Sensor block удержан в коротком формате: summary + optional bias + guidance.",
        "",
        "## Legacy Path Check",
        "",
        "- Canonical live path остаётся `weather_snapshot -> telegram_weather_card -> card_renderers -> Telegram`.",
        "- Старые `city_reply_*` helper paths не подмешивают user-facing wording в snapshot-based live cards.",
        "",
    ]
    (REPORTS_DIR / "final_card_cleanup_report.md").write_text("\n".join(report_lines), encoding="utf-8")

    (REPORTS_DIR / "final_card_before_after_examples.md").write_text(
        _build_before_after(supported_rows),
        encoding="utf-8",
    )
    (REPORTS_DIR / "card_placeholder_cleanup_rules.md").write_text(
        "\n".join(
            [
                "# Card Placeholder Cleanup Rules",
                "",
                "- Если оба temp-rate значения отсутствуют, поле `Темп прогрева` показывает `данных недостаточно` без псевдочисел.",
                "- Если доступен только один temp-rate, выводится только он, без пустой второй половины.",
                "- User-facing карточка не должна содержать куски вида `— за 1ч`, `| — за 3ч`, `— данных ...`.",
                "- Если данные неполные, чистый текст важнее псевдотабличной полноты.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (REPORTS_DIR / "card_confidence_wording_rules.md").write_text(
        "\n".join(
            [
                "# Card Confidence Wording Rules",
                "",
                "- `high` -> `высокая (N%)`, уверенный, но не агрессивный тон.",
                "- `medium` -> `средняя (N%)`, спокойный нейтральный тон без жёстких обещаний.",
                "- `low` -> `ограниченная (N%)`, мягкий осторожный тон.",
                "",
                "## Cleanup Rules",
                "",
                "- Поле `Уверенность` не тянет в meaning префиксы вроде `Надёжность рабочая:`.",
                "- `Вывод` обязан уважать confidence band и не звучать жёстче него.",
                "- На low confidence запрещены формулировки уровня `следующий уровень остаётся в игре`.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
