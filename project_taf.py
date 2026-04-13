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
        for marker_m in re.finditer(r'(?:FM|TEMPO|BECMG)\s*(\d{2,4})(?:/(\d{4}))?', raw):
            marker_str = marker_m.group(0)
            time_str = marker_m.group(1)
            if 'FM' in marker_str:
                marker_hour = int(time_str[:2])
                marker_day = taf_day
            else:
                marker_day = int(time_str[:2])
                marker_hour = int(time_str[2:4])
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
        for marker_m in re.finditer(r'(?:FM|TEMPO|BECMG)\s*(\d{2,4})(?:/(\d{4}))?', raw):
            marker_str = marker_m.group(0)
            time_str = marker_m.group(1)
            if 'FM' in marker_str:
                marker_hour = int(time_str[:2])
                marker_day = taf_day
            else:
                marker_day = int(time_str[:2])
                marker_hour = int(time_str[2:4])
            start_pos = marker_m.end()
            next_marker = re.search(r'(?:FM|TEMPO|BECMG)', raw[start_pos:])
            end_pos = start_pos + next_marker.start() if next_marker else len(raw)
            segment = raw[start_pos:end_pos]
            has_ts = any(re.search(r'(?<![A-Z])' + c + r'(?![A-Z])', segment) for c in ts_codes_set)
            if has_ts:
                ts_start_utc = (marker_day, marker_hour)
                break
    r["ts_start_utc"] = ts_start_utc

    return r


def parse_taf_precip_probability(raw):
    if not raw:
        return None
    if re.search(r'PROB40', raw):
        return 40
    if re.search(r'PROB30', raw):
        return 30
    return None
