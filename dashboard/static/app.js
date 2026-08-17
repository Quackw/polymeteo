const state = {
  data: null,
  map: null,
  markers: [],
  region: 'all',
  queueFocus: true,
  queueSearch: '',
  marketSearch: '',
  marketLevel: 'all',
  selectedStation: null,
  view: 'overview',
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const esc = (value) => String(value ?? '—').replace(/[&<>'"]/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
const num = (value, digits = 1) => value == null || Number.isNaN(Number(value)) ? '—' : Number(value).toFixed(digits);
const temperature = (value, unit = 'C') => value == null ? '—' : `${num(value, 1)}°${unit}`;
const money = (value) => value == null ? '$0.00' : `${Number(value) >= 0 ? '+' : '-'}$${Math.abs(Number(value)).toFixed(2)}`;
const cents = (city) => city.candidate_price_cents || (city.candidate_price != null ? `${num(city.candidate_price * 100, city.candidate_price < .01 ? 1 : 0)}¢` : '—');
const levelLabel = {paper: 'PAPER IDEA', watch: 'WATCH', blocked: 'BLOCKED', quiet: 'QUIET'};

function cleanMode(value) {
  return String(value || 'quiet').replaceAll('_', ' ').replace('EXECUTION PROOF ONLY', 'PAPER IDEA').toUpperCase();
}

function localTime(value) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleTimeString('ru-RU', {hour:'2-digit', minute:'2-digit'});
}

function regionOf(city) {
  const lon = Number(city.lon), lat = Number(city.lat);
  if (lon >= 25 && lon <= 180 && lat > -15) return 'asia';
  if (lon >= -25 && lon < 45 && lat >= 30) return 'europe';
  if (lon < -25) return 'americas';
  return 'other';
}

function showToast(message = 'Данные обновлены') {
  const toast = $('#toast');
  toast.querySelector('span').textContent = message;
  toast.classList.add('show');
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 2200);
}

function switchView(view) {
  state.view = view;
  $$('.view').forEach(node => node.classList.toggle('active', node.id === `view-${view}`));
  $$('[data-view]').forEach(node => node.classList.toggle('active', node.dataset.view === view));
  if (view === 'overview' && state.map) setTimeout(() => state.map.invalidateSize(), 80);
  window.scrollTo({top: 0, behavior: 'smooth'});
}

function initMap() {
  if (!window.L || state.map) return;
  state.map = L.map('map', {zoomControl: true, worldCopyJump: true, minZoom: 2}).setView([29, 28], 2);
  L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; OpenStreetMap &copy; CARTO', maxZoom: 18, subdomains: 'abcd'
  }).addTo(state.map);
}

function markerIcon(level) {
  return L.divIcon({className: '', html: `<div class="city-marker ${level}"></div>`, iconSize: [18,18], iconAnchor: [9,9]});
}

function renderMap() {
  if (!state.data || !state.map) return;
  state.markers.forEach(marker => marker.remove());
  state.markers = [];
  state.data.cities
    .filter(city => city.lat != null && city.lon != null && (state.region === 'all' || regionOf(city) === state.region))
    .forEach(city => {
      const marker = L.marker([city.lat, city.lon], {icon: markerIcon(city.level)}).addTo(state.map);
      marker.bindTooltip(`<strong>${esc(city.city)}</strong><br>${esc(levelLabel[city.level])} · ${esc(cents(city))}`, {className:'city-tooltip', direction:'top', offset:[0,-7]});
      marker.on('click', () => selectCity(city.station, true));
      state.markers.push(marker);
    });
}

function fitMap() {
  if (!state.map || !state.markers.length) return;
  const group = L.featureGroup(state.markers);
  state.map.fitBounds(group.getBounds().pad(.12), {maxZoom: 5});
}

