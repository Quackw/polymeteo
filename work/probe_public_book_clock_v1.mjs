// Bounded public-data experiment. No account, wallet, order or signing client.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

const root = path.resolve(process.argv[2]);
const planRaw = fs.readFileSync(path.join(root, 'plan.json'));
const plan = JSON.parse(planRaw);
const output = path.join(root, process.argv[3] || 'run_1');
if (fs.existsSync(output)) throw Error('output_already_exists');
if (plan.actual_orders_allowed !== false || plan.decision_influence !== false || plan.tokens.length !== 6 ||
    plan.duration_seconds !== 42 || plan.max_http_requests !== 27 || plan.max_ws_bytes !== 2000000 ||
    plan.max_ws_frames !== 3000 || plan.max_http_body_bytes !== 500000 || plan.max_total_http_bytes !== 4000000)
  throw Error('unexpected_probe_policy');
for (const t of plan.tokens) {
  if (!/^\d+$/.test(t.token_id) || !/^0x[0-9a-f]{64}$/.test(t.condition_id) ||
      !/^highest-temperature-in-[a-z-]+-on-september-8-2026$/.test(t.event_slug)) throw Error('invalid_token_scope');
}
if (new Set(plan.tokens.map(t => t.token_id)).size !== 6) throw Error('duplicate_token');
fs.mkdirSync(output, {recursive: true});
const sha = raw => crypto.createHash('sha256').update(raw).digest('hex');
const iso = () => new Date().toISOString();
const started = performance.now();
const journal = path.join(output, 'journal.jsonl');
let sequence = 0, httpRequests = 0, httpBytes = 0, wsBytes = 0, frames = 0;
let socket, heartbeat, timedOut = false, endReason = 'completed_bounded_observation';
const stamp = () => ({at_utc: iso(), elapsed_ms: performance.now()-started});
function record(value) {
  fs.appendFileSync(journal, JSON.stringify({sequence: sequence++, ...stamp(), ...value})+'\n');
}
function stop(reason) {
  timedOut = true; endReason = reason;
  clearInterval(heartbeat);
  if (socket && socket.readyState < 2) socket.close(1000, reason.slice(0, 80));
}
record({kind: 'experiment_started', plan_sha256: sha(planRaw), runtime: process.version,
  code_sha256: sha(fs.readFileSync(new URL(import.meta.url)))});

async function get(url, context) {
  if (++httpRequests > plan.max_http_requests) throw Error('http_request_budget');
  if (performance.now()-started > 60000) throw Error('total_wall_budget');
  const before = stamp();
  let status = null, headers = {}, data = Buffer.alloc(0), error = null;
  try {
    const response = await fetch(url, {method: 'GET', redirect: 'error', signal: AbortSignal.timeout(7000),
      headers: {'User-Agent': 'POLYMETEO-readonly-book-clock-probe/1'}});
    status = response.status;
    for (const name of ['date','age','cf-cache-status','cache-control','content-type'])
      if (response.headers.has(name)) headers[name] = response.headers.get(name);
    const reader = response.body.getReader();
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      httpBytes += chunk.value.byteLength;
      if (data.length + chunk.value.byteLength > plan.max_http_body_bytes || httpBytes > plan.max_total_http_bytes) {
        await reader.cancel(); throw Error('http_body_budget');
      }
      data = Buffer.concat([data, Buffer.from(chunk.value)]);
    }
  } catch (exc) { error = String(exc); }
  const receipt = {kind:'http', ...context, url, request_started_at_utc:before.at_utc,
    request_started_elapsed_ms:before.elapsed_ms, received_at_utc:iso(), http_status:status,
    http_headers:headers, body_bytes:data.length, sha256:sha(data), error};
  fs.writeFileSync(path.join(output, receipt.sha256+'.body'), data);
  record(receipt);
  if (error || status !== 200) throw Error('http_fetch_failed:'+status+':'+error);
  return JSON.parse(data);
}

