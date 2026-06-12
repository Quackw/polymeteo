from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable

from forecast.project_weather import compute_spread


def get_dashboard_html(
    *,
    state: dict[str, Any],
    station: str,
    alert_thresholds: list[float],
    web_port: int,
    get_best_temp: Callable[[dict[str, Any]], tuple[Any, Any]],
    get_outcome: Callable[[Any], str],
    parse_taf_tx: Callable[[str], dict[str, Any]],
) -> str:
    d = state["last_metar_data"]
    history = state["temp_history"]
    day_max = state["day_max"]
    outcome = get_outcome(day_max)
    taf = parse_taf_tx(state["last_taf_raw"]) if state["last_taf_raw"] else {}
    tx = taf.get("tx", "—")

    if d:
        temp, precise = get_best_temp(d)
        temp_str = f"{temp:.1f}"
        td_str = str(d["dewpoint_c"]) if d["dewpoint_c"] is not None else "—"
        spread = compute_spread(
            d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"],
            d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"],
        )
        spread = spread if spread is not None else "—"
        wind_str = f"{d['wind_dir']}° {d['wind_kt']}kt" if d["wind_kt"] else "штиль"
        sky_str = " ".join(d["sky"]) if d["sky"] else ("CAVOK" if d["cavok"] else "—")
        ph_str = " ".join(d["phenomena"]) if d["phenomena"] else "нет"
        metar_str = d["raw"]
        time_str = d["time_utc"] or "—"
        precision_label = "✅ RMK (точная)" if precise else "⚠️ округлённая"
    else:
        temp_str = "—"
        td_str = "—"
        spread = "—"
        wind_str = "—"
        sky_str = "—"
        ph_str = "—"
        metar_str = "Загрузка..."
        time_str = "—"
        precision_label = "—"

    hist_labels = json.dumps([h[0] for h in history[-24:]])
    hist_values = json.dumps([h[1] for h in history[-24:]])

    nearest = min(alert_thresholds, key=lambda x: abs(float(temp_str.replace("—", "0")) - x)) if temp_str != "—" else 24.5
    dist_to_05 = abs(float(temp_str.replace("—", "0")) - nearest) if temp_str != "—" else "—"

    now_local = datetime.now().strftime("%d.%m.%Y %H:%M:%S")

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="refresh" content="60">
<title>PolymeteoX — LLBG Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700;900&display=swap');
  *{{margin:0;padding:0;box-sizing:border-box}}
  body{{font-family:'Inter',sans-serif;background:#0a0f1e;color:#e8eaf6;min-height:100vh}}
  .header{{background:linear-gradient(135deg,#1a1f3e,#0d1117);padding:20px 30px;border-bottom:1px solid #1e2a4a;display:flex;justify-content:space-between;align-items:center}}
  .header h1{{font-size:1.4rem;font-weight:700;background:linear-gradient(90deg,#60a5fa,#a78bfa);-webkit-background-clip:text;-webkit-text-fill-color:transparent}}
  .header .meta{{font-size:0.75rem;color:#64748b}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px;padding:24px;max-width:1400px;margin:0 auto}}
  .card{{background:linear-gradient(135deg,#111827,#1a2035);border:1px solid #1e2d4a;border-radius:16px;padding:24px;position:relative;overflow:hidden}}
  .card::before{{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,#3b82f6,#8b5cf6,#06b6d4)}}
  .card h2{{font-size:0.7rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:2px;margin-bottom:16px}}
  .big-temp{{font-size:5rem;font-weight:900;background:linear-gradient(135deg,#60a5fa,#a78bfa);-webkit-background-clip:text;-webkit-text-fill-color:transparent;line-height:1}}
  .big-temp .unit{{font-size:1.8rem;font-weight:400}}
  .outcome-badge{{display:inline-block;padding:10px 28px;border-radius:50px;font-size:1.8rem;font-weight:900;margin-top:12px}}
  .outcome-badge.active{{background:linear-gradient(135deg,#059669,#10b981);color:white;box-shadow:0 0 30px rgba(16,185,129,0.4)}}
  .stat-row{{display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid #1e2d4a}}
  .stat-row:last-child{{border-bottom:none}}
  .stat-label{{color:#64748b;font-size:0.85rem}}
  .stat-value{{font-weight:600;font-size:0.95rem}}
  .alert-box{{background:linear-gradient(135deg,#1f0a0a,#2d1515);border:1px solid #dc2626;border-radius:10px;padding:14px;margin-top:10px;font-size:0.85rem}}
  .safe-box{{background:linear-gradient(135deg,#0a1f0a,#0f2d0f);border:1px solid #16a34a;border-radius:10px;padding:14px;margin-top:10px;font-size:0.85rem;color:#4ade80}}
  .metar-code{{font-family:monospace;font-size:0.75rem;color:#94a3b8;background:#0a0f1e;padding:12px;border-radius:8px;word-break:break-all;margin-top:8px}}
  .chart-container{{position:relative;height:200px}}
  .footer{{text-align:center;padding:16px;color:#374151;font-size:0.75rem;border-top:1px solid #1e2d4a}}
  .pulse{{animation:pulse 2s infinite}}
  @keyframes pulse{{0%,100%{{opacity:1}}50%{{opacity:0.5}}}}
  .live-dot{{display:inline-block;width:8px;height:8px;background:#10b981;border-radius:50%;margin-right:6px;animation:pulse 1.5s infinite}}
  .border-warn{{border-color:#f59e0b!important}}
  .border-ok{{border-color:#10b981!important}}
</style>
</head>
<body>
<div class="header">
  <div>
    <h1>🛫 PolymeteoX Dashboard — LLBG</h1>
    <div class="meta">Tel Aviv Ben Gurion | Polymarket: Highest Temp April 2, 2026 | Источник: NOAA</div>
  </div>
  <div class="meta"><span class="live-dot"></span>Обновление: {now_local} | refresh каждые 60с</div>
</div>

<div class="grid">

  <div class="card">
    <h2>🌡 Текущая температура</h2>
    <div class="big-temp">{temp_str}<span class="unit">°C</span></div>
    <div style="color:#64748b;font-size:0.8rem;margin-top:4px">{temp_str and float(temp_str)*9/5+32:.1f}°F | {time_str} | {precision_label}</div>
    <div style="margin-top:16px">
      <div class="stat-row"><span class="stat-label">Точка росы (Td)</span><span class="stat-value">{td_str}°C</span></div>
      <div class="stat-row"><span class="stat-label">Спред ΔT</span><span class="stat-value">{spread}°C</span></div>
      <div class="stat-row"><span class="stat-label">QNH</span><span class="stat-value">{d["qnh_hpa"] if d else "—"} hPa</span></div>
      <div class="stat-row"><span class="stat-label">Ветер</span><span class="stat-value">{wind_str}</span></div>
      <div class="stat-row"><span class="stat-label">Облачность</span><span class="stat-value">{sky_str}</span></div>
      <div class="stat-row"><span class="stat-label">Явления</span><span class="stat-value">{ph_str}</span></div>
    </div>
  </div>

  <div class="card">
    <h2>🎯 Polymarket — Активный исход</h2>
    <div style="text-align:center;padding:20px 0">
      <div class="outcome-badge active">{outcome}</div>
    </div>
    <div class="stat-row"><span class="stat-label">📈 Дневной MAX</span><span class="stat-value" style="color:#60a5fa;font-size:1.2rem">{f"{day_max:.1f}°C" if day_max else "—"}</span></div>
    <div class="stat-row"><span class="stat-label">📋 TAF прогноз TX</span><span class="stat-value">{tx}°C</span></div>
    <div class="stat-row"><span class="stat-label">📏 До границы .5</span><span class="stat-value">{f"{dist_to_05:.2f}°C ({nearest:.1f})" if isinstance(dist_to_05, float) else "—"}</span></div>
    {"<div class='alert-box'>⚠️ ВНИМАНИЕ: T близко к границе .5°C!<br>Возможна смена исхода!</div>" if isinstance(dist_to_05, float) and dist_to_05 < 0.4 else "<div class='safe-box'>✅ Безопасная зона — вдали от границ .5</div>"}
  </div>

  <div class="card" style="grid-column: span 2">
    <h2>📈 График температуры (последние наблюдения)</h2>
    <div class="chart-container">
      <canvas id="tempChart"></canvas>
    </div>
  </div>

  <div class="card">
    <h2>⚙️ PRO PIPELINE v3.0</h2>
    <div class="stat-row">
      <span class="stat-label">А. Термодинамика</span>
      <span class="stat-value">{"🔥 Сухой" if isinstance(spread, (int,float)) and spread >= 15 else ("⚡ Умеренный" if isinstance(spread, (int,float)) and spread >= 8 else "💧 Влажный")}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">В. Осадки</span>
      <span class="stat-value">{"⚠️ "+ph_str if ph_str != "нет" else "✅ Сухо"}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">Г. Инсоляция</span>
      <span class="stat-value">{"✅ CAVOK" if (d and d["cavok"]) else ("⚠️ Облачно" if any(x in sky_str for x in ["BKN","OVC"]) else "🌤 Переменно")}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">Д. Риск .5</span>
      <span class="stat-value">{"🚨 ВЫСОКИЙ" if isinstance(dist_to_05, float) and dist_to_05 < 0.4 else "✅ Низкий"}</span>
    </div>
  </div>

  <div class="card">
    <h2>📡 Сырые данные METAR</h2>
    <div class="metar-code">{metar_str}</div>
    <div style="margin-top:12px;font-size:0.75rem;color:#64748b">
      Источник: NOAA / NWS | Станция: {station}<br>
      🔗 weather.gov/wrh/timeseries?site={station}
    </div>
  </div>

</div>

<div class="footer">
  PolymeteoX Bot — Polymarket Weather Trader Tool | Команды в Telegram: /status /analysis /history
</div>

<script>
const labels = {hist_labels};
const values = {hist_values};

const ctx = document.getElementById('tempChart').getContext('2d');
new Chart(ctx, {{
  type: 'line',
  data: {{
    labels: labels,
    datasets: [{{
      label: 'T °C (LLBG)',
      data: values,
      borderColor: 'rgb(96, 165, 250)',
      backgroundColor: 'rgba(96, 165, 250, 0.1)',
      borderWidth: 2,
      pointRadius: 3,
      pointBackgroundColor: 'rgb(96, 165, 250)',
      tension: 0.4,
      fill: true,
    }}]
  }},
  options: {{
    responsive: true,
    maintainAspectRatio: false,
    plugins: {{
      legend: {{ labels: {{ color: '#94a3b8' }} }},
    }},
    scales: {{
      x: {{ ticks: {{ color: '#64748b', maxTicksLimit: 8 }}, grid: {{ color: '#1e2d4a' }} }},
      y: {{ ticks: {{ color: '#64748b' }}, grid: {{ color: '#1e2d4a' }} }}
    }}
  }}
}});
</script>
</body>
</html>"""