function renderHeader() {
  const {meta, metrics} = state.data;
  $('#syncTime').textContent = `Обновлено ${localTime(meta.generated_at_utc)}`;
  $('#syncAge').textContent = meta.age_minutes == null ? meta.source : `${num(meta.age_minutes, 1)} мин назад`;
  $('#liveLabel').textContent = meta.age_minutes != null && meta.age_minutes > 5 ? 'DATA STALE' : 'LIVE DATA';
  $('.live-dot').classList.toggle('stale', meta.age_minutes != null && meta.age_minutes > 5);
  $('#systemDecision').textContent = meta.decision || 'Paper only';
  $('#metricIdeas').textContent = metrics.paper_ideas;
  $('#metricWatch').textContent = metrics.fast_watch;
  $('#metricProof').textContent = metrics.execution_proof;
  $('#metricOpen').textContent = metrics.open_paper;
  $('#moneyLock strong').textContent = meta.money_status;
  $('#cityCount').textContent = meta.city_count;
  $('#cityCoverage').textContent = `${meta.city_count} ГОРОДОВ`;
}

function queueRows() {
  const query = state.queueSearch.toLowerCase().trim();
  return state.data.action_queue.filter(city => {
    const focused = !state.queueFocus || city.level === 'paper' || (city.level === 'watch' && city.candidate_price != null && city.candidate_price <= .10);
    const matches = !query || `${city.city} ${city.station} ${city.candidate_bucket}`.toLowerCase().includes(query);
    return focused && matches;
  });
}

function renderQueue() {
  const rows = queueRows();
  $('#queueCount').textContent = rows.length;
  $('#actionQueue').innerHTML = rows.length ? rows.slice(0, 20).map((city, index) => `
    <article class="queue-item ${esc(city.level)}" data-station="${esc(city.station)}">
      <div class="queue-rank">${String(index + 1).padStart(2,'0')}</div>
      <div class="queue-main">
        <div class="queue-title"><strong>${esc(city.city)}</strong><span class="status-tag ${esc(city.level)}">${esc(levelLabel[city.level])}</span></div>
        <div class="queue-meta"><span>${esc(city.side)}</span><span>${esc(city.candidate_bucket ?? '—')}°${esc(city.unit)}</span><span>${esc(city.station)}</span></div>
      </div>
      <div class="queue-price"><strong>${esc(cents(city))}</strong><small>исп. ask</small></div>
    </article>`).join('') : '<div class="empty-state">По выбранным условиям активных городов нет.</div>';
  $$('#actionQueue [data-station]').forEach(node => node.addEventListener('click', () => selectCity(node.dataset.station, true)));
}

function visibleCities(limit = null) {
  const query = state.marketSearch.toLowerCase().trim();
  const rows = state.data.cities.filter(city => {
    const level = state.marketLevel === 'all' || city.level === state.marketLevel;
    const search = !query || `${city.city} ${city.station} ${city.candidate_bucket} ${city.verdict}`.toLowerCase().includes(query);
    return level && search;
  }).sort((a,b) => {
    const order = {paper:0, watch:1, blocked:2, quiet:3};
    return (order[a.level] - order[b.level]) || (a.rank - b.rank) || a.city.localeCompare(b.city);
  });
  return limit ? rows.slice(0, limit) : rows;
}

function renderTape() {
  const rows = visibleCities(12);
  $('#visibleCount').textContent = rows.length;
  $('#marketRows').innerHTML = rows.map(city => `
    <tr data-station="${esc(city.station)}">
      <td><strong>${esc(city.city)}</strong><small>${esc(city.station)} · ${esc(city.date)}</small></td>
      <td><span class="status-tag ${esc(city.level)}">${esc(levelLabel[city.level])}</span></td>
      <td>${esc(temperature(city.observed, city.unit))}</td><td>${esc(temperature(city.forecast, city.unit))}</td>
      <td><strong>${esc(city.candidate_bucket ?? '—')}°${esc(city.unit)}</strong><small>${esc(city.side)}</small></td>
      <td class="price-cell">${esc(cents(city))}</td>
      <td><strong>${esc(city.source_grade || city.source_status || '—')}</strong><small>${esc(city.alignment || '—')}</small></td>
      <td>${city.observed_age_min == null ? '—' : `${esc(num(city.observed_age_min,1))}м`}</td>
      <td><button class="row-action" title="Открыть детали"><i data-lucide="chevron-right"></i></button></td>
    </tr>`).join('');
  $$('#marketRows [data-station]').forEach(node => node.addEventListener('click', () => selectCity(node.dataset.station, true)));
}