try {
  // Token inventory comes from an archived forecast; active market status is checked now.
  for (const slug of [...new Set(plan.tokens.map(t => t.event_slug))]) {
    const event = await get('https://gamma-api.polymarket.com/events/slug/'+slug, {role:'gamma', event_slug:slug});
    if (event.slug !== slug || event.closed === true) throw Error('event_not_currently_open');
    for (const token of plan.tokens.filter(t => t.event_slug === slug)) {
      const matches = event.markets.filter(m => m.conditionId === token.condition_id);
      if (matches.length !== 1 || matches[0].closed === true || matches[0].active !== true ||
          matches[0].enableOrderBook !== true || matches[0].acceptingOrders !== true) throw Error('market_not_accepting');
      const tokens = typeof matches[0].clobTokenIds === 'string' ? JSON.parse(matches[0].clobTokenIds) : matches[0].clobTokenIds;
      const sides = typeof matches[0].outcomes === 'string' ? JSON.parse(matches[0].outcomes) : matches[0].outcomes;
      if (tokens[sides.findIndex(s => s.toLowerCase() === 'yes')] !== token.token_id) throw Error('gamma_token_binding');
    }
  }
  const connected = performance.now();
  await new Promise((resolve, reject) => {
    socket = new WebSocket('wss://ws-subscriptions-clob.polymarket.com/ws/market');
    const timer = setTimeout(() => reject(Error('websocket_open_timeout')), 8000);
    socket.addEventListener('open', () => {
      clearTimeout(timer);
      record({kind:'websocket_open', connection_ms:performance.now()-connected});
      const subscription = JSON.stringify({assets_ids:plan.tokens.map(t => t.token_id), type:'market'});
      socket.send(subscription); record({kind:'websocket_sent', payload:subscription});
      heartbeat = setInterval(() => {
        if (socket.readyState === 1) {socket.send('PING'); record({kind:'websocket_sent', payload:'PING'});}
      }, 10000);
      resolve();
    });
    socket.addEventListener('error', () => {clearTimeout(timer); reject(Error('websocket_error')); stop('websocket_error');});
    socket.addEventListener('close', event => {
      record({kind:'websocket_close', code:event.code, reason:event.reason});
      if (!timedOut) stop('unexpected_websocket_close');
    });
    socket.addEventListener('message', event => {
      if (timedOut) return;
      if (typeof event.data !== 'string') {stop('unexpected_binary_frame'); return;}
      const raw = Buffer.from(event.data); wsBytes += raw.length; frames += 1;
      if (wsBytes > plan.max_ws_bytes || frames > plan.max_ws_frames) {stop('websocket_data_budget'); return;}
      record({kind:'websocket_received', sha256:sha(raw), payload:event.data, payload_bytes:raw.length});
    });
  });
  const observing = performance.now();
  for (const offset of plan.http_sample_offsets_seconds) {
    const delay = offset*1000 - (performance.now()-observing);
    if (delay > 0) await new Promise(resolve => setTimeout(resolve, delay));
    if (timedOut) break;
    const results = await Promise.allSettled(plan.tokens.map(t => get('https://clob.polymarket.com/book?token_id='+t.token_id,
      {role:'book', token_id:t.token_id, condition_id:t.condition_id, offset_seconds:offset})));
    for (const result of results) if (result.status === 'rejected') record({kind:'sample_error', error:String(result.reason)});
  }
  const remaining = plan.duration_seconds*1000-(performance.now()-observing);
  if (remaining > 0 && !timedOut) await new Promise(resolve => setTimeout(resolve, remaining));
  stop(endReason);
} catch (error) {
  record({kind:'experiment_error', error:String(error)}); stop('experiment_error');
}
clearInterval(heartbeat);
record({kind:'experiment_finished', reason:endReason, http_requests:httpRequests, http_body_bytes:httpBytes,
  ws_payload_bytes:wsBytes, ws_frames:frames, actual_orders_sent:false, decision_influence:false});
await new Promise(resolve => setTimeout(resolve, 250));
fs.writeFileSync(path.join(output,'receipt.json'), JSON.stringify({reason:endReason, started_at_utc:new Date(Date.now()-(performance.now()-started)).toISOString(),
  ended_at_utc:iso(), wall_seconds:(performance.now()-started)/1000, http_requests:httpRequests, http_body_bytes:httpBytes,
  ws_frames:frames, ws_payload_bytes:wsBytes, plan_sha256:sha(planRaw), code_sha256:sha(fs.readFileSync(new URL(import.meta.url))),
  journal_sha256:sha(fs.readFileSync(journal)), actual_orders_sent:false, decision_influence:false}, null, 2)+'\n');
console.log(fs.readFileSync(path.join(output,'receipt.json'), 'utf8'));
process.exit(endReason === 'completed_bounded_observation' ? 0 : 2);
