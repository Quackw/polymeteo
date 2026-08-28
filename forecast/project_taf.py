import re
from datetime import datetime, timezone


TAF_PHENOM = [
    ("TSRA", "гроза с дождём"), ("TSSN", "гроза со снегом"),
    ("TSGS", "гроза с градом"), ("TS",   "гроза"),
    ("SHRA", "ливневый дождь"), ("SHSN", "ливневый снег"),
    ("FZRA", "ледяной дождь"),  ("RASN", "снег с дождём"),
    ("RA",   "дождь"),          ("SN",   "снег"),
    ("DZ",   "морось"),         ("GR",   "град"),
    ("FG",   "туман"),
]


def _taf_marker_day_hour(marker_str, time_str, taf_day):
    """Return a validated marker day/hour, or None for malformed markers."""
    if marker_str.startswith("FM"):
        if len(time_str) == 6:
            marker_day = int(time_str[:2])
            marker_hour_text = time_str[2:4]
        elif len(time_str) >= 2:
            # Preserve compatibility with abbreviated legacy input.
            marker_day = taf_day
            marker_hour_text = time_str[:2]
        else:
            return None
    else:
        if len(time_str) != 4:
            return None
        marker_day = int(time_str[:2])
        marker_hour_text = time_str[2:4]

    marker_hour = int(marker_hour_text)
    if not 1 <= marker_day <= 31 or not 0 <= marker_hour <= 23:
        return None
    return marker_day, marker_hour


def parse_taf(raw, today_utc_day=None):
    r = {}
    if not raw:
        return r

    if today_utc_day is None:
        today_utc_day = datetime.now(timezone.utc).day

    m = re.search(r'TX(-?\d+)/(\d{2})(\d{2})Z', raw)
    if m:
        tx_day = int(m.group(2))
        if tx_day == today_utc_day:
            r["tx"], r["tx_time"] = int(m.group(1)), m.group(2) + m.group(3)

    m = re.search(r'TN(-?\d+)/(\d{2})(\d{2})Z', raw)
    if m:
        tn_day = int(m.group(2))
        if tn_day == today_utc_day:
            r["tn"], r["tn_time"] = int(m.group(1)), m.group(2) + m.group(3)

    phenomena = []
    for code, desc in TAF_PHENOM:
        if re.search(r'(?<![A-Z+\-])' + re.escape(code) + r'(?![A-Z])', raw):
            phenomena.append((code, desc))
    r["phenomena"] = phenomena

    ts_codes = {"TS", "TSRA", "TSSN", "TSGS"}
    r["has_thunderstorm"] = any(code in ts_codes for code, _ in phenomena)

    vis_m = re.search(r'(?:^|\s)(\d{4})(?:\s|$)', raw)
    if vis_m:
        v = int(vis_m.group(1))
        r["visibility_m"] = v if v < 9999 else None

    wm = re.search(r'(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)', raw)
    if wm:
        spd = int(wm.group(2))
        gust = int(wm.group(4)) if wm.group(4) else None
        if wm.group(5) == "MPS":
            spd = round(spd * 1.944)
            if gust:
                gust = round(gust * 1.944)
        r["wind_dir"] = wm.group(1)
        r["wind_kt"] = spd
        r["wind_gust"] = gust

    precip_start_utc = None
    precip_codes = {'RA', 'SN', 'SHRA', 'SHSN', 'TS', 'TSRA', 'TSSN', 'TSGS', 'DZ', 'FZRA', 'RASN', 'BR'}
    header_m = re.search(r'TAF\s+\w+\s+(\d{2})\d{4}Z', raw)
    if header_m:
        taf_day = int(header_m.group(1))
        for marker_m in re.finditer(r'(?:FM|TEMPO|BECMG)\s*(\d{2,6})(?:/(\d{4}))?', raw):
            marker_str = marker_m.group(0)
            time_str = marker_m.group(1)
            marker_time = _taf_marker_day_hour(marker_str, time_str, taf_day)
            if marker_time is None:
                continue
            marker_day, marker_hour = marker_time
            start_pos = marker_m.end()
            next_marker = re.search(r'(?:FM|TEMPO|BECMG)', raw[start_pos:])
            end_pos = start_pos + next_marker.start() if next_marker else len(raw)
            marker_content = raw[start_pos:end_pos]
            if any(code in marker_content for code in precip_codes):
                precip_start_utc = (marker_day, marker_hour)
                break
    r["precip_start_utc"] = precip_start_utc

    ts_start_utc = None
    ts_codes_set = {'TS', 'TSRA', 'TSSN', 'TSGS'}
    if header_m:
        taf_day = int(header_m.group(1))
        for marker_m in re.finditer(r'(?:FM|TEMPO|BECMG)\s*(\d{2,6})(?:/(\d{4}))?', raw):
            marker_str = marker_m.group(0)
            time_str = marker_m.group(1)
            marker_time = _taf_marker_day_hour(marker_str, time_str, taf_day)
            if marker_time is None:
                continue
            marker_day, marker_hour = marker_time
            start_pos = marker_m.end()
            next_marker = re.search(r'(?:FM|TEMPO|BECMG)', raw[start_pos:])
            end_pos = start_pos + next_marker.start() if next_marker else len(raw)
            segment = raw[start_pos:end_pos]
            has_ts = any(re.search(r'(?<![A-Z])' + c + r'(?![A-Z])', segment) for c in ts_codes_set)
            if has_ts:
                ts_start_utc = (marker_day, marker_hour)
                break
    r["ts_start_utc"] = ts_start_utc

    r["_meta"] = build_taf_metadata(raw, parsed=r, target_day=today_utc_day)

    return r


