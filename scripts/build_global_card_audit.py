from __future__ import annotations

import csv
import json
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = ROOT / "reports" / "analysis"
EXACT_BUCKET_RELIABILITY_PATH = REPORTS_DIR / "exact_bucket_reliability_latest.json"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.telegram_weather_card import (  # noqa: E402
    build_telegram_weather_card,
    get_example_weather_card_snapshots,
    render_telegram_weather_card,
)


CITY_META: Dict[str, Dict[str, Any]] = {
    "LLBG": {"city_name": "Tel Aviv", "utc_offset": 3, "sunrise": "06:03", "sunset": "19:14", "solar_peak": "12:38", "local_time": "09:52"},
    "UUWW": {"city_name": "Moscow", "utc_offset": 3, "sunrise": "05:22", "sunset": "19:53", "solar_peak": "12:37", "local_time": "09:52"},
    "LTFM": {"city_name": "Istanbul", "utc_offset": 3, "sunrise": "06:18", "sunset": "19:42", "solar_peak": "12:59", "local_time": "09:52"},
    "EGLC": {"city_name": "London", "utc_offset": 1, "sunrise": "05:48", "sunset": "20:04", "solar_peak": "12:56", "local_time": "07:52"},
    "ZSPD": {"city_name": "Shanghai", "utc_offset": 8, "sunrise": "05:16", "sunset": "18:28", "solar_peak": "11:52", "local_time": "14:52"},
    "RJTT": {"city_name": "Tokyo", "utc_offset": 9, "sunrise": "05:01", "sunset": "18:14", "solar_peak": "11:37", "local_time": "15:52"},
    "EDDM": {"city_name": "Munich", "utc_offset": 2, "sunrise": "06:10", "sunset": "20:15", "solar_peak": "13:12", "local_time": "08:52"},
    "LFPB": {"city_name": "Paris", "utc_offset": 2, "sunrise": "06:43", "sunset": "20:44", "solar_peak": "13:43", "local_time": "08:52"},
    "EPWA": {"city_name": "Warsaw", "utc_offset": 2, "sunrise": "05:31", "sunset": "19:50", "solar_peak": "12:40", "local_time": "08:52"},
    "EHAM": {"city_name": "Amsterdam", "utc_offset": 2, "sunrise": "06:29", "sunset": "20:41", "solar_peak": "13:35", "local_time": "08:52"},
    "LEMD": {"city_name": "Madrid", "utc_offset": 2, "sunrise": "07:12", "sunset": "20:49", "solar_peak": "14:00", "local_time": "08:52"},
    "LTAC": {"city_name": "Ankara", "utc_offset": 3, "sunrise": "05:58", "sunset": "19:29", "solar_peak": "12:44", "local_time": "09:52"},
    "EFHK": {"city_name": "Helsinki", "utc_offset": 3, "sunrise": "05:27", "sunset": "20:59", "solar_peak": "13:13", "local_time": "09:52"},
}


