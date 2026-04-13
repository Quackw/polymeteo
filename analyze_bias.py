#!/usr/bin/env python3
"""
Анализ bias моделей прогноза температуры для LLBG (Tel Aviv)
Сравниваем реальный дневной MAX (ERA5) с прогнозами GFS/ECMWF/ICON
"""

import urllib.request
import json
from datetime import datetime, timedelta, timezone

LAT = 32.0055
LON = 34.8854
DAYS = 30

def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:
        print(f"  Ошибка: {e}")
        return None

def get_date_range():
    end   = datetime.now(timezone.utc).date() - timedelta(days=1)  # вчера
    start = end - timedelta(days=DAYS - 1)
    return start.isoformat(), end.isoformat()

start_date, end_date = get_date_range()
print(f"\n📅 Анализ: {start_date} → {end_date} ({DAYS} дней)")
print(f"📍 LLBG Tel Aviv ({LAT}°N, {LON}°E)")
print("="*60)

# ─── 1. Реальные данные ERA5 ───────────────────────────────────
print("\n⏳ Загружаю реальные данные (ERA5)...")
url_real = (
    f"https://archive-api.open-meteo.com/v1/archive"
    f"?latitude={LAT}&longitude={LON}"
    f"&start_date={start_date}&end_date={end_date}"
    f"&daily=temperature_2m_max"
    f"&timezone=Asia/Jerusalem"
)
real_data = fetch(url_real)

if not real_data or "daily" not in real_data:
    print("❌ Не удалось загрузить реальные данные")
    exit(1)

real_dates = real_data["daily"]["time"]
real_maxes = real_data["daily"]["temperature_2m_max"]
print(f"  ✅ Загружено {len(real_dates)} дней реальных данных")

# ─── 2. Архивные прогнозы моделей ─────────────────────────────
# Historical Forecast API — что прогнозировала каждая модель в тот день
MODELS = {
    "GFS":   "gfs_seamless",
    "ECMWF": "ecmwf_ifs025",
    "ICON":  "icon_seamless",
}

model_maxes = {m: {} for m in MODELS}

for name, model_id in MODELS.items():
    print(f"\n⏳ Загружаю прогнозы {name}...")
    url_fc = (
        f"https://historical-forecast-api.open-meteo.com/v1/forecast"
        f"?latitude={LAT}&longitude={LON}"
        f"&start_date={start_date}&end_date={end_date}"
        f"&daily=temperature_2m_max"
        f"&models={model_id}"
        f"&timezone=Asia/Jerusalem"
    )
    fc_data = fetch(url_fc)
    if not fc_data or "daily" not in fc_data:
        print(f"  ⚠️ {name}: нет данных")
        continue
    dates = fc_data["daily"]["time"]
    maxes = fc_data["daily"]["temperature_2m_max"]
    for d, t in zip(dates, maxes):
        if t is not None:
            model_maxes[name][d] = round(t, 1)
    print(f"  ✅ {name}: {len(model_maxes[name])} дней")

# ─── 3. Анализ ────────────────────────────────────────────────
print("\n" + "="*60)
print(f"{'Дата':<12} {'Реальный':>9} {'GFS':>7} {'ECMWF':>8} {'ICON':>7} {'Avg':>7} {'Bias':>7}")
print("-"*60)

biases_gfs   = []
biases_ecmwf = []
biases_icon  = []
biases_avg   = []

for date, real in zip(real_dates, real_maxes):
    if real is None:
        continue
    gfs   = model_maxes["GFS"].get(date)
    ecmwf = model_maxes["ECMWF"].get(date)
    icon  = model_maxes["ICON"].get(date)

    vals = [v for v in [gfs, ecmwf, icon] if v is not None]
    avg  = round(sum(vals) / len(vals), 1) if vals else None

    gfs_str   = f"{gfs:.1f}"   if gfs   else "  —  "
    ecmwf_str = f"{ecmwf:.1f}" if ecmwf else "  —  "
    icon_str  = f"{icon:.1f}"  if icon  else "  —  "
    avg_str   = f"{avg:.1f}"   if avg   else "  —  "

    bias = round(avg - real, 1) if avg else None
    bias_str = f"{bias:+.1f}" if bias is not None else "  —  "

    print(f"{date:<12} {real:>9.1f} {gfs_str:>7} {ecmwf_str:>8} {icon_str:>7} {avg_str:>7} {bias_str:>7}")

    if gfs   is not None: biases_gfs.append(gfs - real)
    if ecmwf is not None: biases_ecmwf.append(ecmwf - real)
    if icon  is not None: biases_icon.append(icon - real)
    if avg   is not None: biases_avg.append(avg - real)

# ─── 4. Итоги ─────────────────────────────────────────────────
print("="*60)

def stats(lst):
    if not lst: return "—"
    avg = sum(lst) / len(lst)
    return f"{avg:+.2f}°C"

print(f"\n📊 ИТОГИ ({DAYS} дней)")
print(f"  GFS   bias: {stats(biases_gfs):>8}   (+ = завышает, - = занижает)")
print(f"  ECMWF bias: {stats(biases_ecmwf):>8}")
print(f"  ICON  bias: {stats(biases_icon):>8}")
print(f"  Avg   bias: {stats(biases_avg):>8}")

if biases_avg:
    best = min(
        [("GFS", biases_gfs), ("ECMWF", biases_ecmwf), ("ICON", biases_icon)],
        key=lambda x: abs(sum(x[1]) / len(x[1])) if x[1] else 999
    )
    print(f"\n🏆 Самая точная модель: {best[0]}")

print()