def parse_taf_precip_probability(raw):
    if not raw:
        return None
    if re.search(r'PROB40', raw):
        return 40
    if re.search(r'PROB30', raw):
        return 30
    return None


def build_taf_metadata(raw, parsed=None, target_day=None):
    parsed = parsed or {}
    text = str(raw or "").strip()
    present = bool(text)
    normalized = re.sub(r"\n\s+", " ", text).strip() if present else ""
    has_header = bool(re.search(r"\bTAF\b", normalized))
    parse_ok = bool(present and has_header)

    meta = {
        "present": present,
        "parse_ok": parse_ok,
        "target_day": target_day,
        "has_header": has_header,
        "has_tx": parsed.get("tx") is not None,
        "has_tn": parsed.get("tn") is not None,
        "has_precip_window": parsed.get("precip_start_utc") is not None,
        "has_ts_window": parsed.get("ts_start_utc") is not None,
        "phenomena_count": len(parsed.get("phenomena") or []),
    }

    if present and not has_header:
        meta["parse_warning"] = "taf_header_missing"
    elif present and not parsed:
        meta["parse_warning"] = "taf_parse_empty"
    else:
        meta["parse_warning"] = None

    return meta


def score_taf_support(
    *,
    taf_tx,
    actual_daymax,
    predicted_max=None,
    taf_present=None,
    taf_parse_ok=None,
    taf_window_alignment_flag=None,
    used_taf_tx=None,
    threshold: float = 1.5,
):
    if taf_present is False:
        return {
            "flag": None,
            "score": None,
            "taf_tx_abs_error": None,
            "delta_vs_prediction": None,
            "state": "taf_missing",
            "reason_code": "taf_missing",
            "summary": "TAF не был доступен на момент оценки дня.",
        }
    if taf_present and taf_parse_ok is False:
        return {
            "flag": None,
            "score": None,
            "taf_tx_abs_error": None,
            "delta_vs_prediction": None,
            "state": "taf_parse_failed",
            "reason_code": "taf_parse_failed",
            "summary": "TAF был, но не дал пригодный parse/result для верификации.",
        }
    if taf_tx is None:
        state = "taf_window_not_aligned" if taf_window_alignment_flag is False else "taf_tx_missing"
        summary = (
            "TAF был, но не дал рабочего TX/TN окна для целевого дня."
            if taf_window_alignment_flag is False
            else "TAF был, но в нём нет пригодного TX для проверки Tmax."
        )
        return {
            "flag": None,
            "score": None,
            "taf_tx_abs_error": None,
            "delta_vs_prediction": None,
            "state": state,
            "reason_code": state,
            "summary": summary,
        }
    if actual_daymax is None:
        return {
            "flag": None,
            "score": None,
            "taf_tx_abs_error": None,
            "delta_vs_prediction": None,
            "state": "actual_daymax_missing",
            "reason_code": "actual_daymax_missing",
            "summary": "Фактический daymax не зафиксирован, поэтому TAF пока нечем проверить.",
        }

    actual = float(actual_daymax)
    taf_tx_value = float(taf_tx)
    abs_error = abs(taf_tx_value - actual)
    if abs_error <= 0.8:
        flag = True
        score = 1.0
        state = "supported"
        summary = "TAF TX хорошо поддержал фактический Tmax."
    elif abs_error <= threshold:
        flag = True
        score = 0.6
        state = "soft_supported"
        summary = "TAF TX был в рабочей зоне, но без запаса."
    else:
        flag = False
        score = 0.0
        state = "unsupported"
        summary = "TAF TX не поддержал фактический Tmax."

    if predicted_max is not None:
        try:
            delta_vs_prediction = float(predicted_max) - taf_tx_value
        except (TypeError, ValueError):
            delta_vs_prediction = None
    else:
        delta_vs_prediction = None

    return {
        "flag": flag,
        "score": score,
        "taf_tx_abs_error": round(abs_error, 1),
        "delta_vs_prediction": None if delta_vs_prediction is None else round(delta_vs_prediction, 1),
        "state": state,
        "reason_code": state,
        "used_taf_tx": bool(used_taf_tx),
        "summary": summary,
    }