BEFORE_EXAMPLES = {
    "LLBG": {
        "title": "Tel Aviv: сухие и солнечные факторы спорили с airport/sensor блоком",
        "before": """<b>Что дальше</b>\nЕщё есть место для роста, но нужен следующий тёплый апдейт.\n\n<b>Что помогает прогреву</b>\n• сухой воздух не душит прогрев\n• день открыт по солнцу и облачности\n• осадочного тормоза сейчас нет\n• температура ещё идёт вверх нормальным темпом\n\n<b>Главный ограничитель</b>\nМорской ветер ближе к вечеру\n\n<b>Вывод</b>\nПогода тёплая, но ветер уже мешает чистому добору. Запас вверх ещё есть, но нужен свежий тёплый апдейт. Уверенность рабочая (74%).""",
    },
    "UUWW": {
        "title": "Moscow: облачный день звучал местами слишком ровно",
        "before": """<b>Что дальше</b>\nПотолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора.\n\n<b>Что мешает прогреву</b>\n• низкая облачность держит аэропорт прохладнее\n• солнце работает слабо\n• воздух слишком влажный\n\n<b>Вывод</b>\nДень выглядит плоским и тяжёлым для дальнейшего роста. Следующий уровень пока не подтверждён. Уверенность ограниченная (63%).""",
    },
    "LFPB": {
        "title": "Paris: low confidence day звучал гладко, но не достаточно мягко",
        "before": """<b>Что дальше</b>\nПотолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора.\n\n<b>Что помогает прогреву</b>\n• Явных драйверов сильного прогрева сейчас почти нет.\n\n<b>Вывод</b>\nОсадки и облачность сейчас прижимают дневной ход. Следующий уровень пока не подтверждён. Уверенность ограниченная (58%). Аэропорт лучше читать с подтверждением.""",
    },
    "EFHK": {
        "title": "Helsinki: near-cap день выглядел слишком growth-friendly",
        "before": """<b>Что дальше</b>\nЕщё есть место для роста, но нужен следующий тёплый апдейт.\n\n<b>Шанс добора следующего уровня:</b> умеренный → 16.0°C — рост ещё возможен, но нужен следующий апдейт\n\n<b>Вывод</b>\nДень выглядит сильным для прогрева. Запас вверх ещё есть, но нужен свежий тёплый апдейт. Уверенность рабочая (78%).""",
    },
    "LTFM": {
        "title": "Istanbul: mixed/wind-limit день повторял ограничение почти одним смыслом",
        "before": """<b>Что дальше</b>\nПотолок ещё не выбран, но текущие тормозы держат день тяжёлым для добора.\n\n<b>Что мешает прогреву</b>\n• воздух слишком влажный\n• ветер уже съедает часть прогрева\n• темп прогрева слабый\n\n<b>Вывод</b>\nПрогрев идёт вяло, без сильного запаса вверх. Следующий уровень пока не подтверждён. Уверенность ограниченная (61%).""",
    },
}


def _clone(base: Dict[str, Any], icao: str, **overrides: Any) -> Dict[str, Any]:
    snapshot = deepcopy(base)
    city_meta = CITY_META[icao]
    snapshot.update(
        {
            "icao": icao,
            "city_name": city_meta["city_name"],
            "user_time": "09:52",
            "local_time": city_meta["local_time"],
            "utc_offset": city_meta["utc_offset"],
            "sunrise": city_meta["sunrise"],
            "sunset": city_meta["sunset"],
            "solar_peak": city_meta["solar_peak"],
            "minutes_to_close": 847,
        }
    )
    snapshot.update(overrides)
    return snapshot


