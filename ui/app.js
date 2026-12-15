// IntraDay Edge — single-page UI. No build step: plain ES modules + lightweight-charts.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const inr2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const rs = (v) => (v < 0 ? '−₹' : '₹') + inr.format(Math.abs(v || 0));
const rsSigned = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + '₹' + inr.format(Math.abs(v || 0));
const px = (v) => (v == null ? '—' : inr2.format(v));
const fx = (v, d = 2) => (v == null || Number.isNaN(v) ? '—' : Number(v).toFixed(d));
const rr = (v) => (v == null ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(2) + 'R');
const pct = (v, d = 1) => (v == null ? '—' : Number(v).toFixed(d) + '%');
const cls = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : '');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const tm = (iso) => (iso ? iso.slice(11, 16) : '—');
const STRAT = { ORB_BREAKOUT_CLOSE: 'ORB Breakout', ORB_RETEST: 'ORB Retest', VWAP_PULLBACK: 'VWAP Pullback' };
const stratChip = (s) => `<span class="chip s-${s}">${STRAT[s] || s}</span>`;
const dirChip = (d) => `<span class="chip ${d > 0 ? 'long' : 'short'}">${d > 0 ? '▲ LONG' : '▼ SHORT'}</span>`;

const I = {
  home: '<path d="M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6h-6v6H4a1 1 0 01-1-1z"/>',
  radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12l6-6"/>',
  chart: '<path d="M4 19V5M4 19h16"/><path d="M8 15v-4M12 15V8M16 15v-6"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/>',
  book: '<path d="M4 5a2 2 0 012-2h13v16H6a2 2 0 00-2 2z"/><path d="M4 19V5"/>',
  flask: '<path d="M9 3h6M10 3v6L4 19a1 1 0 00.9 1.5h14.2A1 1 0 0020 19l-6-10V3"/><path d="M7 14h10"/>',
  pulse: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  check: '<path d="M9 11l3 3 8-8"/><path d="M20 12v7a2 2 0 01-2 2H6a2 2 0 01-2-2V5a2 2 0 012-2h9"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>',
  play: '<path d="M6 4l14 8-14 8z"/>',
  pause: '<path d="M7 4h3v16H7zM14 4h3v16h-3z"/>',
  x: '<path d="M6 6l12 12M18 6L6 18"/>',
  dl: '<path d="M12 3v12M6 11l6 6 6-6M4 21h16"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/>',
  power: '<path d="M12 3v9"/><path d="M6.3 6.3a8 8 0 1011.4 0"/>',
  wifi: '<path d="M5 12.5a10 10 0 0114 0M8.5 16a5 5 0 017 0M2 9a15 15 0 0120 0"/><circle cx="12" cy="19.5" r="1"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13L22 12v6a2 2 0 01-2 2H4a2 2 0 01-2-2v-6z"/>',
};
const icon = (n, extra = '') => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${I[n]}</svg>`;

const ROUTES = [
  { id: 'dashboard', title: 'Command Center', icon: 'home', group: 'Trade' },
  { id: 'scanner', title: 'Scanner', icon: 'radar', group: 'Trade' },
  { id: 'charts', title: 'Charts', icon: 'chart', group: 'Trade' },
  { id: 'positions', title: 'Positions', icon: 'layers', group: 'Trade' },
  { id: 'journal', title: 'Journal & Analytics', icon: 'book', group: 'Review' },
  { id: 'health', title: 'Strategy Health', icon: 'pulse', group: 'Review' },
  { id: 'research', title: 'Research Lab', icon: 'flask', group: 'Research' },
  { id: 'premarket', title: 'Pre-Market Checklist', icon: 'check', group: 'Operate' },
  { id: 'data', title: 'Market Data', icon: 'wifi', group: 'Operate' },
  { id: 'settings', title: 'Strategy & Risk', icon: 'sliders', group: 'Operate' },
  { id: 'logs', title: 'Logs & Diagnostics', icon: 'list', group: 'Operate' },
  { id: 'live', title: 'Go Live (P7)', icon: 'lock', group: 'Operate' },
];

// ------------------------------------------------------------------ infra
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch (e) {}
    throw new Error(msg);
  }
  const ct = r.headers.get('content-type') || '';
  return ct.includes('json') ? r.json() : r.text();
}
function toast(msg, kind = 'info') {
  const el = document.createElement('div');
  el.className = `toast ${kind}`;
  el.innerHTML = `<span class="feed-ic ${kind === 'error' ? 'critical' : kind}">${kind === 'error' ? '!' : kind === 'success' ? '✓' : 'i'}</span><div>${esc(msg)}</div>`;
  $('#toasts').appendChild(el);
  setTimeout(() => { el.style.transition = 'opacity .3s'; el.style.opacity = 0; setTimeout(() => el.remove(), 300); }, 4200);
}
async function cmd(c, args = {}, okMsg) {
  try { const r = await api('/api/command', { method: 'POST', body: { cmd: c, args } }); if (okMsg) toast(okMsg, 'success'); return r; }
  catch (e) { toast(e.message, 'error'); throw e; }
}
function modal(html, onMount) {
  const o = document.createElement('div');
  o.className = 'overlay';
  o.innerHTML = `<div class="modal">${html}</div>`;
  o.addEventListener('mousedown', (e) => { if (e.target === o) o.remove(); });
  document.body.appendChild(o);
  const close = () => o.remove();
  onMount && onMount(o, close);
  return close;
}

// ------------------------------------------------------------------ state
const S = { state: {}, route: 'dashboard', prevPnl: null, chartSym: 'RELIANCE', ledger: null, theme: localStorage.theme || 'dark',
  scanFilter: 'all', expanded: new Set(), research: { tab: 'register' } };
document.documentElement.dataset.theme = S.theme;

function connect() {
  const es = new EventSource('/api/stream');
  es.onmessage = (e) => { S.state = JSON.parse(e.data); onState(); };
  es.onerror = () => { if (S.quit) return es.close(); S.state = { ...S.state, engine_up: false, _disconnected: true }; renderChrome(); };
}

function onState() {
  renderChrome();
  const ae = document.activeElement;
  if (ae && (ae.id === 'spd' || (ae.tagName === 'INPUT' && S.route !== 'dashboard'))) return;
  $('#view').classList.add('live');
  const live = { dashboard: renderDashboard, scanner: renderScanner, positions: renderPositions, premarket: renderPremarket };
  if (live[S.route]) live[S.route](true);
  if (S.route === 'charts') updateChart();
  if (S.route === 'data') updateDataLive();
}

// ------------------------------------------------------------------ chrome
function renderNav() {
  let html = '', g = '';
  for (const r of ROUTES) {
    if (r.group !== g) { html += `<div class="nav-label">${r.group}</div>`; g = r.group; }
    html += `<a href="#${r.id}" data-id="${r.id}" class="${S.route === r.id ? 'active' : ''}">${icon(r.icon)}<span>${r.title}</span>${r.id === 'positions' ? '<span class="badge" id="posBadge" style="display:none"></span>' : ''}</a>`;
  }
  $('#nav').innerHTML = html;
}
function renderChrome() {
  const s = S.state;
  const up = s.engine_up;
  const feed = $('#feedPill');
  if (!up) { feed.className = 'pill bad'; feed.innerHTML = '<span class="dot"></span>ENGINE DOWN'; }
  else if (s.status === 'RUNNING') { feed.className = 'pill ok'; feed.innerHTML = `<span class="dot live"></span>${esc(s.feed)} · LIVE`; }
  else { feed.className = 'pill info'; feed.innerHTML = `<span class="dot"></span>${esc(s.feed || 'FEED')} · ${esc(s.status || '')}`; }
  $('#clockPill').textContent = s.sim_time ? `${s.sim_time.slice(0, 10)} · ${tm(s.sim_time)} IST` : '—';
  const b = $('#posBadge');
  if (b) { const n = (s.positions || []).length; b.style.display = n ? '' : 'none'; b.textContent = n; }
  let ban = '';
  if (!up) ban += `<div class="banner down">${icon('bolt', 'width=16')} ENGINE DOWN · heartbeat ${s.heartbeat_age ? Math.round(s.heartbeat_age) + 's' : 'missing'}. Start it with <span class="mono">./run.sh</span>. If positions were open at a broker, follow the manual-flatten runbook.</div>`;
  if (s.kill?.tripped) ban += `<div class="banner kill">${icon('bolt', 'width=16')} KILL SWITCH TRIPPED · ${esc(s.kill.reason)} <span class="spacer"></span><button class="btn sm" id="resetKill">Reset (typed)</button></div>`;
  const blocks = Object.values(s.entry_block || {});
  if (blocks.length) ban += `<div class="banner warn">New entries blocked · ${esc(blocks.join(' · '))}${s.reconcile?.length ? ' <a href="#premarket" style="margin-left:8px">Reconcile →</a>' : ''}</div>`;
  if (up && s.feed_mode === 'kite' && (s.live?.status === 'error' || (s.checklist || []).some((c) => c.id === 'kite_token' && c.status === 'fail'))) ban += `<div class="banner warn">Kite login needed for today (tokens expire at 06:00 IST) <a href="#data" style="margin-left:8px">Log in to Kite →</a></div>`;
  if (s.data?.stale_s > 30 && s.status === 'RUNNING') ban += `<div class="banner warn">DEGRADED · market data stale for ${Math.round(s.data.stale_s)}s</div>`;
  const bEl = $('#banners');
  if (bEl.dataset.html !== ban) { bEl.innerHTML = ban; bEl.dataset.html = ban; const rk = $('#resetKill'); rk && (rk.onclick = resetKillModal); }
  $('#sidefoot').innerHTML = `Paper mode · no real orders<br><span class="mono">cfg ${esc(s.config_version || '—')}</span> · ${s.engine_up ? `<span class="up">● engine ${fx(s.heartbeat_age, 1)}s</span>` : '<span class="down">● engine down</span>'}` + `<br><button class="btn sm ghost quit-btn" data-quit title="Stop the engine and close the app">${icon('power')}Quit app</button>`;
}
function resetKillModal() {
  modal(`<h3>Reset kill switch</h3><p class="hint">Reason: ${esc(S.state.kill?.reason)}. Confirm you have investigated the cause. Type <b>RESET</b> to re-enable new entries. This reset is audited.</p>
    <input type="text" id="typed" placeholder="Type RESET" autocomplete="off"/><div class="row" style="margin-top:14px;justify-content:flex-end"><button class="btn ghost" data-x>Cancel</button><button class="btn primary" id="go">Reset</button></div>`,
  (o, close) => { $('#typed', o).focus(); $('[data-x]', o).onclick = close;
    $('#go', o).onclick = async () => { try { await cmd('reset_kill', { typed: $('#typed', o).value }, 'Kill switch reset'); close(); } catch (e) {} }; });
}
function killModal() {
  modal(`<h3 class="down">Trip kill switch?</h3><p class="hint">Blocks all new entries, cancels pending setups and flattens every open paper position at simulated market. Reset needs a typed confirmation.</p>
    <div class="row" style="margin-top:14px;justify-content:flex-end"><button class="btn ghost" data-x>Cancel</button><button class="kill-btn" id="go">${icon('bolt')}KILL &amp; FLATTEN</button></div>`,
  (o, close) => { $('[data-x]', o).onclick = close; $('#go', o).onclick = async () => { try { await cmd('kill', {}, 'Kill switch tripped. All positions flattened'); } catch (e) {} close(); }; });
}

// ------------------------------------------------------------------ small viz
function sparkline(values, { w = 600, h = 64, color } = {}) {
  if (!values || values.length < 2) return `<svg class="spark" viewBox="0 0 ${w} ${h}"></svg>`;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => [(i / (values.length - 1)) * w, h - 4 - ((v - min) / span) * (h - 8)]);
  const d = pts.map((p, i) => (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' ');
  const c = color || (values[values.length - 1] >= values[0] ? 'var(--up)' : 'var(--down)');
  const id = 'g' + Math.random().toString(36).slice(2, 7);
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${c}" stop-opacity=".28"/><stop offset="1" stop-color="${c}" stop-opacity="0"/></linearGradient></defs>
    <path d="${d} L${w} ${h} L0 ${h} Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${c}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}
function gauge(frac, label, valueText) {
  const f = Math.max(0, Math.min(1, frac || 0));
  const r = 38, c = 2 * Math.PI * r, arc = c * 0.75;
  const col = f >= 0.85 ? 'var(--down)' : f >= 0.5 ? 'var(--warn)' : 'var(--up)';
  return `<div class="gauge"><svg viewBox="0 0 92 92"><g transform="rotate(135 46 46)">
    <circle cx="46" cy="46" r="${r}" fill="none" stroke="var(--surface-2)" stroke-width="8" stroke-dasharray="${arc} ${c}" stroke-linecap="round"/>
    ${f > 0.005 ? `<circle cx="46" cy="46" r="${r}" fill="none" stroke="${col}" stroke-width="8" stroke-dasharray="${arc * f} ${c}" stroke-linecap="round"/>` : ''}</g></svg>
    <div class="g-v num">${valueText}</div><div class="g-l">${label}</div></div>`;
}
function capRow(label, used, limit, fmt = (x) => x) {
  const f = limit ? used / limit : 0;
  return `<div class="cap-row"><span class="muted">${label}</span><div class="bar ${f >= 1 ? 'bad' : f >= 0.66 ? 'warn' : 'ok'}"><i style="width:${Math.min(100, f * 100)}%"></i></div><span class="num r" style="text-align:right">${fmt(used)}/${fmt(limit)}</span></div>`;
}
function ladder(p) {
  // stop ... entry ... target, with current price marker (R units)
  const R = Math.abs(p.entry - p.init_stop) || 1e-9;
  const cur = ((p.ltp - p.entry) * p.direction) / R;
  const tgtR = Math.abs(p.target - p.entry) / R;
  const lo = -1, hi = Math.max(2, Math.min(tgtR, 4));
  const pos = (x) => ((Math.max(lo, Math.min(hi, x)) - lo) / (hi - lo)) * 100;
  return `<div class="ladder" title="${fx(cur)}R"><div class="rail"></div>
    <div class="tick" style="left:${pos(0)}%"></div><div class="tick" style="left:${pos(1)}%"></div>
    <span class="lbl" style="left:0%;transform:none">−1R</span><span class="lbl" style="left:${pos(0)}%">0</span><span class="lbl" style="left:${pos(1)}%">1R</span><span class="lbl" style="left:100%;transform:translateX(-100%)">${fx(hi, 1)}R</span>
    <div class="px" style="left:${pos(cur)}%;border-color:${cur >= 0 ? 'var(--up)' : 'var(--down)'}"></div></div>`;
}
const SESSION = { open: 555, close: 930, marks: [[555, '09:15', 'l'], [570, 'OR 09:30', 'upl'], [870, 'Entry cutoff 14:30', 'r'], [915, 'Flat 15:15', 'up'], [930, '15:30', 'r']] };
function timeline(iso) {
  let m = SESSION.open;
  if (iso) { const [h, mm] = iso.slice(11, 16).split(':').map(Number); m = h * 60 + mm; }
  const pos = (x) => ((x - SESSION.open) / (SESSION.close - SESSION.open)) * 100;
  const now = Math.max(0, Math.min(100, pos(m)));
  return `<div class="timeline"><div class="track"><div class="fill" style="width:${now}%"></div></div>
    <div class="zone" style="left:0;width:${pos(570)}%;background:repeating-linear-gradient(45deg,transparent 0 4px,rgba(255,255,255,.05) 4px 8px)"></div>
    <div class="zone" style="left:${pos(870)}%;width:${pos(930) - pos(870)}%;background:repeating-linear-gradient(45deg,transparent 0 4px,rgba(255,90,110,.07) 4px 8px)"></div>
    ${SESSION.marks.map(([x, l, a]) => `<div class="mark" style="left:${pos(x)}%"><span class="${a}">${l}</span></div>`).join('')}
    <div class="now" style="left:${now}%"></div></div>`;
}
function phaseOf(iso) {
  if (!iso) return 'Waiting';
  const [h, mm] = iso.slice(11, 16).split(':').map(Number); const m = h * 60 + mm;
  if (m < 570) return 'Opening range forming'; if (m < 870) return 'Entry window open'; if (m < 915) return 'Manage only · no new entries';
  if (m < 930) return 'Flat by close'; return 'Session closed';
}

// ------------------------------------------------------------------ dashboard
const FILTER_TXT = { vol_contraction: 'pullback volume not low enough', zone: 'pullback did not reach VWAP/EMA', index: 'NIFTY against the trade', rvol: 'relative volume too low', ema: 'EMA 20/50 trend against', vwap: 'price on wrong side of VWAP', or_width: 'opening range too narrow/wide', gap: 'extreme gap day', impulse: 'no prior impulse' };
function whyCard(s) {
  const d = s.diag || {};
  const scanned = d._slots_scanned || 0, idle = d._slots_not_trading || 0, seen = d._setups_seen || 0, acc = d._accepted || 0;
  const rows = Object.entries(d).filter(([k]) => !k.startsWith('_')).sort((a, b) => b[1] - a[1]).slice(0, 8);
  const label = (k) => { const m = k.match(/^filter: (\S+) · (.+)$/); if (m) return `${STRAT[m[1]] || m[1]}: ${FILTER_TXT[m[2]] || m[2]}`; return k.replace(/^risk: /, 'Risk gate: ').replace(/^skip: /, 'Skipped: '); };
  const max = Math.max(1, ...rows.map((r) => r[1]));
  const late = s.feed_mode === 'kite' && (s.caught_up_bars || 0) > 3;
  const funnel = (n, l, c = '') => `<div class="stat"><div class="label">${l}</div><div class="v num ${c}">${inr.format(n)}</div></div>`;
  return `<div class="card span-12"><div class="card-h"><span class="card-t lg">Why ${acc ? 'these' : 'no'} trades today</span><span class="card-sub">every bar and setup the engine looked at this session</span></div>
    ${late ? `<div class="callout warn" style="margin-bottom:10px">The engine started mid-session, so ${s.caught_up_bars} earlier bars were used for indicators only. Opening-range (ORB) setups form 09:15–09:30 and mostly trigger before 11:00: press <b>Start paper trading</b> before 09:15 to catch them.</div>` : ''}
    ${idle && !scanned ? `<div class="callout warn" style="margin-bottom:10px">Paper trading was not running for any bar this session (${idle} bars passed while stopped or paused).</div>` : ''}
    <div class="stat-row" style="grid-template-columns:repeat(5,1fr)">${funnel(scanned, 'Bars scanned')}${funnel(idle, 'Bars not trading')}${funnel(seen, 'Setups found')}${funnel(seen - acc, 'Blocked', seen - acc ? 'down' : '')}${funnel(acc, 'Orders', acc ? 'up' : '')}</div>
    ${rows.length ? `<div class="col" style="gap:6px;margin-top:12px">${rows.map(([k, n]) => `<div class="row" style="gap:10px"><span style="width:46%">${esc(label(k))}</span><span class="scorebar" style="flex:1"><i style="width:${(n / max) * 100}%"></i></span><span class="num" style="width:56px;text-align:right">${n}</span></div>`).join('')}</div>`
      : `<div class="empty" style="padding:14px">${scanned ? 'No setups have formed yet this session.' : 'Nothing scanned yet: start paper trading to see why setups pass or fail.'}</div>`}
  </div>`;
}

function renderDashboard() {
  const s = S.state, v = $('#view');
  if (!s.status) { v.innerHTML = skeletonPage(); return; }
  const L = s.limits || {};
  const ec = (s.equity_curve || []).map((x) => x[1]);
  const dayPct = (s.day_pnl / (s.starting_equity || 1)) * 100;
  const riskPerR = (s.starting_equity * (s.risk_fraction_pct || 0.25)) / 100;
  const running = s.status === 'RUNNING';
  const rank = { accepted: 0, rejected: 1, filtered: 2 };
  const top = [...(s.candidates || [])].sort((a, b) => rank[a.status] - rank[b.status] || b.score - a.score).slice(0, 7);
  const feed = (S.events || []).slice(0, 14);
  v.innerHTML = `
  <div class="bento">
    <div class="card hero span-5">
      <div class="card-h"><span class="card-t">Paper equity</span><span class="spacer"></span><span class="chip">${esc(s.regime || 'regime —')}</span>${s.event_day ? '<span class="chip" style="color:var(--warn)">event day · ½ risk</span>' : ''}</div>
      <div class="big num">${rs(s.equity)}</div>
      <div class="row" style="margin-top:8px;gap:16px">
        <span class="mid num ${cls(s.day_pnl)}">${rsSigned(s.day_pnl)}</span>
        <span class="num ${cls(s.day_pnl)}">${dayPct >= 0 ? '+' : ''}${fx(dayPct, 2)}% today</span>
        <span class="num muted">${rr(s.day_pnl / (riskPerR || 1))}</span>
      </div>
      <div style="margin:14px -4px -6px">${sparkline(ec, { h: 80 })}</div>
      <div class="stat-row" style="margin-top:12px;grid-template-columns:repeat(4,1fr)">
        <div class="stat"><div class="label">Week</div><div class="v num ${cls(s.week_pnl)}">${rsSigned(s.week_pnl)}</div></div>
        <div class="stat"><div class="label">Month</div><div class="v num ${cls(s.month_pnl)}">${rsSigned(s.month_pnl)}</div></div>
        <div class="stat"><div class="label">Drawdown</div><div class="v num ${s.drawdown_pct >= 5 ? 'down' : ''}">${fx(s.drawdown_pct, 2)}%</div></div>
        <div class="stat"><div class="label">Risk / trade</div><div class="v num">${fx(s.risk_fraction_pct, 3)}%</div></div>
      </div>
    </div>
    <div class="card span-4">
      <div class="card-h"><span class="card-t">Session</span><span class="spacer"></span><span class="pill ${running ? 'ok' : 'info'}"><span class="dot ${running ? 'live' : ''}"></span>${esc(s.status)}</span></div>
      <div class="mid">${tm(s.sim_time)} <span class="muted" style="font-size:14px;font-weight:500">IST · ${esc(phaseOf(s.sim_time))}</span></div>
      ${!running && (s.checklist || []).some((c) => c.id === 'frozen_config' && c.status === 'fail') ? `<div class="callout warn" style="margin:10px 0 0">Config not frozen yet. <b>Start paper trading</b> will ask you to sign it off first.</div>` : ''}
      <div class="hint" style="margin-top:2px">${s.feed_mode === 'kite' ? `Live NSE data via Kite · ${esc(s.live?.status || 'idle')}${s.live?.ws_connected ? ' · stream connected' : ''} · <a href="#data">Market Data</a>` : `Replay day ${s.progress?.day_index ?? '—'} of ${s.progress?.days ?? '—'}`} · ${esc(s.day || '')}</div>
      ${timeline(s.sim_time)}
      <div class="row" style="margin-top:16px">
        ${running ? `<button class="btn" id="pauseBtn">${icon('pause')}Pause</button>` : `<button class="btn primary" id="startBtn">${icon('play')}Start paper trading</button>`}
        ${s.feed_mode === 'kite' ? `<span class="hint" style="flex:1">Bars close every 5 minutes on the exchange clock. Entries are simulated (paper ledger).</span>` : `<div class="col" style="flex:1;gap:2px"><span class="hint">Replay speed · <b id="spdLbl">${fx(s.speed, 2)}s</b> per 5-min bar</span>
        <input type="range" id="spd" min="0.05" max="5" step="0.05" value="${s.speed}"/></div>`}
      </div>
      <div class="stat-row" style="margin-top:16px;grid-template-columns:repeat(3,1fr)">
        <div class="stat"><div class="label">Data</div><div class="v num" style="font-size:15px">${s.status === 'RUNNING' ? fx(s.data?.stale_s, 1) + 's old' : 'idle'}</div></div>
        <div class="stat"><div class="label">Heartbeat</div><div class="v num ${s.engine_up ? 'up' : 'down'}" style="font-size:15px">${fx(s.heartbeat_age, 1)}s</div></div>
        <div class="stat"><div class="label">Errors / min</div><div class="v num" style="font-size:15px">${s.errors_per_min ?? 0}</div></div>
      </div>
    </div>
    <div class="card span-3">
      <div class="card-h"><span class="card-t">Loss limits</span></div>
      <div class="meters" style="grid-template-columns:1fr 1fr 1fr;gap:0">
        ${gauge(L.daily?.used / L.daily?.limit, 'Daily 1%', pct((L.daily?.used / L.daily?.limit) * 100, 0))}
        ${gauge(L.weekly?.used / L.weekly?.limit, 'Week 2.5%', pct((L.weekly?.used / L.weekly?.limit) * 100, 0))}
        ${gauge(L.monthly?.used / L.monthly?.limit, 'Month 5%', pct((L.monthly?.used / L.monthly?.limit) * 100, 0))}
      </div>
      <div class="divider" style="margin:8px 0"></div>
      ${capRow('Positions', L.positions?.used, L.positions?.limit)}
      ${capRow('Trades today', L.trades?.used, L.trades?.limit)}
      ${capRow('Aggregate risk', L.agg_risk?.used, L.agg_risk?.limit, (x) => '₹' + inr.format(x || 0))}
      <div class="divider" style="margin:10px 0"></div>
      <div class="hint">Kill switch: <b class="${s.kill?.tripped ? 'down' : 'up'}">${s.kill?.tripped ? 'TRIPPED' : 'armed'}</b> · press <span class="kbd">K</span> anytime</div>
    </div>

    <div class="card span-7">
      <div class="card-h"><span class="card-t lg">Open positions</span><span class="card-sub">${(s.positions || []).length} active</span><span class="spacer"></span><a href="#positions" class="hint">Manage →</a></div>
      ${(s.positions || []).length ? `<div class="table-wrap"><table><thead><tr><th>Symbol</th><th>Setup</th><th class="r">Qty</th><th class="r">Entry</th><th class="r">LTP</th><th style="width:34%">Stop → Target</th><th class="r">P&amp;L</th></tr></thead><tbody>
        ${s.positions.map((p) => `<tr><td><div class="sym">${esc(p.symbol)}</div><div class="sym-sub">${esc(p.sector)}</div></td><td>${stratChip(p.strategy)} ${dirChip(p.direction)}${p.status === 'PENDING' ? ' <span class="chip">pending</span>' : ''}</td>
        <td class="r num">${p.qty}</td><td class="r num">${px(p.entry)}</td><td class="r num">${px(p.ltp)}</td><td>${p.status === 'OPEN' ? ladder(p) : '<span class="hint">fills next bar open</span>'}</td>
        <td class="r num ${cls(p.upnl)}">${p.status === 'OPEN' ? rsSigned(p.upnl) : '—'}</td></tr>`).join('')}</tbody></table></div>`
      : `<div class="empty">${icon('inbox')}<div>No open positions. The scanner is watching ${s.data?.symbols ?? 0} symbols.</div></div>`}
      ${(s.closed_today || []).length ? `<div class="divider"></div><div class="row wrap" style="gap:8px"><span class="label">Closed today</span>${s.closed_today.slice(-8).map((t) => `<span class="chip ${t.r_mult >= 0 ? 'long' : 'short'}" title="${esc(t.exit_reason)}">${esc(t.symbol)} ${rr(t.r_mult)}</span>`).join('')}</div>` : ''}
    </div>
    <div class="card span-5">
      <div class="card-h"><span class="card-t lg">Top candidates</span><span class="card-sub">ranked by expected net-R score</span><span class="spacer"></span><a href="#scanner" class="hint">Scanner →</a></div>
      ${top.length ? `<div class="col" style="gap:4px">${top.map((c) => `<div class="row" style="padding:7px 4px;border-bottom:1px solid var(--border)">
        <div style="width:96px"><div class="sym">${esc(c.symbol)}</div><div class="sym-sub">${tm(c.ts)}</div></div>${stratChip(c.strategy)}<span class="chip ${c.direction > 0 ? 'long' : 'short'}">${c.direction > 0 ? '▲' : '▼'}</span>
        <span class="spacer"></span><span class="scorebar"><i style="width:${Math.max(4, Math.min(100, (c.score + 3) * 16))}%"></i></span><span class="chip ${c.status}">${c.status}</span></div>`).join('')}</div>`
      : `<div class="empty">${icon('radar')}<div>No setups yet. ORB setups appear after 09:30.</div></div>`}
    </div>

    ${whyCard(s)}
    <div class="card span-7">
      <div class="card-h"><span class="card-t lg">Session equity</span><span class="card-sub">daily paper results</span></div>
      ${dailyBars(s.daily_stats || [])}
    </div>
    <div class="card span-5">
      <div class="card-h"><span class="card-t lg">Activity</span><span class="spacer"></span><a href="#logs" class="hint">All logs →</a></div>
      <div class="feed">${feed.length ? feed.map(feedItem).join('') : '<div class="empty">Quiet so far.</div>'}</div>
    </div>
  </div>`;
  const sb = $('#startBtn'); sb && (sb.onclick = startFlow);
  const pb = $('#pauseBtn'); pb && (pb.onclick = () => cmd('pause', {}, 'Paused'));
  const sp = $('#spd'); sp && (sp.oninput = () => { $('#spdLbl').textContent = fx(sp.value, 2) + 's'; }, sp.onchange = () => cmd('set_speed', { seconds: +sp.value }));
}
function dailyBars(rows) {
  if (!rows.length) return '<div class="empty">Daily results appear after the first replayed session closes.</div>';
  const max = Math.max(...rows.map((r) => Math.abs(r.pnl)), 1);
  const w = 100 / rows.length;
  return `<svg viewBox="0 0 100 40" preserveAspectRatio="none" style="width:100%;height:150px">
    <line x1="0" x2="100" y1="20" y2="20" stroke="var(--border-strong)" stroke-width=".2"/>
    ${rows.map((r, i) => { const h = (Math.abs(r.pnl) / max) * 18; return `<rect x="${i * w + w * 0.18}" width="${w * 0.64}" y="${r.pnl >= 0 ? 20 - h : 20}" height="${Math.max(h, 0.3)}" rx=".4" fill="${r.pnl >= 0 ? 'var(--up)' : 'var(--down)'}"><title>${r.day}: ${rsSigned(r.pnl)} · ${r.trades} trades · ${r.regime}</title></rect>`; }).join('')}
  </svg><div class="row hint"><span>${esc(rows[0].day)}</span><span class="spacer"></span><span>Net ${rsSigned(rows.reduce((a, r) => a + r.pnl, 0))} over ${rows.length} sessions</span><span class="spacer"></span><span>${esc(rows[rows.length - 1].day)}</span></div>`;
}
function feedItem(e) {
  const ic = { success: '✓', warning: '!', critical: '⚡', info: 'i' }[e.level] || 'i';
  return `<div class="feed-item"><span class="feed-ic ${e.level}">${ic}</span><span>${esc(e.msg)}</span><span class="feed-t">${tm(e.ts)}</span></div>`;
}
async function startFlow() {
  const cl = S.state.checklist || [];
  if (cl.some((c) => c.id === 'frozen_config' && c.status === 'fail')) return freezeModal({ thenStart: true });
  try { await cmd('start', {}, 'Paper trading started'); }
  catch (e) {
    if (/frozen/i.test(e.message)) freezeModal({ thenStart: true });
    else if (/checklist/i.test(e.message)) location.hash = '#premarket';
  }
}
async function freezeModal({ thenStart = false, after } = {}) {
  const c = await api('/api/config');
  if (c.frozen && !thenStart) { toast('Config ' + c.version + ' is already frozen', 'success'); return; }
  modal(`<h3>${thenStart ? 'One step before you start' : 'Freeze & sign off'}</h3>
    <p class="hint">Paper trading only runs a <b>frozen, signed-off</b> strategy configuration, so every paper trade can be traced to exact settings (spec §12).
    This freezes config <span class="mono">${esc(c.version)}</span>. Changing any setting later creates a new version that you freeze again.</p>
    ${c.frozen ? '<div class="callout" style="margin:10px 0">This config is already frozen.</div>' : `<div class="field" style="margin-top:12px"><label>Signed off by</label><input type="text" id="who" placeholder="Your name" value="${esc(localStorage.signer || '')}"/></div>
    <div class="field" style="margin-top:10px"><label>Note (optional)</label><input type="text" id="note" placeholder="e.g. V6.3 baseline for paper"/></div>`}
    <div class="row" style="margin-top:16px;justify-content:flex-end"><button class="btn ghost" data-x>Cancel</button>
    <button class="btn primary" id="go">${icon(thenStart ? 'play' : 'lock')}${c.frozen ? 'Start paper trading' : thenStart ? 'Freeze & start paper trading' : 'Freeze & sign off'}</button></div>`,
  (o, close) => {
    const who = $('#who', o); who && who.focus();
    $('[data-x]', o).onclick = close;
    const go = async () => {
      try {
        if (!c.frozen) {
          const name = ($('#who', o).value || '').trim();
          if (!name) { toast('Enter your name to sign off', 'error'); $('#who', o).focus(); return; }
          localStorage.signer = name;
          await api('/api/config/freeze', { method: 'POST', body: { signed_off_by: name, note: $('#note', o).value } });
          toast('Config ' + c.version + ' frozen and signed off', 'success');
        }
        close();
        if (thenStart) { await new Promise((r) => setTimeout(r, 700)); await cmd('start', {}, 'Paper trading started'); }
        after && after();
      } catch (e) { toast(e.message, 'error'); }
    };
    $('#go', o).onclick = go;
    o.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
  });
}
function skeletonPage() {
  return `<div class="bento">${[5, 4, 3, 7, 5].map((n) => `<div class="card span-${n}"><div class="skeleton" style="width:40%"></div><div class="skeleton" style="margin-top:14px;height:60px"></div></div>`).join('')}</div>`;
}

// ------------------------------------------------------------------ scanner
function renderScanner(live) {
  const s = S.state, v = $('#view');
  let rows = s.candidates || [];
  if (S.scanFilter !== 'all') rows = rows.filter((c) => c.status === S.scanFilter);
  const counts = (s.candidates || []).reduce((a, c) => ((a[c.status] = (a[c.status] || 0) + 1), a), {});
  const prevScroll = $('.content').scrollTop;
  v.innerHTML = `<div class="card">
    <div class="card-h"><span class="card-t lg">Live scanner</span><span class="card-sub">Evaluated at every completed 5-min bar · Score = w1·z(RVOL) + w2·z(trend) + w3·E[net R] − w4·Cost/R − w5·spread</span><span class="spacer"></span>
    <div class="seg" id="scanSeg">${['all', 'accepted', 'rejected', 'filtered'].map((k) => `<button data-k="${k}" class="${S.scanFilter === k ? 'on' : ''}">${k[0].toUpperCase() + k.slice(1)} ${k === 'all' ? '' : `<span class="muted">${counts[k] || 0}</span>`}</button>`).join('')}</div></div>
    ${rows.length ? `<div class="table-wrap"><table><thead><tr><th>Time</th><th>Symbol</th><th>Setup</th><th class="r">Score</th><th class="r">RVOL</th><th class="r">Entry</th><th class="r">Stop</th><th class="r">Target</th><th class="r">Qty</th><th class="r">Cost/R</th><th>Decision</th><th>Reason</th></tr></thead><tbody>
    ${rows.map((c) => { const open = S.expanded.has(c.id); return `<tr class="clickable" data-id="${esc(c.id)}"><td class="mono">${tm(c.ts)}</td><td><div class="sym">${esc(c.symbol)}</div><div class="sym-sub">${esc(c.sector)}</div></td><td>${stratChip(c.strategy)} ${dirChip(c.direction)}</td>
      <td class="r num"><span class="scorebar"><i style="width:${Math.max(4, Math.min(100, (c.score + 3) * 16))}%"></i></span>${fx(c.score)}</td>
      <td class="r num ${c.rvol > 1.5 ? 'up' : ''}">${fx(c.rvol)}×</td><td class="r num">${px(c.entry)}</td><td class="r num">${px(c.stop)}</td><td class="r num">${px(c.target)}</td><td class="r num">${c.qty}</td>
      <td class="r num ${c.cost_to_r > 0.2 ? 'down' : 'up'}">${fx(c.cost_to_r)}</td><td><span class="chip ${c.status}">${c.status}</span></td><td class="hint" style="max-width:260px;overflow:hidden;text-overflow:ellipsis">${esc(c.reason || c.note)}</td></tr>
      ${open ? `<tr class="detail"><td colspan="12"><div class="row wrap" style="gap:18px;align-items:flex-start">
        <div class="col"><span class="label">Filter checks</span><div class="checks">${Object.entries(c.checks || {}).map(([k, ok]) => `<span class="check ${ok ? 'y' : 'n'}">${ok ? '✓' : '✗'} ${k}</span>`).join('')}</div></div>
        <div class="col"><span class="label">Score components</span><span class="mono">z(RVOL) ${fx(c.z_rvol)} · z(trend) ${fx(c.z_trend)} · E[net R] ${fx(c.exp_net_r)} · Cost/R ${fx(c.cost_to_r)} · spread ${fx(c.spread_pen, 3)}</span></div>
        <div class="col"><span class="label">Friction</span><span class="mono">charges ${rs(c.charges)} · slip ${fx(c.slip_entry, 3)}+${fx(c.slip_exit, 3)}/sh · ₹R ${rs(c.risk_rs)}</span></div>
        <div class="col"><span class="label">Context</span><span class="mono">ATR5 ${fx(c.atr5)} · R/sh ${fx(c.r_ps)} · gap ${esc(c.gap_class)} · regime ${esc(c.regime)}${c.caps?.length ? ' · capped: ' + esc(c.caps.join(', ')) : ''}</span></div>
        <div class="col"><span class="label">Setup</span><span>${esc(c.note)}</span></div></div></td></tr>` : ''}`; }).join('')}
    </tbody></table></div>` : `<div class="empty">${icon('radar')}<div>No candidates${S.scanFilter !== 'all' ? ' in this filter' : ''} yet.</div></div>`}
    <p class="hint" style="margin-top:10px">Click a row for filter checks, score components and friction. Risk rejections are hard gates; strategies cannot override them.</p></div>`;
  $('.content').scrollTop = prevScroll;
  $$('#scanSeg button').forEach((b) => (b.onclick = () => { S.scanFilter = b.dataset.k; renderScanner(); }));
  $$('tr.clickable').forEach((tr) => (tr.onclick = () => { const id = tr.dataset.id; S.expanded.has(id) ? S.expanded.delete(id) : S.expanded.add(id); renderScanner(); }));
}

// ------------------------------------------------------------------ charts
let chart, candle, vwapS, e20, e50, volS, orH, orL;
async function renderCharts() {
  const v = $('#view');
  const syms = await api('/api/symbols');
  v.innerHTML = `<div class="bento"><div class="card span-3"><div class="card-h"><span class="card-t lg">Watchlist</span></div><input type="text" id="symQ" placeholder="Filter…" style="margin-bottom:8px"/><div class="sym-list" id="symList"></div></div>
    <div class="card span-9"><div class="card-h"><span class="card-t lg" id="chartTitle">${esc(S.chartSym)}</span><span class="card-sub" id="chartSub"></span><span class="spacer"></span>
    <span class="chip" style="color:#ffb547">VWAP</span><span class="chip" style="color:#8b7bff">EMA 20</span><span class="chip" style="color:#2dd4ee">EMA 50</span><span class="chip">OR high/low</span></div>
    <div class="chart-box" id="chartBox"></div><div class="hint" style="margin-top:8px">Completed 5-min bars only. Markers show paper entries and exits; dashed lines are the 09:15–09:30 opening range.</div></div></div>`;
  const list = $('#symList');
  const draw = (q = '') => { list.innerHTML = ['NIFTY 50', ...syms.map((x) => x.symbol)].filter((x) => x.toLowerCase().includes(q.toLowerCase())).map((x) => { const m = syms.find((y) => y.symbol === x); return `<div class="sym-btn ${x === S.chartSym ? 'on' : ''}" data-s="${esc(x)}"><span class="sym">${esc(x)}</span><span class="hint">${m ? (m.fno ? 'F&O' : 'cash') : 'index'}</span><span class="sym-sub">${esc(m?.sector || 'Benchmark')}</span></div>`; }).join('');
    $$('.sym-btn', list).forEach((b) => (b.onclick = () => { S.chartSym = b.dataset.s; draw($('#symQ').value); $('#chartTitle').textContent = S.chartSym; updateChart(true); })); };
  draw();
  $('#symQ').oninput = (e) => draw(e.target.value);
  const box = $('#chartBox');
  const dark = S.theme === 'dark';
  chart = LightweightCharts.createChart(box, {
    autoSize: true, layout: { background: { color: 'transparent' }, textColor: dark ? '#a3abbd' : '#4b5368', fontFamily: getComputedStyle(document.body).fontFamily },
    grid: { vertLines: { color: dark ? 'rgba(255,255,255,0.04)' : 'rgba(0,0,0,0.05)' }, horzLines: { color: dark ? 'rgba(255,255,255,0.04)' : 'rgba(0,0,0,0.05)' } },
    rightPriceScale: { borderVisible: false }, timeScale: { borderVisible: false, timeVisible: true, secondsVisible: false, barSpacing: 7, rightOffset: 6 },
    crosshair: { mode: 0 }, localization: { timeFormatter: (t) => new Date(t * 1000).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false }) },
  });
  candle = chart.addCandlestickSeries({ upColor: '#2fd68f', downColor: '#ff5a6e', borderVisible: false, wickUpColor: '#2fd68f', wickDownColor: '#ff5a6e' });
  vwapS = chart.addLineSeries({ color: '#ffb547', lineWidth: 2, priceLineVisible: false, lastValueVisible: false });
  e20 = chart.addLineSeries({ color: '#8b7bff', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  e50 = chart.addLineSeries({ color: '#2dd4ee', lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false });
  volS = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'vol', priceLineVisible: false, lastValueVisible: false });
  chart.priceScale('vol').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
  orH = orL = null;
  updateChart(true);
}
const IST_SHIFT = 19800; // lightweight-charts renders UTC; shift so axis shows IST
async function updateChart(fit) {
  if (!candle) return;
  let d;
  try { d = await api('/api/charts/' + encodeURIComponent(S.chartSym)); } catch (e) { candle.setData([]); $('#chartSub') && ($('#chartSub').textContent = 'no bars yet: start paper trading'); return; }
  const t = d.t.map((x) => x + IST_SHIFT);
  candle.setData(t.map((x, i) => ({ time: x, open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] })));
  const s0 = d.session_start ? t.indexOf(d.session_start + IST_SHIFT) : 0;
  vwapS.setData(t.map((x, i) => (i >= s0 ? { time: x, value: d.vwap[i] } : { time: x })));
  e20.setData(t.map((x, i) => ({ time: x, value: d.ema20[i] })));
  e50.setData(t.map((x, i) => ({ time: x, value: d.ema50[i] })));
  volS.setData(t.map((x, i) => ({ time: x, value: d.v[i], color: d.c[i] >= d.o[i] ? 'rgba(47,214,143,.35)' : 'rgba(255,90,110,.35)' })));
  if (orH) { candle.removePriceLine(orH); candle.removePriceLine(orL); orH = orL = null; }
  if (d.or_high) { orH = candle.createPriceLine({ price: d.or_high, color: '#8b93a7', lineStyle: 2, lineWidth: 1, title: 'OR H' }); orL = candle.createPriceLine({ price: d.or_low, color: '#8b93a7', lineStyle: 2, lineWidth: 1, title: 'OR L' }); }
  const toT = (iso) => Math.floor(new Date(iso).getTime() / 1000) + IST_SHIFT;
  const marks = [];
  for (const p of d.trades || []) {
    if (p.entry_ts) marks.push({ time: toT(p.entry_ts), position: p.direction > 0 ? 'belowBar' : 'aboveBar', color: p.direction > 0 ? '#2fd68f' : '#ff5a6e', shape: p.direction > 0 ? 'arrowUp' : 'arrowDown', text: (p.direction > 0 ? 'BUY ' : 'SELL ') + p.qty });
    if (p.exit_ts) marks.push({ time: toT(p.exit_ts), position: p.direction > 0 ? 'aboveBar' : 'belowBar', color: '#a3abbd', shape: 'circle', text: `${p.exit_reason} ${p.r_mult >= 0 ? '+' : ''}${(p.r_mult || 0).toFixed(1)}R` });
  }
  marks.sort((a, b) => a.time - b.time);
  candle.setMarkers(marks.filter((m) => t.includes(m.time) || true));
  const last = d.c[d.c.length - 1], first = d.o[Math.max(0, s0)];
  $('#chartSub') && ($('#chartSub').innerHTML = `<span class="num">${px(last)}</span> <span class="num ${cls(last - first)}">${last >= first ? '+' : ''}${fx(((last - first) / first) * 100, 2)}%</span> · gap ${esc(d.gap_class)} · RVOL ${fx(d.rvol[d.rvol.length - 1])}×`);
  if (fit) chart.timeScale().fitContent();
  if (d.session_start) {
    const ss = d.session_start + IST_SHIFT;
    marks.push({ time: ss, position: 'aboveBar', color: '#8b93a7', shape: 'square', text: 'today' });
    marks.sort((a, b) => a.time - b.time);
    candle.setMarkers(marks);
  }
}

// ------------------------------------------------------------------ positions
function renderPositions() {
  const s = S.state, v = $('#view');
  const pos = s.positions || [], closed = s.closed_today || [];
  v.innerHTML = `<div class="grid">
    <div class="card"><div class="card-h"><span class="card-t lg">Active positions & pending entries</span><span class="card-sub">Pending entries count toward the ${s.limits?.positions?.limit ?? 3}-position cap</span></div>
    ${pos.length ? `<div class="table-wrap"><table><thead><tr><th>#</th><th>Symbol</th><th>Setup</th><th>Status</th><th class="r">Qty</th><th class="r">Entry</th><th class="r">Stop</th><th class="r">Target</th><th class="r">LTP</th><th class="r">MFE / MAE</th><th class="r">Cost/R</th><th class="r">Unrealized</th><th></th></tr></thead><tbody>
    ${pos.map((p) => `<tr><td class="mono muted">${p.id}</td><td><div class="sym">${esc(p.symbol)}</div><div class="sym-sub">${esc(p.sector)} · since ${tm(p.entry_ts || p.signal_ts)}</div></td><td>${stratChip(p.strategy)} ${dirChip(p.direction)}</td>
      <td>${p.status === 'PENDING' ? '<span class="chip">pending · next open</span>' : `<span class="chip accepted">open · ${p.bars_held} bars</span>`}${p.breakeven ? ' <span class="chip">BE</span>' : ''}${p.partial_qty ? ` <span class="chip">partial ${p.partial_qty}</span>` : ''}${p.pending_exit ? ` <span class="chip rejected">exit: ${esc(p.pending_exit)}</span>` : ''}</td>
      <td class="r num">${p.open_qty}</td><td class="r num">${px(p.entry)}</td><td class="r num">${px(p.stop)}</td><td class="r num">${px(p.target)}</td><td class="r num">${px(p.ltp)}</td>
      <td class="r num">${fx(p.mfe)} / ${fx(p.mae)}R</td><td class="r num">${fx(p.cost_to_r)}</td><td class="r num ${cls(p.upnl)}">${p.status === 'OPEN' ? rsSigned(p.upnl) : '—'}</td>
      <td><button class="btn sm" data-close="${p.id}">${p.status === 'PENDING' ? 'Cancel' : 'Close'}</button></td></tr>`).join('')}</tbody></table></div>` : `<div class="empty">${icon('layers')}<div>No active positions.</div></div>`}</div>
    <div class="card"><div class="card-h"><span class="card-t lg">Closed today</span><span class="card-sub">${closed.length} trades · net ${rsSigned(closed.reduce((a, t) => a + t.pnl, 0))}</span></div>
    ${closed.length ? tradeTable(closed) : '<div class="empty">No closed trades yet today.</div>'}</div></div>`;
  $$('[data-close]').forEach((b) => (b.onclick = () => cmd('close_position', { id: +b.dataset.close }, 'Exit scheduled at next bar open')));
}
function tradeTable(rows, limit = 400) {
  return `<div class="table-wrap" style="max-height:560px"><table><thead><tr><th>Exit</th><th>Symbol</th><th>Setup</th><th class="r">Qty</th><th class="r">Entry</th><th class="r">Exit</th><th>Reason</th><th class="r">MFE / MAE</th><th class="r">Cost/R</th><th class="r">Charges</th><th class="r">R</th><th class="r">Net P&amp;L</th></tr></thead><tbody>
  ${rows.slice(-limit).reverse().map((t) => `<tr><td class="mono">${esc((t.exit_ts || '').slice(5, 10))} ${tm(t.exit_ts)}</td><td class="sym">${esc(t.symbol)}</td><td>${stratChip(t.strategy)} ${dirChip(t.direction)}</td><td class="r num">${t.qty}</td><td class="r num">${px(t.entry)}</td><td class="r num">${px(t.exit)}</td>
  <td>${esc(t.exit_reason)}</td><td class="r num">${fx(t.mfe)} / ${fx(t.mae)}</td><td class="r num">${fx(t.cost_to_r)}</td><td class="r num">${rs(t.charges)}</td><td class="r num ${cls(t.r_mult)}">${rr(t.r_mult)}</td><td class="r num ${cls(t.pnl)}">${rsSigned(t.pnl)}</td></tr>`).join('')}</tbody></table></div>`;
}

// ------------------------------------------------------------------ journal
async function renderJournal() {
  const v = $('#view');
  const runs = (await api('/api/runs')).filter((r) => r.kind === 'backtest' && r.status === 'done');
  const opts = [['paper', 'Paper ledger · live Kite data'], ['replay', 'Mock replay ledger'], ...runs.map((r) => ['bt:' + r.id, `Backtest ${r.id} · ${r.summary?.segment || ''} · ${new Date(r.ts * 1000).toLocaleString()}`])];
  const sel = S.ledger || S.state.ledger || 'replay';
  const trades = !sel.startsWith('bt:') ? await api('/api/trades?ledger=' + sel) : await api('/api/trades?ledger=backtest&run_id=' + sel.slice(3));
  const rsArr = trades.map((t) => t.r_mult);
  const n = trades.length, wins = rsArr.filter((x) => x > 0);
  const exp = n ? rsArr.reduce((a, b) => a + b, 0) / n : 0;
  const gp = trades.filter((t) => t.pnl > 0).reduce((a, t) => a + t.pnl, 0), gl = -trades.filter((t) => t.pnl <= 0).reduce((a, t) => a + t.pnl, 0);
  let eq = 0; const curve = [0, ...trades.map((t) => (eq += t.pnl))];
  v.innerHTML = `<div class="grid">
    <div class="card"><div class="row wrap"><span class="card-t lg">Ledger</span><select id="ledgerSel" style="width:auto;min-width:320px">${opts.map(([k, l]) => `<option value="${k}" ${k === sel ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>
      <span class="spacer"></span><a class="btn" href="/api/trades.csv?ledger=${sel.startsWith('bt:') ? 'backtest' : sel}">${icon('dl')}Tax-ready P&amp;L CSV</a></div>
      <p class="hint" style="margin:8px 0 0">Backtest, paper and (future) live ledgers are stored separately and never mixed.</p></div>
    <div class="stat-row">
      <div class="stat"><div class="label">Trades</div><div class="v num">${n}</div></div>
      <div class="stat"><div class="label">Expectancy</div><div class="v num ${cls(exp)}">${rr(exp)}</div></div>
      <div class="stat"><div class="label">Win rate</div><div class="v num">${n ? fx((wins.length / n) * 100, 1) : '—'}%</div></div>
      <div class="stat"><div class="label">Profit factor</div><div class="v num">${gl ? fx(gp / gl) : '—'}</div></div>
      <div class="stat"><div class="label">Net P&amp;L</div><div class="v num ${cls(gp - gl)}">${rsSigned(gp - gl)}</div></div>
      <div class="stat"><div class="label">Avg Cost/R</div><div class="v num">${n ? fx(trades.reduce((a, t) => a + t.cost_to_r, 0) / n) : '—'}</div></div>
    </div>
    <div class="bento">
      <div class="card span-6"><div class="card-h"><span class="card-t lg">Cumulative P&amp;L</span></div>${sparkline(curve, { h: 160 })}</div>
      <div class="card span-3"><div class="card-h"><span class="card-t lg">R distribution</span></div>${histogram(rsArr)}</div>
      <div class="card span-3"><div class="card-h"><span class="card-t lg">MFE vs MAE</span></div>${scatter(trades)}</div>
    </div>
    <div class="card"><div class="card-h"><span class="card-t lg">Trades</span></div>${n ? tradeTable(trades) : '<div class="empty">No trades in this ledger yet.</div>'}</div></div>`;
  $('#ledgerSel').onchange = (e) => { S.ledger = e.target.value; renderJournal(); };
}
function histogram(vals) {
  if (!vals.length) return '<div class="empty">—</div>';
  const bins = [-2, -1.5, -1, -0.5, 0, 0.5, 1, 1.5, 2, 2.5, 3];
  const c = new Array(bins.length).fill(0);
  vals.forEach((v) => { let i = bins.findIndex((b) => v < b + 0.5); if (i < 0) i = bins.length - 1; c[i]++; });
  const m = Math.max(...c, 1), w = 100 / bins.length;
  return `<svg viewBox="0 0 100 60" style="width:100%;height:160px" preserveAspectRatio="none">${c.map((n, i) => `<rect x="${i * w + 1}" width="${w - 2}" y="${52 - (n / m) * 48}" height="${(n / m) * 48}" rx="1" fill="${bins[i] >= 0 ? 'var(--up)' : 'var(--down)'}" opacity=".85"><title>${bins[i]}R…${bins[i] + 0.5}R: ${n}</title></rect>`).join('')}
  </svg><div class="row hint"><span>−2R</span><span class="spacer"></span><span>0</span><span class="spacer"></span><span>+3R</span></div>`;
}
function scatter(trades) {
  if (!trades.length) return '<div class="empty">—</div>';
  const mx = Math.max(3, ...trades.map((t) => t.mfe)), my = Math.max(1.5, ...trades.map((t) => t.mae));
  return `<svg viewBox="0 0 100 70" style="width:100%;height:180px">${trades.map((t) => `<circle cx="${4 + (t.mfe / mx) * 92}" cy="${66 - (t.mae / my) * 62}" r="1.5" fill="${t.r_mult >= 0 ? 'var(--up)' : 'var(--down)'}" opacity=".75"><title>${t.symbol} MFE ${fx(t.mfe)}R MAE ${fx(t.mae)}R → ${rr(t.r_mult)}</title></circle>`).join('')}
  <text x="98" y="68" font-size="4" text-anchor="end" fill="var(--text-3)">MFE (R) →</text><text x="2" y="6" font-size="4" fill="var(--text-3)">↑ MAE (R)</text></svg>`;
}

// ------------------------------------------------------------------ health
async function renderHealth() {
  const v = $('#view');
  const src = S.healthSrc || S.state.ledger || 'replay';
  const h = await api('/api/health?ledger=' + src);
  v.innerHTML = `<div class="card" style="margin-bottom:16px"><div class="row"><span class="card-t lg">Strategy decay monitor</span><span class="card-sub">Rolling 50-trade expectancy and lower CUSUM per strategy. Auto-disable below −0.10R or on CUSUM breach.</span><span class="spacer"></span>
    <div class="seg" id="hSeg"><button data-k="paper" class="${src === 'paper' ? 'on' : ''}">Paper (Kite data)</button><button data-k="replay" class="${src === 'replay' ? 'on' : ''}">Mock replay</button><button data-k="backtest" class="${src === 'backtest' ? 'on' : ''}">All backtests</button></div></div></div>
    <div class="bento">${Object.entries(h).map(([k, x]) => `<div class="card span-4"><div class="card-h">${stratChip(k)}<span class="spacer"></span><span class="chip ${/disable/.test(x.status) ? 'rejected' : x.status === 'healthy' ? 'accepted' : ''}">${esc(x.status)}</span></div>
      <div class="stat-row"><div class="stat"><div class="label">Trades</div><div class="v num">${x.n}</div></div><div class="stat"><div class="label">Expectancy</div><div class="v num ${cls(x.expectancy)}">${rr(x.expectancy)}</div></div><div class="stat"><div class="label">Rolling 50</div><div class="v num ${cls(x.rolling_last)}">${rr(x.rolling_last)}</div></div></div>
      <div class="label" style="margin-top:14px">Rolling expectancy</div>${sparkline(x.rolling, { h: 70 })}
      <div class="label" style="margin-top:10px">CUSUM (threshold ${fx(x.cusum_threshold, 1)})</div>${sparkline(x.cusum.length ? x.cusum : [0, 0], { h: 70, color: 'var(--warn)' })}</div>`).join('')}</div>`;
  $$('#hSeg button').forEach((b) => (b.onclick = () => { S.healthSrc = b.dataset.k; renderHealth(); }));
}

// ------------------------------------------------------------------ research
async function renderResearch() {
  const v = $('#view');
  const [log, runs, meta] = await Promise.all([api('/api/research/log'), api('/api/runs'), api('/api/research/meta')]);
  const cfg = await api('/api/config');
  const tab = S.research.tab;
  v.innerHTML = `<div class="grid">
    <div class="card"><div class="row wrap"><span class="card-t lg">Research Lab</span><span class="card-sub">Decide before testing: register a hypothesis, then run. Every run counts toward the trial counter (${meta.trial_count} so far).</span><span class="spacer"></span>
      <span class="chip">config ${esc(cfg.version)} ${cfg.frozen ? '· frozen ✓' : '· not frozen'}</span></div>
      <div class="callout warn" style="margin-top:12px">Runs use the built-in synthetic market until a Kite or CSV history source is connected. Synthetic results show the pipeline works; they say nothing about a real edge.</div></div>
    <div class="bento">
      <div class="card span-4"><div class="card-h"><span class="card-t lg">1 · Pre-register</span></div>
        <div class="col" style="gap:10px"><div class="field"><label>Title</label><input type="text" id="rlTitle" placeholder="e.g. ORB retest baseline, NIFTY 100"/></div>
        <div class="field"><label>Hypothesis</label><textarea id="rlHyp" placeholder="What you expect and why, before seeing results"></textarea></div>
        <div class="field"><label>Parameter grid</label><input type="text" id="rlGrid" value="Target R [1.8, 2.0, 2.5] × time stop [6, 8, 10] bars"/></div>
        <div class="field"><label>Pass criteria</label><input type="text" id="rlPass" value="OOS > +0.10R; CI low > 0; PF > 1.2; DD ≤ 10%; ≥300 trades; 2× cost ≥ 0"/></div>
        <button class="btn primary" id="rlAdd">Register hypothesis</button></div></div>
      <div class="card span-8"><div class="card-h"><span class="card-t lg">2 · Run</span><span class="spacer"></span><select id="rlSel" style="width:auto;max-width:340px">${log.map((r) => `<option value="${r.id}">#${r.id} · ${esc(r.title || r.hypothesis.slice(0, 40))}</option>`).join('') || '<option value="">Register a hypothesis first</option>'}</select></div>
        <div class="row wrap" style="gap:10px">
          <button class="btn primary" data-run="backtest" data-seg="research">${icon('play')}Backtest (research window)</button>
          <button class="btn" data-run="walkforward">${icon('flask')}Walk-forward · ${meta.wf_grid.length}-variant grid</button>
          <button class="btn" data-run="ablation">${icon('layers')}Ablations ABL-01…10</button>
          <button class="btn" data-run="backtest" data-seg="holdout">${icon('lock')}Holdout (once, frozen only)</button></div>
        <p class="hint">Backtests include the 2× cost stress and a 10,000-resample bootstrap CI. Walk-forward picks the best in-sample variant per fold and reports out-of-sample only, with PBO and deflated Sharpe. The last 30 sessions are a locked holdout.</p>
        <div class="table-wrap" style="max-height:260px"><table><thead><tr><th>Run</th><th>Kind</th><th>Started</th><th>Config</th><th>Status</th><th>Summary</th><th></th></tr></thead><tbody>
        ${runs.map((r) => `<tr><td class="mono">${r.id}</td><td>${esc(r.kind)}</td><td class="mono">${new Date(r.ts * 1000).toLocaleTimeString()}</td><td class="mono">${esc(r.config_version)}</td>
          <td>${r.status === 'running' ? `<div class="bar" style="width:90px"><i style="width:${(r.progress || 0) * 100}%"></i></div>` : `<span class="chip ${r.status === 'done' ? 'accepted' : 'rejected'}">${r.status}</span>`}</td>
          <td class="hint">${esc(summ(r))}</td><td>${r.status === 'done' ? `<button class="btn sm" data-open="${r.id}">Open</button>` : ''}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">No runs yet.</td></tr>'}</tbody></table></div></div>
    </div>
    <div id="runView"></div>
    <div class="card"><div class="card-h"><span class="card-t lg">Research log</span><span class="card-sub">Holdout views are counted; a second look flags the report.</span></div>
      <div class="table-wrap"><table><thead><tr><th>#</th><th>Registered</th><th>Title</th><th>Hypothesis</th><th>Config</th><th>Last run</th><th class="r">Holdout views</th></tr></thead><tbody>
      ${log.map((r) => `<tr><td class="mono">${r.id}</td><td class="mono">${new Date(r.ts * 1000).toLocaleString()}</td><td>${esc(r.title)}</td><td style="white-space:normal;max-width:420px">${esc(r.hypothesis)}</td><td class="mono">${esc(r.config_version)}</td><td class="mono">${esc(r.run_id || '—')}</td><td class="r num ${r.holdout_views > 1 ? 'down' : ''}">${r.holdout_views}</td></tr>`).join('') || '<tr><td colspan="7" class="muted">Nothing registered yet.</td></tr>'}</tbody></table></div></div></div>`;
  $('#rlAdd').onclick = async () => {
    try { await api('/api/research/log', { method: 'POST', body: { title: $('#rlTitle').value, hypothesis: $('#rlHyp').value, grid: $('#rlGrid').value, pass_criteria: $('#rlPass').value } }); toast('Hypothesis registered', 'success'); renderResearch(); }
    catch (e) { toast(e.message, 'error'); }
  };
  $$('[data-run]').forEach((b) => (b.onclick = async () => {
    try { const r = await api('/api/research/run', { method: 'POST', body: { kind: b.dataset.run, segment: b.dataset.seg, research_log_id: +$('#rlSel').value } });
      toast(r.flag || `Run ${r.run_id} started`, r.flag ? 'error' : 'success'); S.research.open = r.run_id; renderResearch(); pollRuns(); }
    catch (e) { toast(e.message, 'error'); }
  }));
  $$('[data-open]').forEach((b) => (b.onclick = () => { S.research.open = b.dataset.open; showRun(b.dataset.open); }));
  if (S.research.open) showRun(S.research.open);
}
function summ(r) {
  const s = r.summary || {};
  if (s.error) return 'error: ' + s.error;
  if (r.kind === 'backtest') return s.trades != null ? `${s.trades} trades · ${rr(s.expectancy_r)} · PF ${fx(s.pf)} · ${s.segment}` : (s.segment || '') + (s.flag ? ' · FLAGGED' : '');
  if (r.kind === 'walkforward') return s.folds != null ? `${s.folds} folds · OOS ${rr(s.oos_exp)} · PBO ${fx(s.pbo)}` : '';
  if (r.kind === 'ablation') return s.rows ? `${s.rows} variants` : '';
  return '';
}
let pollTimer;
function pollRuns() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(async () => {
    if (S.route !== 'research') return;
    const runs = await api('/api/runs');
    if (runs.some((r) => r.status === 'running')) { renderResearch(); pollRuns(); } else renderResearch();
  }, 1500);
}
async function showRun(id) {
  const el = $('#runView'); if (!el) return;
  const r = await api('/api/runs/' + id);
  if (r.status !== 'done') { el.innerHTML = `<div class="card"><div class="card-h"><span class="card-t lg">Run ${id}</span><span class="chip">${r.status}</span></div><div class="bar"><i style="width:${(r.progress || 0) * 100}%"></i></div></div>`; return; }
  const x = r.result;
  if (r.kind === 'backtest') el.innerHTML = backtestView(r, x);
  if (r.kind === 'ablation') el.innerHTML = ablationView(x.rows);
  if (r.kind === 'walkforward') el.innerHTML = wfView(x);
}
function metricCards(m) {
  return `<div class="stat-row">${[['Trades', m.trades], ['Expectancy', rr(m.expectancy_r)], ['95% CI', `${fx(m.ci_low)} … ${fx(m.ci_high)}`], ['Win rate', pct(m.win_rate)], ['Profit factor', fx(m.profit_factor)], ['Max DD', pct(m.max_dd_pct, 2)], ['Sharpe', fx(m.sharpe)], ['Avg Cost/R', fx(m.avg_cost_to_r)]].map(([l, v]) => `<div class="stat"><div class="label">${l}</div><div class="v num">${v ?? '—'}</div></div>`).join('')}</div>`;
}
function bdTable(title, b) {
  const rows = Object.entries(b || {});
  return `<div class="card span-4"><div class="card-h"><span class="card-t">${title}</span></div><table><tbody>${rows.map(([k, v]) => `<tr><td>${STRAT[k] ? stratChip(k) : esc(k)}</td><td class="r num">${v.trades}</td><td class="r num ${cls(v.expectancy_r)}">${rr(v.expectancy_r)}</td><td class="r num">${pct(v.win_rate, 0)}</td></tr>`).join('') || '<tr><td class="muted">—</td></tr>'}</tbody></table></div>`;
}
function backtestView(r, x) {
  const m = x.metrics || {};
  return `<div class="grid"><div class="card hero"><div class="card-h"><span class="card-t lg">Backtest ${r.id}</span><span class="chip">${esc(x.segment)}</span><span class="card-sub">${esc(x.days?.join(' → '))} · config ${esc(x.config_version)} · holdout from ${esc(x.holdout_from)}</span></div>
    ${metricCards(m)}<div style="margin-top:14px">${sparkline((x.equity || []).map((e) => e.v), { h: 120 })}</div></div>
    <div class="bento"><div class="card span-5"><div class="card-h"><span class="card-t lg">§11.1 pass criteria</span></div>${(x.pass_criteria || []).map((p) => `<div class="cl-item"><span class="cl-ic ${p.pass ? 'pass' : 'fail'}">${p.pass ? '✓' : '✗'}</span><span>${esc(p.rule)}</span><span class="num">${esc(p.value)}</span></div>`).join('') || '<div class="empty">No trades</div>'}
      ${x.stress_2x ? `<div class="divider"></div><div class="hint">2× cost stress: ${x.stress_2x.trades} trades · ${rr(x.stress_2x.expectancy_r)} · PF ${fx(x.stress_2x.profit_factor)}</div>` : ''}</div>
      <div class="card span-7"><div class="card-h"><span class="card-t lg">Why setups were rejected</span></div>${Object.entries(x.rejections || {}).slice(0, 12).map(([k, n]) => { const mx = Math.max(...Object.values(x.rejections)); return `<div class="cap-row" style="grid-template-columns:220px 1fr 50px"><span class="hint" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(k)}</span><div class="bar"><i style="width:${(n / mx) * 100}%"></i></div><span class="num" style="text-align:right">${n}</span></div>`; }).join('')}</div>
      ${bdTable('By strategy', x.by_strategy)}${bdTable('By direction', x.by_direction)}${bdTable('By exit reason', x.by_exit)}${bdTable('By gap class', x.by_gap)}${bdTable('By time of day', x.by_tod)}${bdTable('By regime', x.by_regime)}</div></div>`;
}
function ablationView(rows) {
  const base = rows[0];
  const mx = Math.max(...rows.slice(1).map((r) => Math.abs(r.delta_r || 0)), 0.01);
  return `<div class="card"><div class="card-h"><span class="card-t lg">Ablation matrix</span><span class="card-sub">One rule perturbed at a time vs the frozen baseline (${base.trades} trades, ${rr(base.expectancy_r)}), with 2× cost stress</span></div>
  <div class="table-wrap"><table><thead><tr><th>ID</th><th>Perturbation</th><th class="r">Trades</th><th class="r">Expectancy</th><th style="width:22%">Δ vs baseline</th><th class="r">PF</th><th class="r">Max DD</th><th class="r">2× cost</th><th>Verdict</th></tr></thead><tbody>
  ${rows.map((r) => `<tr><td class="mono">${r.id}</td><td>${esc(r.desc)}</td><td class="r num">${r.trades}</td><td class="r num ${cls(r.expectancy_r)}">${rr(r.expectancy_r)}</td>
  <td>${r.id === 'BASE' ? '' : `<div style="position:relative;height:10px;background:var(--surface-2);border-radius:6px"><div style="position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:var(--border-strong)"></div><div style="position:absolute;top:0;bottom:0;border-radius:6px;${r.delta_r >= 0 ? `left:50%;width:${(r.delta_r / mx) * 50}%;background:var(--up)` : `right:50%;width:${(-r.delta_r / mx) * 50}%;background:var(--down)`}"></div></div>`}</td>
  <td class="r num">${fx(r.profit_factor)}</td><td class="r num">${pct(r.max_dd_pct, 2)}</td><td class="r num ${cls(r.stress_exp_r)}">${rr(r.stress_exp_r)}</td><td>${r.verdict ? `<span class="chip ${/keep/.test(r.verdict) ? 'accepted' : ''}">${esc(r.verdict)}</span>` : ''}</td></tr>`).join('')}</tbody></table></div></div>`;
}
function wfView(x) {
  const m = x.oos_metrics || {};
  const ts = [...new Set(x.heatmap.map((h) => h.time_stop_bars))], tr = [...new Set(x.heatmap.map((h) => h.target_r))];
  const cell = (h) => { const v = h.exp; const a = Math.min(1, Math.abs(v) / 0.3); return `<div style="background:${v >= 0 ? `rgba(47,214,143,${0.12 + a * 0.6})` : `rgba(255,90,110,${0.12 + a * 0.6})`}">${rr(v)}<div class="hint">${h.n} tr</div></div>`; };
  return `<div class="grid"><div class="card hero"><div class="card-h"><span class="card-t lg">Walk-forward (out-of-sample only)</span><span class="card-sub">${esc(x.research_range.join(' → '))} · holdout locked from ${esc(x.holdout_locked_from)} · ${x.trial_count} trials</span></div>
    ${metricCards(m)}<div class="stat-row" style="margin-top:12px"><div class="stat"><div class="label">PBO</div><div class="v num ${x.pbo > 0.5 ? 'down' : 'up'}">${fx(x.pbo)}</div></div><div class="stat"><div class="label">Deflated Sharpe (prob.)</div><div class="v num">${fx(x.dsr?.dsr)}</div></div><div class="stat"><div class="label">Profitable OOS windows</div><div class="v num">${pct(x.profitable_windows_pct, 0)}</div></div></div></div>
    <div class="bento"><div class="card span-7"><div class="card-h"><span class="card-t lg">Folds</span></div><div class="table-wrap"><table><thead><tr><th>In-sample</th><th>Out-of-sample</th><th>Chosen variant</th><th class="r">IS exp</th><th class="r">OOS exp</th><th class="r">OOS trades</th></tr></thead><tbody>
      ${x.folds.map((f) => `<tr><td class="mono">${f.is[0].slice(5)} → ${f.is[1].slice(5)}</td><td class="mono">${f.oos[0].slice(5)} → ${f.oos[1].slice(5)}</td><td>${f.best.target_r}R · ${f.best.time_stop_bars} bars</td><td class="r num">${rr(f.is_exp)}</td><td class="r num ${cls(f.oos_exp)}">${rr(f.oos_exp)}</td><td class="r num">${f.oos_trades}</td></tr>`).join('')}</tbody></table></div></div>
    <div class="card span-5"><div class="card-h"><span class="card-t lg">Sensitivity heatmap</span><span class="card-sub">look for a plateau, not a peak</span></div>
      <div class="heat" style="grid-template-columns:70px repeat(${ts.length},1fr)"><div></div>${ts.map((t) => `<div class="hint">${t} bars</div>`).join('')}
      ${tr.map((t) => `<div class="hint" style="display:grid;place-items:center">${t}R</div>${ts.map((b) => cell(x.heatmap.find((h) => h.target_r === t && h.time_stop_bars === b))).join('')}`).join('')}</div></div></div></div>`;
}

// ------------------------------------------------------------------ premarket
function renderPremarket() {
  const s = S.state, v = $('#view');
  if ($('#plNote') && document.activeElement === $('#plNote')) return;
  const cl = s.checklist || [];
  const fails = cl.filter((c) => c.status === 'fail');
  v.innerHTML = `<div class="bento">
    <div class="card span-7"><div class="card-h"><span class="card-t lg">Pre-market checklist</span><span class="spacer"></span><span class="pill ${fails.length ? 'bad' : 'ok'}">${fails.length ? fails.length + ' blocking' : 'Ready'}</span></div>
      ${cl.map((c) => `<div class="cl-item"><span class="cl-ic ${c.status}">${{ pass: '✓', warn: '!', fail: '✗', override: '↷' }[c.status]}</span><div><div style="font-weight:600">${esc(c.label)}</div><div class="hint">${esc(c.detail)}</div></div>
        ${c.status === 'fail' ? (c.id === 'frozen_config' ? `<button class="btn sm primary" id="plFreeze">Freeze &amp; sign off</button> <button class="btn sm ghost" data-ovr="${c.id}">Override</button>` : `<button class="btn sm" data-ovr="${c.id}">Override</button>`) : ''}</div>`).join('')}
      <div class="row" style="margin-top:14px"><input type="text" id="plNote" placeholder="Override note (logged)" style="max-width:320px"/><span class="spacer"></span><button class="btn primary" id="plStart" ${fails.length && !(fails.length === 1 && fails[0].id === 'frozen_config') ? 'disabled' : ''}>${icon('play')}Start paper trading</button></div></div>
    <div class="card span-5"><div class="card-h"><span class="card-t lg">Startup reconciliation</span></div>
      ${s.reconcile?.length ? `<div class="callout warn">The engine restarted with ${s.reconcile.length} persisted open position(s). New entries stay blocked until you confirm these are flat at the broker (paper: treated as closed).</div>
        <div class="table-wrap" style="margin:12px 0"><table><tbody>${s.reconcile.map((p) => `<tr><td class="sym">${esc(p.symbol)}</td><td>${dirChip(p.direction)}</td><td class="r num">${p.qty}</td><td class="r num">${px(p.entry)}</td></tr>`).join('')}</tbody></table></div>
        <button class="btn primary" id="recBtn">Confirm reconciliation</button>` : '<div class="empty">✓ No persisted positions. Nothing to reconcile.</div>'}
      <div class="divider"></div><div class="card-t">Manual flatten runbook</div>
      <ol class="hint" style="padding-left:18px;margin:8px 0 0"><li>Press KILL (or K) to block entries and flatten paper positions.</li><li>If the engine is down: open Kite → Positions → exit each MIS position.</li><li>Confirm zero open positions and pending orders in Kite.</li><li>Record what happened in Logs before resetting the kill switch.</li></ol></div></div>`;
  $$('[data-ovr]').forEach((b) => (b.onclick = () => { const note = $('#plNote').value.trim(); if (!note) { toast('Add an override note first (it is logged)', 'error'); $('#plNote').focus(); return; } cmd('override', { item: b.dataset.ovr, note }, 'Override logged'); }));
  $('#plStart').onclick = startFlow;
  const pf = $('#plFreeze'); pf && (pf.onclick = () => freezeModal({}));
  const rb = $('#recBtn'); rb && (rb.onclick = () => cmd('confirm_reconcile', {}, 'Reconciliation confirmed'));
}

// ------------------------------------------------------------------ settings
const FIELD_META = {
  orb_breakout: ['Strategy A1 · ORB Breakout-Close', { enabled: 'Enabled', or_width_min_atr: 'OR width min (× 14d ATR)', or_width_max_atr: 'OR width max (× 14d ATR)', rvol_min: 'Time-of-day RVOL >', stop_buffer_atr: 'Stop buffer (× 5m ATR)' }],
  orb_retest: ['Strategy A2 · ORB Retest', { enabled: 'Enabled', or_width_min_atr: 'OR width min', or_width_max_atr: 'OR width max', rvol_min: 'Breakout RVOL >', retest_tol_atr: 'Retest tolerance (× 5m ATR)', retest_expiry_bars: 'Setup expiry (bars)', stop_buffer_atr: 'Stop buffer (× 5m ATR)' }],
  vwap: ['Strategy B · VWAP Pullback', { enabled: 'Enabled', impulse_atr: 'Prior impulse ≥ (× 5m ATR)', pullback_min_bars: 'Pullback min bars', pullback_max_bars: 'Pullback max bars', vol_contraction: 'Volume contraction ≤', stop_buffer_atr: 'Stop buffer (× 5m ATR)' }],
  filters: ['Filters (ablation toggles)', { use_vwap: 'VWAP alignment (ABL-02)', use_ema: 'EMA 20/50 trend (ABL-03)', use_index_align: 'NIFTY alignment (ABL-04)', use_or_width: 'OR width band (ABL-05)', block_extreme_gap: 'Block extreme gaps (ABL-06)', use_tod_rvol: 'Time-of-day RVOL (ABL-01)', regime_gating: 'Regime gating (ABL-08)', allow_shorts: 'Shorts (F&O universe, paper only)' }],
  exits: ['Exits', { target_r: 'Target (R)', mode: 'Exit mode', time_stop_enabled: 'Time stop (ABL-07)', time_stop_bars: 'Time stop bars', time_stop_min_r: 'Time stop min R', breakeven_at_r: 'Breakeven at (R)', partial_at_r: 'Partial at (R)', trail_atr: 'Trail (× 5m ATR)' }],
  risk: ['Risk & position sizing', { starting_equity: 'Paper equity (₹)', risk_per_trade_pct: 'Risk / trade (%)', daily_loss_pct: 'Daily loss limit (%)', weekly_loss_pct: 'Weekly loss (%)', monthly_loss_pct: 'Monthly loss (%)', dd_derisk_pct: 'De-risk at drawdown (%)', max_positions: 'Max open/pending', max_trades_day: 'Max trades/day', max_aggregate_risk_pct: 'Aggregate risk cap (%) †', gap_allowance_atr: 'Gap allowance (× daily ATR)', max_notional_pct: 'Notional / position (%)', max_gross_pct: 'Gross exposure (%)', max_per_sector: 'Max per sector', max_same_direction: 'Max same direction', cooldown_bars: 'Post-stop cooldown (bars)', stop_min_atr: 'Stop min (× ATR)', stop_max_atr: 'Stop max (× ATR) †', stop_max_pct: 'Stop max (% price)', cost_to_r_max: 'Cost-to-R gate ≤ †', participation_pct: 'Participation cap (%)', giveback_enabled: 'Profit give-back stop' }],
  costs: ['Costs & slippage', { brokerage_pct: 'Brokerage (%)', brokerage_cap: 'Brokerage cap (₹/order)', stt_sell_pct: 'STT sell (%)', exch_txn_pct: 'Exchange txn (%)', stamp_buy_pct: 'Stamp buy (%)', gst_pct: 'GST (%)', slip_k: 'Slippage k', breakout_mult: 'Breakout slip ×', window_exit_mult: 'Window exit slip ×' }],
  score: ['Candidate score weights', { w_rvol: 'w1 · RVOL', w_trend: 'w2 · trend', w_net_r: 'w3 · E[net R]', w_cost: 'w4 · Cost/R', w_spread: 'w5 · spread' }],
};
async function renderSettings() {
  const v = $('#view');
  const c = await api('/api/config');
  const cfg = c.config;
  const field = (sec, k, label) => {
    const val = cfg[sec][k];
    if (typeof val === 'boolean') return `<div class="field"><label>${label}</label><label class="switch"><input type="checkbox" data-sec="${sec}" data-k="${k}" ${val ? 'checked' : ''}/><span></span></label></div>`;
    if (k === 'mode') return `<div class="field"><label>${label}</label><select data-sec="${sec}" data-k="${k}">${['FIXED', 'BREAKEVEN', 'PARTIAL_TRAIL'].map((m) => `<option ${m === val ? 'selected' : ''}>${m}</option>`).join('')}</select><small>Variants stay ablation-gated (ABL-10)</small></div>`;
    return `<div class="field"><label>${label}</label><input type="number" step="any" data-sec="${sec}" data-k="${k}" value="${val}"/></div>`;
  };
  v.innerHTML = `<div class="grid">
    <div class="card hero"><div class="row wrap"><div class="col" style="gap:2px"><span class="card-t lg">Strategy & risk configuration</span><span class="hint">Version <span class="mono">${esc(c.version)}</span> · ${c.frozen ? `<span class="up">frozen & signed off by ${esc(c.signed_off_by)}</span>` : '<span class="warn-t">not frozen: paper start needs a frozen config or a logged override</span>'}</span></div>
      <span class="spacer"></span><select id="preset" style="width:auto"><option value="">Load preset…</option>${Object.entries(c.presets).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select>
      <button class="btn" id="saveCfg">Save changes</button><button class="btn primary" id="freezeCfg" ${c.frozen ? 'disabled' : ''}>Freeze & sign off</button></div>
      <p class="hint" style="margin:10px 0 0">Values marked † in the spec are starting points to test, not proven optima. After saving, apply to the running engine with “Reload in engine” (only when flat).</p></div>
    ${Object.entries(FIELD_META).map(([sec, [title, fields]]) => `<fieldset class="card"><legend>${title}</legend><div class="form-grid">${Object.entries(fields).map(([k, l]) => field(sec, k, l)).join('')}</div></fieldset>`).join('')}
    <fieldset class="card"><legend>Session (NSE, effective 7 Dec 2026)</legend><div class="form-grid">${Object.entries(cfg.session).map(([k, val]) => `<div class="field"><label>${k}</label><input type="text" value="${val}" disabled/></div>`).join('')}</div><p class="hint">Continuous session 09:15–15:30 IST; closing auction 15:30–15:40 and post-close are excluded from bars and VWAP.</p></fieldset>
    <fieldset class="card"><legend>Live order placement (Phase P7)</legend><div class="row"><label class="switch"><input type="checkbox" disabled/><span></span></label><div><b>Off</b> · locked in this build. <span class="hint">Needs a separate P7 spec, §11.2 paper gates, SEBI retail-algo controls and broker sign-off. See <a href="#live">Go Live</a>.</span></div></div></fieldset>
    <div class="row"><button class="btn" id="reloadEng">Reload in engine</button><button class="btn ghost" id="resetPaper">Reset paper ledger…</button></div></div>`;
  const collect = () => {
    const patch = {};
    $$('[data-sec]').forEach((el) => { const s = el.dataset.sec, k = el.dataset.k; patch[s] = patch[s] || {}; patch[s][k] = el.type === 'checkbox' ? el.checked : el.tagName === 'SELECT' ? el.value : Number(el.value); });
    return patch;
  };
  $('#saveCfg').onclick = async () => {
    try { const r = await api('/api/config', { method: 'PUT', body: { patch: collect() } });
      toast(r.version === c.version ? 'No changes' : `Saved as config ${r.version}${r.frozen ? '' : ' · freeze it before paper trading'}`, 'success');
      api('/api/command', { method: 'POST', body: { cmd: 'reload_config' } }).catch(() => {});
      renderSettings(); } catch (e) { toast(e.message, 'error'); } };
  $('#preset').onchange = async (e) => { if (!e.target.value) return; try { const r = await api('/api/config', { method: 'PUT', body: { preset: e.target.value } }); toast('Preset loaded · config ' + r.version, 'success'); renderSettings(); } catch (err) { toast(err.message, 'error'); } };
  $('#freezeCfg').onclick = () => freezeModal({ after: renderSettings });
  $('#reloadEng').onclick = () => cmd('reload_config', {}, 'Engine reloaded config');
  $('#resetPaper').onclick = () => modal(`<h3>Reset paper ledger?</h3><p class="hint">Deletes paper trades and logs, and restarts the replay. Backtest runs are kept.</p><div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn ghost" data-x>Cancel</button><button class="btn primary" id="go">Reset</button></div>`,
    (o, close) => { $('[data-x]', o).onclick = close; $('#go', o).onclick = async () => { await cmd('reset_paper', {}, 'Paper ledger reset'); close(); }; });
}

// ------------------------------------------------------------------ logs
async function renderLogs() {
  const v = $('#view');
  const lvl = S.logLevel || '';
  const [ev, ke] = await Promise.all([api('/api/events?limit=400' + (lvl ? '&level=' + lvl : '')), api('/api/kill_events')]);
  v.innerHTML = `<div class="bento"><div class="card span-8"><div class="card-h"><span class="card-t lg">Event log</span><span class="spacer"></span><div class="seg" id="lvSeg">${['', 'info', 'success', 'warning', 'critical'].map((k) => `<button data-k="${k}" class="${lvl === k ? 'on' : ''}">${k || 'all'}</button>`).join('')}</div></div>
    <div class="feed" style="max-height:70vh">${ev.map((e) => feedItem(e)).join('') || '<div class="empty">No events.</div>'}</div></div>
    <div class="card span-4"><div class="card-h"><span class="card-t lg">Kill-switch audit</span></div>${ke.length ? ke.map((k) => `<div class="cl-item"><span class="cl-ic ${k.action === 'trip' ? 'fail' : 'pass'}">${k.action === 'trip' ? '⚡' : '↺'}</span><div><div style="font-weight:600">${esc(k.action === 'trip' ? 'Tripped' : 'Reset')}: ${esc(k.reason)}</div><div class="hint mono">${esc(k.ts)}${k.typed_reset ? ' · typed “' + esc(k.typed_reset) + '”' : ''}</div></div></div>`).join('') : '<div class="empty">No trips recorded.</div>'}
    <div class="divider"></div><div class="card-t">Engine</div><div class="hint" style="margin-top:6px">Heartbeat age ${fx(S.state.heartbeat_age, 1)}s · errors/min ${S.state.errors_per_min ?? 0} · push alerts ${S.state.push_configured ? 'on (Telegram)' : 'off: set EDGE_TELEGRAM_TOKEN / EDGE_TELEGRAM_CHAT'}</div></div></div>`;
  $$('#lvSeg button').forEach((b) => (b.onclick = () => { S.logLevel = b.dataset.k; renderLogs(); }));
}

// ------------------------------------------------------------------ live
async function renderLive() {
  const v = $('#view');
  const l = await api('/api/live');
  v.innerHTML = `<div class="bento"><div class="card span-5"><div class="lock-hero">${icon('lock')}<h2 style="margin:12px 0 4px">Live trading is locked</h2>
    <p class="hint" style="max-width:380px">This build simulates every order. Real order placement is Phase P7 and needs all gates below, a separate P7 spec and your explicit go-ahead. Nothing here can send an order.</p>
    <div class="col" style="margin-top:12px;text-align:left;width:100%">${Object.entries(l.gateway).map(([k, val]) => `<div class="row"><span class="cl-ic ${val ? 'pass' : 'fail'}" style="width:22px;height:22px">${val ? '✓' : '✗'}</span><span class="mono">${esc(k)}</span></div>`).join('')}</div></div></div>
    <div class="card span-7"><div class="card-h"><span class="card-t lg">Promotion gates (§11.2, §14)</span></div>${l.gates.map((g) => `<div class="cl-item"><span class="cl-ic ${g.pass ? 'pass' : 'fail'}">${g.pass ? '✓' : '✗'}</span><div><div style="font-weight:600">${esc(g.gate)}</div><div class="hint">${esc(g.detail)}</div></div></div>`).join('')}
    <div class="divider"></div><div class="row"><span class="card-t">Kite Connect data</span><span class="chip ${l.kite.ok ? 'accepted' : ''}">${esc(l.kite.detail)}</span></div>
    <p class="hint">Kite is used for market data only. Your API key, secret and daily token stay in a private file on this Mac (or environment variables), never in the database, logs or GitHub. Set them up on <a href="#data">Market Data</a>. Initial live sizing would start at 25% of validated risk, long-only.</p></div></div>`;
}

// ------------------------------------------------------------------ market data (Kite)
function kiteLiveHtml(k, s) {
  const l = s.live || k.live || {};
  const on = s.feed_mode === 'kite';
  const age = l.last_tick_age;
  const row = (label, val, ok) => `<div class="cl-item"><span class="cl-ic ${ok == null ? 'warn' : ok ? 'pass' : 'fail'}">${ok == null ? '·' : ok ? '✓' : '✗'}</span><div><div style="font-weight:600">${label}</div><div class="hint">${val}</div></div></div>`;
  if (!on) return `<div class="empty">The engine is on the mock replay feed. Switch to <b>Kite live</b> once you are logged in.</div>`;
  return row('Kite session', k.logged_in ? `Logged in as ${esc(k.user_name || k.user_id || '')}` : esc(k.detail), k.logged_in)
    + row('History warm-up & instruments', { idle: 'waiting for login', warming: 'Loading ~45 days of 5-minute history (takes 1–2 minutes)…', ready: `${l.symbols} stocks + NIFTY 50 resolved${(l.missing || []).length ? ' · skipped: ' + esc(l.missing.join(', ')) : ''}`, error: esc(l.error || 'failed') }[l.status] || esc(l.status || '—'), l.status === 'ready' ? true : l.status === 'warming' || l.status === 'idle' ? null : false)
    + row('WebSocket stream', l.ws_connected ? `Connected · ${inr.format(l.ticks || 0)} ticks · last tick ${age == null ? '—' : fx(age, 1) + 's ago'}${l.reconnects ? ' · ' + l.reconnects + ' reconnects' : ''}` : esc(l.ws_error || (l.status === 'ready' ? 'connecting…' : 'not started')), l.ws_connected ? true : l.status === 'ready' ? false : null)
    + (l.live_from ? row('Bars', `Built from live ticks from ${tm(l.live_from)} IST; earlier bars today come from Kite history`, true) : '')
    + (Object.keys(l.renamed || {}).length ? `<p class="hint">Renamed on NSE: ${Object.entries(l.renamed).map(([a, b]) => esc(a) + ' → ' + esc(b)).join(', ')}</p>` : '');
}
function updateDataLive() {
  const el = $('#kiteLive');
  if (el && S.kite) el.innerHTML = kiteLiveHtml(S.kite, S.state);
  const p = $('#feedNow'); if (p) p.textContent = S.state.feed_mode === 'kite' ? 'Kite live' : 'Mock replay';
}
async function renderData() {
  const v = $('#view');
  const k = (S.kite = await api('/api/kite/status'));
  const s = S.state;
  const step = (n, done, title, body) => `<div class="cl-item"><span class="cl-ic ${done ? 'pass' : 'warn'}">${done ? '✓' : n}</span><div style="flex:1"><div style="font-weight:600">${title}</div><div class="hint">${body}</div></div></div>`;
  v.innerHTML = `<div class="bento">
    <div class="card span-7"><div class="card-h"><span class="card-t lg">Connect Zerodha Kite (market data only)</span><span class="spacer"></span><span class="pill ${k.logged_in ? 'ok' : 'info'}"><span class="dot ${k.logged_in ? 'live' : ''}"></span>${k.logged_in ? 'Logged in today' : 'Not connected'}</span></div>
      ${step(1, !!k.api_key, 'Create a Kite Connect app', `On <a href="https://developers.kite.trade" target="_blank" rel="noopener">developers.kite.trade</a> create an app on the <b>Connect</b> plan (live data + history). Set its <b>Redirect URL</b> to:
        <div class="row" style="margin-top:6px"><input type="text" readonly value="${esc(k.redirect_url)}" class="mono" id="redir" style="max-width:380px"/><button class="btn sm" id="copyRedir">Copy</button></div>`)}
      ${step(2, !!k.api_key && k.has_secret, 'Save the API key and secret on this Mac', `Stored in a private file (permissions 600) at <span class="mono">${esc(k.secrets_file)}</span>. Never in the database, logs or GitHub.
        <div class="form-grid" style="margin-top:8px;grid-template-columns:1fr 1fr"><div class="field"><label>API key ${k.api_key ? `<span class="muted mono">(saved: ${esc(k.api_key)})</span>` : ''}</label><input type="text" id="kKey" autocomplete="off" spellcheck="false" placeholder="${k.api_key ? 'leave blank to keep' : 'api_key'}"/></div>
        <div class="field"><label>API secret ${k.has_secret ? '<span class="muted">(saved)</span>' : ''}</label><input type="password" id="kSecret" autocomplete="new-password" placeholder="${k.has_secret ? 'leave blank to keep' : 'api_secret'}"/></div></div>
        <div class="row" style="margin-top:8px"><button class="btn" id="kSave">Save on this Mac</button>${k.from_env.length ? `<span class="hint">Using environment variables: ${esc(k.from_env.join(', '))}</span>` : ''}</div>`)}
      ${step(3, k.logged_in, 'Log in to Kite (every trading day)', `Kite tokens expire at 06:00 IST, so log in once each morning before 09:10. ${k.logged_in ? `Logged in as <b>${esc(k.user_name || k.user_id)}</b>.` : ''}
        <div class="row" style="margin-top:8px"><a class="btn primary" id="kLogin" href="/api/kite/login" ${k.api_key && k.has_secret ? '' : 'aria-disabled="true" style="pointer-events:none;opacity:.5"'}>${icon('bolt')}Log in to Kite</a>${k.logged_in ? '<button class="btn ghost" id="kLogout">Log out</button>' : ''}</div>`)}
      ${step(4, s.feed_mode === 'kite', 'Switch the engine to Kite live data', `Paper trading then runs on the real NSE session (09:15–15:30 IST) with simulated fills. Trades go to the separate <b>Paper</b> ledger; mock replay trades stay in the <b>Replay</b> ledger.
        <div class="row" style="margin-top:8px"><div class="seg" id="feedSeg"><button data-k="mock" class="${s.feed_mode !== 'kite' ? 'on' : ''}">Mock replay</button><button data-k="kite" class="${s.feed_mode === 'kite' ? 'on' : ''}">Kite live</button></div><span class="hint">Now: <b id="feedNow"></b></span>
        ${s.feed_mode === 'kite' ? '<button class="btn sm ghost" id="kReconnect">Reconnect</button>' : ''}</div>`)}
      ${k.websockets_installed ? '' : '<div class="callout warn" style="margin-top:10px">The <span class="mono">websockets</span> package is missing. Restart the app with <span class="mono">./run.sh</span> to install it.</div>'}
    </div>
    <div class="card span-5"><div class="card-h"><span class="card-t lg">Live feed status</span></div><div id="kiteLive"></div>
      <div class="divider"></div><div class="card-t">Good to know</div>
      <ul class="hint" style="padding-left:18px;margin:8px 0 0"><li>Kite Connect costs ₹500/month per app; the free Personal plan has no market data.</li>
      <li>The app never places orders through Kite. Live orders stay locked (Phase P7).</li>
      <li>Starting mid-day is fine: earlier bars are back-filled from Kite history.</li>
      <li>Keep the Mac awake and online during market hours; stale data trips the kill switch.</li></ul></div></div>`;
  updateDataLive();
  $('#copyRedir').onclick = async () => { try { await navigator.clipboard.writeText(k.redirect_url); toast('Redirect URL copied', 'success'); } catch (e) { $('#redir').select(); } };
  $('#kSave').onclick = async () => {
    const api_key = $('#kKey').value.trim(), api_secret = $('#kSecret').value.trim();
    try { await api('/api/kite/credentials', { method: 'POST', body: { api_key, api_secret } }); $('#kSecret').value = ''; toast('Saved on this Mac', 'success'); renderData(); }
    catch (e) { toast(e.message, 'error'); }
  };
  const lo = $('#kLogout'); lo && (lo.onclick = async () => { await api('/api/kite/logout', { method: 'POST' }); toast('Logged out of Kite', 'success'); renderData(); });
  const rc = $('#kReconnect'); rc && (rc.onclick = () => cmd('kite_reconnect', {}, 'Reconnecting to Kite…'));
  $$('#feedSeg button').forEach((b) => (b.onclick = async () => {
    if (b.dataset.k === S.state.feed_mode) return;
    if (b.dataset.k === 'kite' && !k.logged_in) { toast('Log in to Kite first (step 3)', 'error'); return; }
    try { await cmd('set_feed', { feed: b.dataset.k }, b.dataset.k === 'kite' ? 'Switched to Kite live data · warming up…' : 'Switched to mock replay'); S.ledger = null; setTimeout(renderData, 800); } catch (e) {}
  }));
}

// ------------------------------------------------------------------ quit
function quitModal() {
  const n = (S.state.positions || []).length;
  modal(`<h3>Quit IntraDay Edge?</h3><p class="hint">Stops the trading engine and this web app. ${n ? `<b>${n} open paper position(s)</b> will not be managed while it is stopped; on restart you will be asked to reconcile them.` : 'No positions are open.'}
    Start it again by double-clicking <span class="mono">Start IntraDay Edge.command</span>.</p>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn ghost" data-x>Cancel</button><button class="btn danger" id="go">${icon('power')}Quit</button></div>`,
  (o, close) => { $('[data-x]', o).onclick = close; $('#go', o).onclick = async () => {
    try { await api('/api/shutdown', { method: 'POST' }); } catch (e) {}
    close(); S.quit = true;
    document.body.innerHTML = `<div style="display:grid;place-items:center;height:100vh;text-align:center;font-family:var(--font, system-ui)"><div><h2>IntraDay Edge has stopped</h2>
      <p class="hint">You can close this tab. To start again, double-click <span class="mono">Start IntraDay Edge.command</span> in the app folder.</p></div></div>`;
  }; });
}
document.addEventListener('click', (e) => { if (e.target.closest('[data-quit]')) quitModal(); });

// ------------------------------------------------------------------ palette & keys
function palette() {
  const items = [...ROUTES.map((r) => ({ label: r.title, hint: 'Go to', run: () => (location.hash = '#' + r.id) })),
    { label: 'Start paper trading', hint: 'Action', run: startFlow }, { label: 'Pause engine', hint: 'Action', run: () => cmd('pause', {}, 'Paused') },
    { label: 'Trip kill switch', hint: 'Action', run: killModal }, { label: 'Quit IntraDay Edge (stop engine & UI)', hint: 'Action', run: quitModal }, { label: 'Toggle light / dark theme', hint: 'Action', run: toggleTheme },
    { label: 'Download paper P&L CSV', hint: 'Export', run: () => (location.href = '/api/trades.csv?ledger=' + (S.state.ledger || 'replay')) }];
  const o = document.createElement('div');
  o.className = 'overlay';
  o.innerHTML = `<div class="palette"><input type="text" placeholder="Type a page, action or symbol…" autofocus/><div class="palette-list"></div></div>`;
  document.body.appendChild(o);
  const inp = $('input', o), list = $('.palette-list', o);
  let sel = 0, cur = [];
  const draw = () => {
    const q = inp.value.toLowerCase();
    const syms = (S.symbols || []).filter((s) => q && s.symbol.toLowerCase().includes(q)).slice(0, 6).map((s) => ({ label: s.symbol + ' chart', hint: s.sector, run: () => { S.chartSym = s.symbol; location.hash = '#charts'; if (S.route === 'charts') renderCharts(); } }));
    cur = [...items.filter((i) => i.label.toLowerCase().includes(q)), ...syms];
    sel = Math.min(sel, cur.length - 1);
    list.innerHTML = cur.map((i, k) => `<div class="palette-item ${k === sel ? 'sel' : ''}" data-k="${k}">${esc(i.label)}<span class="muted">${esc(i.hint)}</span></div>`).join('') || '<div class="empty">No matches</div>';
    $$('.palette-item', list).forEach((el) => (el.onclick = () => { o.remove(); cur[+el.dataset.k].run(); }));
  };
  inp.oninput = () => { sel = 0; draw(); };
  inp.onkeydown = (e) => {
    if (e.key === 'ArrowDown') { sel = Math.min(cur.length - 1, sel + 1); draw(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { sel = Math.max(0, sel - 1); draw(); e.preventDefault(); }
    if (e.key === 'Enter' && cur[sel]) { o.remove(); cur[sel].run(); }
    if (e.key === 'Escape') o.remove();
  };
  o.addEventListener('mousedown', (e) => { if (e.target === o) o.remove(); });
  draw(); inp.focus();
}
function toggleTheme() {
  S.theme = S.theme === 'dark' ? 'light' : 'dark';
  localStorage.theme = S.theme; document.documentElement.dataset.theme = S.theme;
  $('#themeBtn').innerHTML = icon(S.theme === 'dark' ? 'moon' : 'sun');
  if (S.route === 'charts') renderCharts();
}
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); palette(); return; }
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName) || $('.overlay')) return;
  if (e.key === 'k' || e.key === 'K') killModal();
  const n = parseInt(e.key, 10); if (n >= 1 && n <= 9) location.hash = '#' + ROUTES[n - 1].id;
});

