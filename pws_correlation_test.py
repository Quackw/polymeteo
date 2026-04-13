#!/usr/bin/env python3
"""
Тест корреляции: PWS (ILONDO288) vs METAR (EGLC)
Сравниваем почасовые данные за последние 7 дней
"""

import urllib.request
import json
from datetime import datetime, timedelta, timezone

from project_config import WU_API_KEY

PWS_ID      = "ILONDO288"
METAR_ICAO  = "EGLC"
DAYS        = 7  # сколько дней анализируем

def fetch(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        return urllib.request.urlopen(req, timeout=15).read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"  [ошибка] {e}")
        return None

def get_pws_history(date_str):
    """Почасовые данные PWS за дату (YYYYMMDD)."""
    url = (
        f"https://api.weather.com/v2/pws/history/hourly"
        f"?stationId={PWS_ID}&format=json&units=m&date={date_str}"
        f"&apiKey={WU_API_KEY}"
    )
    raw = fetch(url)
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data.get("observations", [])
    except:
        return []

def get_metar_history(date_str):
    """
    Исторические METAR с Iowa State Mesonet архива.
    date_str формат: YYYYMMDD
    """
    year  = date_str[:4]
    month = date_str[4:6]
    day   = date_str[6:8]
    url = (
        f"https://mesonet.agron.iastate.edu/api/1/obhistory.json"
        f"?station={METAR_ICAO}&date={year}-{month}-{day}&network=GB__ASOS"
    )
    raw = fetch(url)
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data.get("data", [])
    except:
        return []

def match_by_hour(pws_obs, metar_obs):
    """
    Сопоставляем записи по часу UTC.
    Возвращает список пар (час, pws_temp, metar_temp).
    """
    # PWS: группируем по часу UTC
    pws_by_hour = {}
    for o in pws_obs:
        t = o.get("obsTimeUtc", "")
        if not t:
            continue
        hour = t[:13]  # "2026-04-01T14"
        temp = o.get("metric", {}).get("tempAvg")
        if temp is not None:
            pws_by_hour[hour] = float(temp)

    # METAR: Iowa возвращает список словарей
    metar_by_hour = {}
    for row in metar_obs:
        if not isinstance(row, dict):
            continue
        valid = str(row.get("utc_valid", ""))  # "2026-04-01T14:20Z"
        tmpf  = row.get("tmpf")
        if not valid or tmpf is None:
            continue
        try:
            tmpc = (float(tmpf) - 32) * 5 / 9
            hour = valid[:13]  # "2026-04-01T14"
            # Берём среднее если несколько записей за час
            if hour not in metar_by_hour:
                metar_by_hour[hour] = []
            metar_by_hour[hour].append(round(tmpc, 1))
        except:
            continue
    # Усредняем по часу
    metar_by_hour = {h: round(sum(v)/len(v), 1) for h, v in metar_by_hour.items()}

    # Совмещаем
    pairs = []
    for hour in sorted(pws_by_hour):
        if hour in metar_by_hour:
            pairs.append((hour, pws_by_hour[hour], metar_by_hour[hour]))

    return pairs

def pearson_r(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx  = sum((x - mx) ** 2 for x in xs) ** 0.5
    dy  = sum((y - my) ** 2 for y in ys) ** 0.5
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)

def main():
    print("=" * 55)
    print(f"  ТЕСТ КОРРЕЛЯЦИИ: {PWS_ID} vs {METAR_ICAO}")
    print(f"  Анализ за {DAYS} дней")
    print("=" * 55)

    all_pairs = []
    today = datetime.now(timezone.utc)

    for i in range(1, DAYS + 1):
        day = today - timedelta(days=i)
        date_str = day.strftime("%Y%m%d")
        date_fmt  = day.strftime("%d.%m.%Y")

        print(f"\n  📅 {date_fmt}...")

        pws_obs   = get_pws_history(date_str)
        metar_obs = get_metar_history(date_str)

        print(f"     PWS записей:   {len(pws_obs)}")
        print(f"     METAR записей: {len(metar_obs)}")

        pairs = match_by_hour(pws_obs, metar_obs)
        print(f"     Совпавших пар: {len(pairs)}")

        if pairs:
            for hour, pt, mt in pairs[:3]:
                diff = pt - mt
                print(f"     {hour[11:]}:00  PWS={pt:.1f}°C  METAR={mt:.1f}°C  Δ={diff:+.1f}°C")
            if len(pairs) > 3:
                print(f"     ... ещё {len(pairs)-3} пар")

        all_pairs.extend(pairs)

    print("\n" + "=" * 55)
    print("  ИТОГОВАЯ СТАТИСТИКА")
    print("=" * 55)

    if len(all_pairs) < 5:
        print("  ⚠️  Недостаточно данных для анализа")
        print("  Возможно Iowa Mesonet не имеет данных для EGLC")
        print("  Попробуй запустить скрипт ещё раз или смени аэропорт")
        return

    pws_temps   = [p[1] for p in all_pairs]
    metar_temps = [p[2] for p in all_pairs]
    diffs       = [p[1] - p[2] for p in all_pairs]

    r = pearson_r(pws_temps, metar_temps)
    avg_diff = sum(diffs) / len(diffs)
    max_diff = max(diffs, key=abs)
    rmse = (sum(d**2 for d in diffs) / len(diffs)) ** 0.5

    print(f"  Всего пар данных:    {len(all_pairs)}")
    print(f"  Корреляция Пирсона:  {r:.4f}")
    print(f"  Среднее отклонение:  {avg_diff:+.2f}°C")
    print(f"  Макс. отклонение:    {max_diff:+.2f}°C")
    print(f"  RMSE:                {rmse:.2f}°C")

    print()
    if r is not None:
        if r >= 0.97:
            print("  ✅ ОТЛИЧНАЯ корреляция — PWS можно использовать как опережающий сигнал")
        elif r >= 0.92:
            print("  ✅ ХОРОШАЯ корреляция — PWS полезен, но проверяй смещение")
        elif r >= 0.85:
            print("  ⚠️  СРЕДНЯЯ корреляция — использовать осторожно")
        else:
            print("  ❌ СЛАБАЯ корреляция — PWS не подходит для этой цели")

    bias = avg_diff
    print(f"  Систематическое смещение: PWS {'выше' if bias > 0 else 'ниже'} METAR на {abs(bias):.2f}°C")
    print(f"  (поправка при использовании: METAR ≈ PWS - ({bias:+.2f}))")

if __name__ == "__main__":
    main()