function renderMarketCards() {
  const rows = visibleCities();
  $('#marketResultCount').textContent = `${rows.length} рынков`;
  $('#marketCards').innerHTML = rows.map(city => `
    <article class="market-card ${city.station === state.selectedStation ? 'selected' : ''}" data-station="${esc(city.station)}">
      <div class="market-name"><strong>${esc(city.city)}</strong><small>${esc(city.station)} · ${esc(city.date)}</small></div>
      <div><span class="status-tag ${esc(city.level)}">${esc(levelLabel[city.level])}</span></div>
      <div class="market-stat"><span>Факт</span><strong>${esc(temperature(city.observed, city.unit))}</strong></div>
      <div class="market-stat"><span>Прогноз</span><strong>${esc(temperature(city.forecast, city.unit))}</strong></div>
      <div class="market-stat price"><span>${esc(city.side)}</span><strong>${esc(cents(city))}</strong></div>
      <i data-lucide="chevron-right"></i>
    </article>`).join('');
  $$('#marketCards [data-station]').forEach(node => node.addEventListener('click', () => selectCity(node.dataset.station, false)));
}

function selectCity(station, switchToMarkets = false) {
  state.selectedStation = station;
  renderMarketCards();
  renderInspector();
  $('#cityInspector').classList.add('open');
  if (switchToMarkets) switchView('markets');
}

function renderInspector() {
  const city = state.data.cities.find(row => row.station === state.selectedStation);
  if (!city) {
    $('#cityInspector').innerHTML = '<div class="inspector-empty">Выберите город, чтобы увидеть доказательства.</div>';
    return;
  }
  const spread = city.forecast != null && city.observed != null ? city.forecast - city.observed : null;
  $('#cityInspector').innerHTML = `
    <div class="inspector-header">
      <div class="inspector-header-top"><div><span class="status-tag ${esc(city.level)}">${esc(levelLabel[city.level])}</span><h2>${esc(city.city)}</h2><p>${esc(city.station)} · ${esc(city.date)} · ${esc(city.timezone || '')}</p></div><div class="inspector-price"><strong>${esc(cents(city))}</strong><small>исп. ask</small></div><button class="inspector-close" title="Закрыть детали" aria-label="Закрыть детали"><i data-lucide="x"></i></button></div>
    </div>
    <div class="inspector-section"><h3>Погодный разрыв</h3><div class="temp-comparison"><div><span>Факт max</span><strong>${esc(temperature(city.observed, city.unit))}</strong></div><div><span>Прогноз</span><strong>${esc(temperature(city.forecast, city.unit))}</strong></div><div><span>Осталось</span><strong>${esc(spread == null ? '—' : `${spread >= 0 ? '+' : ''}${num(spread,1)}°${city.unit}`)}</strong></div></div></div>
    <div class="inspector-section"><h3>Контракт</h3><div class="evidence-list"><div class="evidence-row"><span>Действие</span><strong>${esc(city.side)}</strong></div><div class="evidence-row"><span>Корзина</span><strong>${esc(city.candidate_bucket ?? '—')}°${esc(city.unit)}</strong></div><div class="evidence-row"><span>Execution proof</span><strong>${esc(city.execution_proof || 'нет')}</strong></div><div class="evidence-row"><span>Возраст котировки</span><strong>${city.quote_age_min == null ? '—' : `${esc(num(city.quote_age_min,1))} мин`}</strong></div></div></div>
    <div class="inspector-section"><h3>Качество погоды</h3><div class="evidence-list"><div class="evidence-row"><span>Источник</span><strong>${esc(city.source_status || '—')} · ${esc(city.source_grade || '—')}</strong></div><div class="evidence-row"><span>Согласование</span><strong>${esc(city.alignment || '—')}</strong></div><div class="evidence-row"><span>Фаза дня</span><strong>${esc(cleanMode(city.weather_core))}</strong></div><div class="evidence-row"><span>Возраст факта</span><strong>${city.observed_age_min == null ? '—' : `${esc(num(city.observed_age_min,1))} мин`}</strong></div></div></div>
    <div class="inspector-section"><h3>Почему здесь</h3><p class="reason-copy">${esc(city.reason || 'Нет активного объяснения.')}</p>${city.blockers ? `<p class="reason-copy" style="margin-top:9px;color:var(--amber)">Оговорки: ${esc(city.blockers)}</p>` : ''}</div>
    ${city.event_url ? `<a class="external-link" href="${esc(city.event_url)}" target="_blank" rel="noreferrer">Открыть рынок <i data-lucide="external-link"></i></a>` : ''}`;
  const close = $('#cityInspector .inspector-close');
  if (close) close.addEventListener('click', () => $('#cityInspector').classList.remove('open'));
  if (window.lucide) lucide.createIcons();
}