// ------------------------------------------------------------------ router
const PAGES = { dashboard: renderDashboard, scanner: renderScanner, charts: renderCharts, positions: renderPositions, journal: renderJournal, health: renderHealth,
  research: renderResearch, premarket: renderPremarket, settings: renderSettings, logs: renderLogs, live: renderLive, data: renderData };
function route() {
  const id = (location.hash || '#dashboard').slice(1);
  S.route = PAGES[id] ? id : 'dashboard';
  if (S.route !== 'charts' && chart) { chart.remove(); chart = candle = null; }
  $('#pageTitle').textContent = ROUTES.find((r) => r.id === S.route).title;
  renderNav();
  $('.content').scrollTop = 0;
  $('#view').classList.remove('live');
  Promise.resolve(PAGES[S.route]()).catch((e) => toast(e.message, 'error'));
}
async function refreshEvents() {
  try { S.events = await api('/api/events?limit=30'); } catch (e) {}
  setTimeout(refreshEvents, 2500);
}
window.addEventListener('hashchange', route);
$('#searchTrigger').onclick = palette;
$('#themeBtn').onclick = toggleTheme;
$('#themeBtn').innerHTML = icon(S.theme === 'dark' ? 'moon' : 'sun');
$('#killBtn').onclick = killModal;
api('/api/symbols').then((s) => (S.symbols = s));
route();
connect();
refreshEvents();