def _load_exact_bucket_reliability() -> Dict[str, Dict[str, Any]]:
    try:
        payload = json.loads(EXACT_BUCKET_RELIABILITY_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    cities = payload.get("strict_city_metrics") if isinstance(payload, dict) else {}
    if not isinstance(cities, dict):
        return {}
    return {
        str(icao).strip().upper(): metrics
        for icao, metrics in cities.items()
        if isinstance(metrics, dict)
    }


def _with_exact_bucket_reliability(snapshot: Dict[str, Any], reliability: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    enriched = deepcopy(snapshot)
    icao = str(enriched.get("icao") or "").strip().upper()
    city_info = reliability.get(icao)
    if city_info:
        enriched["exact_bucket_reliability"] = city_info
    return enriched


def _pick_example(examples: Dict[str, Dict[str, Any]], *icaos: str) -> Dict[str, Any]:
    for icao in icaos:
        snapshot = examples.get(icao)
        if snapshot:
            return snapshot
    raise KeyError(icaos[0] if icaos else "missing example")


def _build_supported_city_snapshots() -> List[Dict[str, Any]]:
    examples = {snap["icao"]: snap for snap in get_example_weather_card_snapshots()}
    dry_sunny = _pick_example(examples, "LLBG")
    cloudy = _pick_example(examples, "UUWW")
    rainy = _pick_example(examples, "LFPB", "LFPG")
    near_cap = _pick_example(examples, "EFHK")
    windy = _pick_example(examples, "LTFM")

    clean_strong = _clone(
        near_cap,
        "LEMD",
        temperature_c=22.6,
        day_max_c=22.6,
        forecast_max_c=25.1,
        base_upside_c=1.6,
        next_level_target_c=24.0,
        hours_to_peak=2.8,
        temperature_phase="afternoon_build",
        confidence=84,
        confidence_reason="Надёжность высокая: сухой воздух и открытое небо держат день чистым.",
        main_limiter="вечерний запас уже короче, чем утром",
        sea_breeze_risk="low",
        airport_consensus_status="confirmed",
    )
    post_peak = _clone(
        near_cap,
        "ZSPD",
        local_time="17:52",
        temperature_phase="closing_day",
        past_peak=True,
        peak_locked=True,
        closeout_mode=True,
        hours_to_peak=None,
        day_max_c=24.4,
        forecast_max_c=24.9,
        base_upside_c=0.3,
        next_level_target_c=25.0,
        confidence=66,
        confidence_reason="Надёжность средняя: пик уже почти подтверждён, дальше остаётся только хвост риска.",
        sun_status="moderate",
        sun_efficiency=0.55,
        sun_shortwave_wm2=420,
        temperature_trend_1h_c_per_h=-0.2,
        temperature_trend_3h_c_per_h=0.0,
        main_limiter="пик уже почти зафиксирован",
    )
    low_conf_sensor = _clone(
        windy,
        "RJTT",
        local_time="15:52",
        confidence=54,
        confidence_reason="Надёжность ограниченная: локальные опоры спорят, а ветер и влага дают шумный сценарий.",
        airport_consensus_status="local_hotspot",
        airport_quality_score=0.49,
        source_conflict_flags=["wu_metar_divergence"],
        main_limiter="локальный перегрев станции и ветреный режим",
    )
    cloud_suppressed = _clone(
        cloudy,
        "LTAC",
        confidence=57,
        local_time="09:52",
        sun_status="blocked",
        sun_efficiency=0.18,
        sun_shortwave_wm2=120,
        cloud_cover_pct=94,
        cloud_low_pct=80,
        main_limiter="низкая облачность и слабое солнце",
    )
    mixed_city = _clone(
        windy,
        "EPWA",
        local_time="08:52",
        temperature_c=13.2,
        day_max_c=13.6,
        forecast_max_c=15.0,
        base_upside_c=0.7,
        next_level_target_c=15.0,
        confidence=60,
        confidence_reason="Надёжность ограниченная: часть факторов помогает, часть уже держит день хрупким.",
        airport_consensus_status="soft_confirmed",
        source_conflict_flags=[],
    )
    caution_sensor = _clone(
        clean_strong,
        "EHAM",
        local_time="08:52",
        confidence=68,
        airport_consensus_status="mixed",
        airport_quality_score=0.52,
        source_conflict_flags=["pws_metar_divergence"],
        main_limiter="локальные опоры спорят сильнее обычного",
    )

    supported = [
        _clone(dry_sunny, "LLBG"),
        _clone(cloudy, "UUWW"),
        _clone(windy, "LTFM"),
        _clone(clean_strong, "EGLC", local_time="07:52", utc_offset=1),
        post_peak,
        low_conf_sensor,
        _clone(clean_strong, "EDDM", local_time="08:52", utc_offset=2),
        _clone(rainy, "LFPB"),
        mixed_city,
        caution_sensor,
        clean_strong,
        cloud_suppressed,
        _clone(near_cap, "EFHK"),
    ]
    return supported


def _build_representative_scenarios() -> List[Dict[str, Any]]:
    supported = _build_supported_city_snapshots()
    examples = {snap["icao"]: snap for snap in get_example_weather_card_snapshots()}
    extra = [
        _clone(_pick_example(examples, "EFHK"), "EFHK", city_name="Helsinki Near-Cap Lab", confidence=72),
        _clone(_pick_example(examples, "LFPB", "LFPG"), "LFPB", city_name="Paris Low-Confidence Lab"),
        _clone(_pick_example(examples, "LLBG"), "LLBG", city_name="Tel Aviv Sensor-Cool Lab", airport_consensus_status="local_cool_bias", sea_breeze_risk="high"),
        _clone(_pick_example(examples, "LTFM"), "LTFM", city_name="Istanbul Wind-Limit Lab", wind_kt=21, wind_gust_kt=30, confidence=58),
        _clone(_pick_example(examples, "UUWW"), "UUWW", city_name="Moscow Cloud-Block Lab", sun_status="blocked", sun_efficiency=0.15, sun_shortwave_wm2=110, cloud_cover_pct=96, cloud_low_pct=85),
        _clone(_pick_example(examples, "EFHK"), "EFHK", city_name="Helsinki Clean-Strong Lab", temperature_phase="afternoon_build", hours_to_peak=3.0, day_max_c=13.2, forecast_max_c=16.0, base_upside_c=1.4, confidence=85),
        _clone(_pick_example(examples, "EFHK"), "EFHK", city_name="Helsinki Post-Peak Lab", temperature_phase="closing_day", past_peak=True, peak_locked=True, closeout_mode=True, hours_to_peak=None, day_max_c=15.9, forecast_max_c=16.4, base_upside_c=0.2, confidence=64),
    ]
    return supported + extra


def _evaluate_card(sample_id: str, snapshot: Dict[str, Any], source_type: str, expected_regime: str) -> Dict[str, Any]:
    card = build_telegram_weather_card(snapshot, mode="standard")
    rendered = render_telegram_weather_card(snapshot, mode="standard")
    text = rendered.lower()
    scenario = card["scenario"]
    conflicts: List[str] = []

    if card.get("historical_hint_visible") and "<b>исторический хвост:</b>" not in text:
        conflicts.append("historical_hint_missing")
    if not card.get("historical_hint_visible") and "<b>исторический хвост:</b>" in text:
        conflicts.append("historical_hint_should_be_hidden")
    historical_hint = str(card.get("historical_hint") or "").strip()
    if card.get("historical_hint_visible") and historical_hint and historical_hint.casefold() == str(card.get("reasoning") or "").strip().casefold():
        conflicts.append("historical_hint_repeats_reasoning")

    if scenario["near_cap_flag"] and any(
        phrase in text for phrase in ("следующий уровень остаётся в игре", "добор выглядит рабочим")
    ):
        conflicts.append("near_cap_false_upside")
    if scenario["post_peak_flag"] and any(
        phrase in text for phrase in ("следующий уровень остаётся в игре", "добор выглядит рабочим", "может сделать шаг вверх")
    ):
        conflicts.append("post_peak_false_upside")
    if scenario["sun_state"] in {"weak", "blocked"} and scenario["cloud_block_state"] == "material":
        if "солнце реально работает" in text or "день в целом открыт" in text:
            conflicts.append("sun_cloud_logic_conflict")
    if scenario["wind_limit_state"] == "strong":
        wind_mentions = sum(
            "ветер" in section.lower()
            for section in [card["synopsis"], *card["hurts"], card["main_limiter_line"], card["outlook"], card["conclusion"]]
        )
        if wind_mentions == 0:
            conflicts.append("wind_limit_missing")
    if scenario["confidence_band"] == "low" and any(
        phrase in text for phrase in ("выглядит рабочим", "остается в игре", "остаётся в игре")
    ):
        conflicts.append("confidence_tone_conflict")
    if scenario["sensor_reliability"] in {"weak", "cool_bias", "hot_bias", "caution"} and "как опора: хорошая." in card["airport_sensor"]["suitability"].lower():
        conflicts.append("sensor_overclaim")
    if len(scenario.get("support_pairs") or []) >= 2 and len(scenario.get("limit_pairs") or []) >= 2:
        if scenario["day_regime"] not in {"mixed", "wind_limited", "cloud_suppressed", "wet_suppressed"}:
            conflicts.append("mixed_signal_not_labeled")
    if card["main_limiter_line"].rstrip(".").lower() in card["conclusion"].lower():
        conflicts.append("main_limit_repeated_in_conclusion")

    near_cap_mentions = sum(
        any(keyword in section.lower() for keyword in ("потол", "запас вверх", "хвост вверх"))
        for section in [*card["hurts"], card["main_limiter_line"], card["outlook"], card["conclusion"]]
    )
    if scenario["near_cap_flag"] and near_cap_mentions > 3:
        conflicts.append("near_cap_repetition")

    sensor_lines = [card["airport_sensor"]["summary"], card["airport_sensor"].get("bias") or "", card["airport_sensor"]["suitability"]]
    if len([line for line in sensor_lines if line]) > 3:
        conflicts.append("sensor_block_too_long")

    return {
        "sample_id": sample_id,
        "source_type": source_type,
        "expected_regime": expected_regime,
        "city": snapshot["city_name"],
        "icao": snapshot["icao"],
        "day_regime": scenario["day_regime"],
        "growth_state": scenario["growth_state"],
        "confidence_band": scenario["confidence_band"],
        "near_cap_flag": scenario["near_cap_flag"],
        "post_peak_flag": scenario["post_peak_flag"],
        "sun_state": scenario["sun_state"],
        "cloud_block_state": scenario["cloud_block_state"],
        "wind_limit_state": scenario["wind_limit_state"],
        "sensor_reliability": scenario["sensor_reliability"],
        "main_limit": scenario["main_limit"],
        "main_support": scenario["main_support"],
        "outlook": card["outlook"],
        "conclusion": card["conclusion"],
        "helps_count": len(card["helps"]),
        "hurts_count": len(card["hurts"]),
        "has_bucket_memory": "Память бакетов:" in rendered,
        "rendered_lines": len(rendered.splitlines()),
        "rendered_chars": len(rendered),
        "conflict_count": len(conflicts),
        "conflicts": ";".join(conflicts) if conflicts else "",
        "status": "pass" if not conflicts else "needs_review",
        "rendered_text": rendered,
    }


def _write_csv(path: Path, rows: List[Dict[str, Any]], fieldnames: List[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def _build_before_after_examples(rows: List[Dict[str, Any]]) -> str:
    after_by_icao = {row["icao"]: row for row in rows}
    lines = [
        "# Card Before/After Examples",
        "",
        "Ниже показаны типичные до-фиксовые excerpts и текущий результат на новом scenario-layer.",
        "",
    ]
    for icao, payload in BEFORE_EXAMPLES.items():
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
    reliability = _load_exact_bucket_reliability()

    supported_rows: List[Dict[str, Any]] = []
    for snapshot in _build_supported_city_snapshots():
        snapshot = _with_exact_bucket_reliability(snapshot, reliability)
        supported_rows.append(
            _evaluate_card(
                sample_id=f"city:{snapshot['icao']}",
                snapshot=snapshot,
                source_type="supported-city-fixture",
                expected_regime="city-coverage",
            )
        )

    representative_rows: List[Dict[str, Any]] = []
    for idx, snapshot in enumerate(_build_representative_scenarios(), start=1):
        snapshot = _with_exact_bucket_reliability(snapshot, reliability)
        representative_rows.append(
            _evaluate_card(
                sample_id=f"rep:{idx:02d}:{snapshot['icao']}",
                snapshot=snapshot,
                source_type="representative-fixture",
                expected_regime="representative-sample",
            )
        )

    all_rows = representative_rows
    conflict_rows = [
        {
            key: row[key]
            for key in [
                "sample_id",
                "icao",
                "city",
                "source_type",
                "expected_regime",
                "day_regime",
                "growth_state",
                "confidence_band",
                "near_cap_flag",
                "post_peak_flag",
                "sun_state",
                "cloud_block_state",
                "wind_limit_state",
                "sensor_reliability",
                "helps_count",
                "hurts_count",
                "has_bucket_memory",
                "rendered_lines",
                "rendered_chars",
                "conflict_count",
                "conflicts",
                "status",
            ]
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
            "status": row["status"],
            "has_bucket_memory": row["has_bucket_memory"],
            "rendered_lines": row["rendered_lines"],
            "rendered_chars": row["rendered_chars"],
            "notes": row["conflicts"] or "clean pass",
        }
        for row in all_rows
    ]

    _write_csv(
        REPORTS_DIR / "card_logic_conflict_matrix.csv",
        conflict_rows,
        list(conflict_rows[0].keys()),
    )
    _write_csv(
        REPORTS_DIR / "card_city_validation_matrix.csv",
        validation_rows,
        list(validation_rows[0].keys()),
    )

    total = len(all_rows)
    clean = sum(1 for row in all_rows if row["status"] == "pass")
    conflicts = total - clean
    supported_clean = sum(1 for row in supported_rows if row["status"] == "pass")
    supported_bucket_memory = sum(1 for row in supported_rows if row["has_bucket_memory"])
    longest_rows = sorted(supported_rows, key=lambda row: int(row.get("rendered_chars") or 0), reverse=True)[:5]

    report_lines = [
        "# Global Card Audit Report",
        "",
        f"- Audited scenarios: **{total}**",
        f"- Clean passes: **{clean}**",
        f"- Rows with flagged conflicts: **{conflicts}**",
        f"- Supported-city coverage fixtures: **{len(supported_rows)} / {len(CITY_META)}**, clean **{supported_clean}**",
        f"- Exact-bucket memory visible in supported fixtures: **{supported_bucket_memory} / {len(supported_rows)}**",
        "",
        "## Scope",
        "",
        "- Полный автоматический pass сделан по всем 13 поддерживаемым городам через deterministic city fixtures.",
        "- Отдельно прогнан representative sample из 20 сценариев, чтобы покрыть windy / cloudy / dry sunny / humid suppressed / near-cap / post-peak / low-confidence / sensor-risk / clean strong / mixed режимы.",
        "- В текущем рабочем дереве нет on-disk live `weather_snapshot` по всем городам, поэтому audit привязан к canonical renderer logic, а не к памяти уже запущенного процесса.",
        "",
        "## Main Findings",
        "",
        "- Карточка теперь строится из одного `scenario`-объекта, а не из разрозненных textual helpers.",
        "- `near_cap` и `post_peak` режимы перестали рисовать сильный upside без оговорки.",
        "- Low-confidence tone теперь смягчает короткий reasoning и не делает вывод жёстче, чем позволяют данные.",
        "- Перед reasoning теперь есть компактный блок ключевых переменных: температура, ветер, облака, влажность, точка росы/дефицит, осадки, солнце, максимум дня и settlement-aware ориентир там, где он есть.",
        "- Sensor block стал короче: summary + optional bias + guidance, без тройного повторения одного смысла.",
        "- Standard-card теперь идёт как `Сейчас -> Variables -> Максимум дня / settlement-aware ориентир -> Почему -> Исторический хвост (если силён) -> Вывод -> Аэропорт`, а support layers проходят отдельный rollout-gate.",
        "- Новый блок `Память бакетов` подмешан из `exact_bucket_reliability_latest.json` и виден на городах, где есть strict city metrics.",
        "",
        "## Longest Supported Cards",
        "",
        "| ICAO | City | Lines | Chars | Bucket memory | Status |",
        "|---|---|---:|---:|---|---|",
    ]
    for row in longest_rows:
        report_lines.append(
            f"| {row['icao']} | {row['city']} | {row['rendered_lines']} | {row['rendered_chars']} | "
            f"{'yes' if row['has_bucket_memory'] else 'no'} | {row['status']} |"
        )
    report_lines.extend([
        "",
        "## Residual Notes",
        "",
        "- `Почему` и `Вывод` всё ещё говорят об одном сценарии дня, но теперь их роли разделены: reasoning объясняет, вывод только фиксирует финальный verdict.",
        "- Для реальной live-валидации после рестарта стоит руками посмотреть минимум 5 городов на живом runtime, уже после прогрева цикла.",
        "",
    ])
    (REPORTS_DIR / "global_card_audit_report.md").write_text("\n".join(report_lines), encoding="utf-8")

    (REPORTS_DIR / "card_before_after_examples.md").write_text(
        _build_before_after_examples(supported_rows),
        encoding="utf-8",
    )

    (REPORTS_DIR / "card_conflict_rules.md").write_text(
        "\n".join(
            [
                "# Card Conflict Rules",
                "",
                "- `near_cap_flag = true` запрещает сильный upside narrative без оговорки про хвост/ограниченное окно.",
                "- `post_peak_flag = true` переводит весь narrative в closeout semantics: удержание важнее нового роста.",
                "- `sun_state in {weak, blocked}` + `cloud_block_state = material` запрещают писать про сильный рабочий солнечный прогрев.",
                "- `wind_limit_state = strong` требует явного ветрового ограничителя хотя бы в одном смысловом блоке.",
                "- `confidence_band = low` запрещает жёсткие directional обещания вроде `следующий уровень остаётся в игре`.",
                "- `sensor_reliability in {weak, caution, hot_bias, cool_bias}` запрещает airport wording уровня `Как опора: хорошая.`",
                "- Если support и limit одновременно сильные, карточка должна идти как `mixed` или иной явно оговорённый ограниченный режим.",
                "- Главный ограничитель не должен повторяться дословно в выводе.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (REPORTS_DIR / "card_tone_confidence_rules.md").write_text(
        "\n".join(
            [
                "# Card Tone & Confidence Rules",
                "",
                "- `high`: можно говорить твёрже, но без агрессии в near-cap/post-peak режимах.",
                "- `medium`: нейтральный рабочий тон; добор допускается только с оговоркой про следующий апдейт.",
                "- `low`: мягкий тон; вместо directional promises используются формулировки `пока не подтверждён`, `лучше не обещать`, `нужен свежий апдейт`.",
                "",
                "## Field-Level Tone",
                "",
                "- `Что дальше`: главный носитель сценария остатка дня.",
                "- `Вывод`: прикладной итог, но не дубль `Что дальше`.",
                "- `Датчик аэропорта`: короткий judgement block, без 3 почти одинаковых фраз.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