function renderStrategy() {
  const ledger = state.data.strategy_ledger || {summary:{},strategies:{},overlaps:[]};
  const ledgerSummary = ledger.summary || {};
  $('#ledgerCount').textContent = `${ledgerSummary.paper_trade_groups || 0} позиций · ${ledgerSummary.unique_market_exposures || 0} рынков`;
  $('#ledgerOverlap').textContent = `${ledgerSummary.overlapping_market_exposures || 0} пересечений`;
  $('#ledgerRows').innerHTML = Object.entries(ledger.strategies || {}).length ? Object.entries(ledger.strategies).map(([name, item]) => `
    <div class="strategy-row"><div><strong>${esc(cleanMode(name))}</strong><span>${esc(item.unique_exposures || 0)} уникальных экспозиций · ${esc(item.tp25_hits || 0)} TP25</span></div><span>${esc(item.paper_trade_groups || 0)} paper</span><strong class="${Number(item.latest_policy_pnl_usd) >= 0 ? 'positive' : 'negative'}">${money(item.latest_policy_pnl_usd)}</strong></div>`).join('') : '<div class="empty-state">Ledger ожидает первый цикл.</div>';

  const trajectory = state.data.trajectory || {summary:{},rows:[]};
  const summary = trajectory.summary || {};
  const cases = Number(summary.cases || 0), required = 20;
  $('#strategyReadiness').textContent = `${cases} / ${required} случаев`;
  $('#trajectoryPnl').textContent = money(summary.policy_pnl_usd_on_1_each);
  $('#trajectoryPnl').style.color = Number(summary.policy_pnl_usd_on_1_each || 0) >= 0 ? 'var(--green)' : 'var(--red)';
  $('#trajectoryProgress').style.width = `${Math.min(100, required ? cases / required * 100 : 0)}%`;
  $('#trajectoryStatus').textContent = `${summary.tp25_depth_proven || 0} TP25 · нужно ещё ${Math.max(0, required - cases)} случаев`;
  $('#trajectoryCases').innerHTML = trajectory.rows.length ? trajectory.rows.map(item => {
    const pnl = item.tp25_hit ? item.tp25_pnl : item.latest_pnl;
    return `<article class="case-item"><div><strong>${esc(item.city)} · ${esc(item.bucket)}° YES</strong><small>${esc(item.station)} · ${esc(localTime(item.entry_local_time))} local · ${esc(cleanMode(item.price_band))}</small></div><div class="case-stat"><span>Вход</span><strong>${item.entry == null ? '—' : `${num(item.entry*100,1)}¢`}</strong></div><div class="case-stat"><span>Модели</span><strong>${esc(item.models ?? '—')}</strong></div><div class="case-stat pnl"><span>${item.tp25_hit ? 'TP25' : 'Mark'}</span><strong class="${Number(pnl) < 0 ? 'negative' : ''}">${money(pnl)}</strong></div></article>`;
  }).join('') : '<div class="empty-state">Когорта только начала собираться.</div>';
  $('#strategyRows').innerHTML = state.data.strategies.length ? state.data.strategies.map(item => `
    <div class="strategy-row"><div><strong>${esc(cleanMode(item.strategy))}</strong><span>${esc(item.note || '')}</span></div><span>${esc(item.total ?? 0)} случаев</span><strong class="${Number(item.paper_pnl_per_1usd_sum) >= 0 ? 'positive' : ''}">${money(item.paper_pnl_per_1usd_sum)}</strong></div>`).join('') : '<div class="empty-state">Нет данных scorecard.</div>';

  const ladder = state.data.three_bucket_ladder || {summary:{},rows:[]};
  const ladderSummary = ladder.summary || {};
  $('#ladderCount').textContent = `${ladderSummary.cases || 0} сегодня · ${ladderSummary.all_dates_cases || 0} всего`;
  $('#ladderPnl').textContent = money(ladderSummary.policy_pnl_usd);
  $('#ladderPnl').classList.toggle('negative', Number(ladderSummary.policy_pnl_usd || 0) < 0);
  $('#ladderRows').innerHTML = ladder.rows.length ? ladder.rows.map(item => {
    const pnl = item.settlement_status === 'SETTLED' ? item.settlement_pnl : item.latest_pnl;
    const asks = (item.asks || []).map(value => value == null ? '—' : `${num(value * 100,1)}¢`).join(' / ');
    return `<article class="arbiter-row"><div><strong>${esc(item.city)}</strong><small>${esc(item.station)} · ${esc(localTime(item.entry_local_time))} local</small></div><strong>${esc((item.buckets || []).join('/'))}</strong><strong>${esc(asks)}</strong><strong class="${Number(pnl) >= 0 ? 'positive' : 'negative'}">${money(pnl)}</strong><span class="arbiter-status ${item.portfolio_tp25_hit ? 'closed' : ''}">${esc(cleanMode(item.status))}</span></article>`;
  }).join('') : '<div class="empty-state">Пока нет одновременно исполнимой лестницы.</div>';

  const arbiter = state.data.arbiter || {summary:{},rows:[]};
  const arbiterSummary = arbiter.summary || {};
  const causal = (arbiter.rows || []).filter(item => item.permission === 'SHADOW_PAPER_ONLY');
  $('#arbiterCount').textContent = `${arbiterSummary.causal_signals || causal.length} причинных · ${arbiterSummary.replay_only_signals || 0} replay`;
  $('#arbiterPnl').textContent = money(arbiterSummary.causal_paper_realized_pnl_usd);
  $('#arbiterPnl').classList.toggle('negative', Number(arbiterSummary.causal_paper_realized_pnl_usd || 0) < 0);
  $('#arbiterRows').innerHTML = causal.length ? causal.map(item => {
    const entry = item.entry ?? item.pair_unit_cost;
    const pnl = item.realized_pnl ?? item.latest_pnl;
    return `<article class="arbiter-row"><div><strong>${esc(item.city)}</strong><small>${esc(cleanMode(item.mode))} · ${esc(item.station)}</small></div><strong>${esc(item.target)}°</strong><strong>${entry == null ? '—' : `${num(entry * 100, 1)}¢`}</strong><strong class="${Number(pnl) >= 0 ? 'positive' : 'negative'}">${money(pnl)}</strong><span class="arbiter-status ${item.status === 'paper_tp_closed' ? 'closed' : ''}">${esc(cleanMode(item.status))}</span></article>`;
  }).join('') : '<div class="empty-state">Причинных paper-сценариев пока нет.</div>';
}

function systemCard(icon, title, value, unit, description, warn = false) {
  return `<article class="system-card"><div class="system-card-head"><div><i data-lucide="${icon}"></i><strong>${esc(title)}</strong></div><span class="health-dot ${warn ? 'warn' : ''}"></span></div><div class="system-card-value">${esc(value)} <small>${esc(unit)}</small></div><p>${esc(description)}</p></article>`;
}

function renderSystem() {
  const system = state.data.system || {}, metrics = state.data.metrics || {};
  const hot = system.hot_loop || {}, live = system.live_loop || {}, guard = system.weather_protection || {};
  $('#systemGrid').innerHTML = [
    systemCard('radar', 'Hot city loop', hot.status || 'unknown', '', `${hot.cycles_completed || 0} циклов · возраст ${hot.age_minutes ?? '—'} мин`, hot.status !== 'ok'),
    systemCard('radio-tower', 'Live observer', live.status || 'unknown', '', `${live.cycles_completed || 0} циклов · возраст ${live.age_minutes ?? '—'} мин`, live.status !== 'running'),
    systemCard('shield-check', 'Weather protection', guard.guard_status || 'unknown', '', `${guard.trusted_count || 0} доверенных из ${guard.canonical_count || 0} станций`, guard.guard_status !== 'ok'),
    systemCard('book-open-check', 'Execution proof', metrics.execution_proof || 0, 'снимков', 'Ask, bid и глубина сохранены до оценки движения.'),
    systemCard('clock-3', 'Открытые paper', metrics.open_paper || 0, 'исходов', 'Открытые случаи не считаются прибылью до честного closeout.'),
    systemCard('lock-keyhole', 'Real money', system.money_allowed ? 'ON' : 'OFF', '', system.money_allowed ? 'Требуется ручное подтверждение.' : 'Автоматическая торговля заблокирована.', !system.money_allowed),
  ].join('');
  $('#nextAction').textContent = system.next_action || 'Продолжать собирать независимые исполнимые случаи.';
}

function renderAll() {
  renderHeader(); renderMap(); renderQueue(); renderTape(); renderMarketCards(); renderInspector(); renderStrategy(); renderSystem();
  if (window.lucide) lucide.createIcons();
}

async function loadData(showSuccess = false) {
  const button = $('#refreshButton');
  button.classList.add('loading');
  try {
    const response = await fetch('/api/dashboard', {cache:'no-store'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    if (payload.error) throw new Error(payload.error);
    state.data = payload;
    if (!state.selectedStation) state.selectedStation = payload.action_queue[0]?.station || payload.cities[0]?.station;
    renderAll();
    if (showSuccess) showToast();
  } catch (error) {
    $('#liveLabel').textContent = 'NO DATA';
    $('.live-dot').classList.add('stale');
    showToast(`Ошибка данных: ${error.message}`);
  } finally {
    button.classList.remove('loading');
  }
}

function bindEvents() {
  $$('[data-view]').forEach(node => node.addEventListener('click', () => switchView(node.dataset.view)));
  $('#refreshButton').addEventListener('click', () => loadData(true));
  $('#systemRefresh').addEventListener('click', () => loadData(true));
  $('#fitMap').addEventListener('click', fitMap);
  $('#themeButton').addEventListener('click', () => document.body.classList.toggle('light-mode'));
  $('#queueSearch').addEventListener('input', event => { state.queueSearch = event.target.value; renderQueue(); });
  $('#paperOnlyButton').addEventListener('click', event => { state.queueFocus = !state.queueFocus; event.currentTarget.classList.toggle('active', state.queueFocus); renderQueue(); });
  $('#marketSearch').addEventListener('input', event => { state.marketSearch = event.target.value; renderMarketCards(); });
  $$('#regionFilter button').forEach(node => node.addEventListener('click', () => { $$('#regionFilter button').forEach(item => item.classList.remove('active')); node.classList.add('active'); state.region = node.dataset.region; renderMap(); fitMap(); }));
  $$('#marketLevelFilter button').forEach(node => node.addEventListener('click', () => { $$('#marketLevelFilter button').forEach(item => item.classList.remove('active')); node.classList.add('active'); state.marketLevel = node.dataset.level; renderMarketCards(); }));
  document.addEventListener('keydown', event => { if (event.key === 'Escape') $('#cityInspector').classList.remove('open'); });
}

document.addEventListener('DOMContentLoaded', () => {
  initMap(); bindEvents(); loadData();
  setInterval(() => loadData(false), 30000);
  if (window.lucide) lucide.createIcons();
});
