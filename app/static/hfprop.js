import {createMap} from "./map.js";
import {createCompass} from "./compass.js";
import {$, el, age, clockTime, compact, STATUS, TREND, meter} from "./util.js";

const BANDS = [160, 80, 60, 40, 30, 20, 17, 15, 12, 10];
const KEY = "hfprop.settings.v1", SNAP = "hfprop.snapshot.v1";
const DX_KM = 3000, LOST_AFTER = 180;
const params = new URLSearchParams(location.search);

const read = key => { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode */ } };

let cfg = {callsign: "M0CKE", locator: "IO92VU", monitored_squares: ["IO92"], version: ""};
const DEFAULTS = {callsign: "", locator: "", bands: BANDS, tz: "utc", theme: "night", brightness: 100, refresh: 60, hours: "6", scope: "all"};
let settings = {...DEFAULTS, ...(read(KEY) || {})};
if (!Array.isArray(settings.bands) || !settings.bands.length) settings.bands = BANDS;

const state = {live: null, forecast: null, band: null, region: null, receivedAt: 0, skew: 0, failures: 0};
const station = () => ({call: settings.callsign || cfg.callsign, locator: settings.locator || cfg.locator});
const nowMs = () => Date.now() + state.skew;       // server time, so a wrong PC clock cannot hide stale data
const hhmm = iso => clockTime(iso, settings.tz);
const serverAge = iso => iso ? Math.max(0, (nowMs() - Date.parse(iso)) / 1000) : null;
const shown = band => settings.bands.includes(band) && (state.band === null || state.band === band);

const map = createMap($("map"), pickRegion, on => { $("btn-world").hidden = !on; });
$("btn-world").onclick = () => map.reset();
const compass = createCompass($("compass"), pickRegion);

// ---- selection: the map, compass and tables all read the same two values ----
function pickRegion(code) { state.region = state.region === code ? null : code; draw(); }
function pickBand(band) { state.band = state.band === band ? null : band; draw(); }
$("btn-clear").onclick = () => { state.band = null; draw(); };

function evidenceText(r) {
  if (r.count_unknown) return `${r.sources.join(" and ")}, count not given`;
  return [r.wspr && `WSPR ${compact(r.wspr)}`, r.rbn && `CW ${compact(r.rbn)}`].filter(Boolean).join(", ") || "None";
}

function drawBands() {
  const box = $("bands"), list = state.live.bands.filter(b => settings.bands.includes(b.band));
  box.style.setProperty("--n", list.length);
  const hadFocus = document.activeElement?.dataset?.band;
  box.replaceChildren(...list.map(b => {
    const btn = el("button", `band ${b.status}${b.stale ? " stale" : ""}`);
    btn.type = "button"; btn.dataset.band = b.band; btn.setAttribute("aria-pressed", state.band === b.band);
    btn.onclick = () => pickBand(b.band);
    const mtr = el("span", "mtr", b.band); mtr.append(el("small", "", " m"));
    const head = el("div", "head"); head.append(mtr, el("span", "st", STATUS[b.status]));
    btn.append(head, meter(b.status === "unavailable" || b.status === "none" ? 0 : b.score));
    const t = b.best;
    if (t) {
      btn.append(el("div", "to", t.name));
      const hd = el("div", "hd", t.near ? "Local" : `${t.bearing}° ${t.compass}`);
      hd.append(el("span", b.trend, TREND[b.trend])); btn.append(hd);
      // The strongest region is often Europe, so distant paths get their own line and rating.
      const far = b.dx && b.dx.region !== t.region ? b.dx : null;
      const line = el("div", "ev far", t.distance_km >= DX_KM ? "Beyond 3,000 km" : far ? `DX ${far.name} ${far.bearing}°` : b.heard ? `DX ${regionName(b.heard.region)} ${b.heard.bearing}°` : "No DX heard");
      if (far) line.append(el("i", far.status)); btn.append(line);
    } else if (b.heard) {
      btn.append(el("div", "to", `${regionName(b.heard.region)}, heard once or more`), el("div", "hd", `${b.heard.bearing}° ${b.heard.compass}`));
    } else btn.append(el("div", "msg", b.note));
    if (b.stale) { const e = el("div", "ev"); e.append(el("span", "tag", "Stale")); btn.append(e); }
    else if (t || b.heard) btn.append(el("div", "ev", evidenceText(b)), el("div", "ev", `${cap(b.confidence || "no")} confidence`));
    return btn;
  }));
  if (hadFocus) box.querySelector(`[data-band="${hadFocus}"]`)?.focus();
}
const cap = s => s[0].toUpperCase() + s.slice(1);
const regionName = code => state.live.regions.find(r => r.code === code)?.name || "Unmapped area";

/** Strongest visible evidence for each region. */
function directions() {
  const out = [];
  for (const r of state.live.regions) {
    const row = r.bands.find(x => x.count > 0 && shown(x.band));
    if (row) out.push({...r, row});
  }
  return out.sort((a, b) => b.row.score - a.row.score);
}

function clickable(tr, code) {
  tr.tabIndex = 0; tr.classList.toggle("sel", state.region === code);
  tr.onclick = () => pickRegion(code);
  tr.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pickRegion(code); } };
  return tr;
}
const cell = (cls, ...kids) => { const td = el("td", cls); td.append(...kids); return td; };
const empty = (cols, text) => { const tr = el("tr"), td = el("td", "empty", text); td.colSpan = cols; tr.append(td); return [tr]; };
const beam = r => r.near ? cell("dim", "Local") : cell("", el("b", "", `${r.bearing}°`), ` ${r.compass}`);

function fit(tbody, rows) {
  // Show only the rows that fit, so the kiosk never needs to scroll or cuts a row in half.
  tbody.replaceChildren(...rows);
  if (innerWidth < 1200) return;
  const panel = tbody.closest("section");
  while (tbody.children.length > 1 && panel.scrollHeight > panel.clientHeight + 1) tbody.lastElementChild.remove();
}

function drawOpenings() {
  const rows = state.live.openings.filter(o => shown(o.band) && (settings.scope === "all" || o.distance_km >= DX_KM));
  const none = state.live.monitored && state.live.pending && !state.live.bands.some(b => b.score !== null)
    ? `Collecting spots for ${state.live.square}. This usually takes a few seconds.`
    : state.live.monitored
    ? `No ${settings.scope === "dx" ? "openings beyond 3,000 km" : "openings"} above the noise in the current evidence. A quiet list can also mean few stations are transmitting.`
    : state.live.coverage === "busy" ? `HFProp is already following as many squares as it can, so there are no live spots for ${state.live.square} yet. It keeps trying. Headings, grey line and solar data still work.`
    : `This server only has live spots for ${cfg.monitored_squares.join(" and ")}. Headings, grey line and solar data still work.`;
  fit($("openings"), rows.length ? rows.slice(0, 12).map(o => {
    const tr = clickable(el("tr", `${o.status}${o.stale ? " stale" : ""}`), o.region);
    tr.append(cell("", el("b", "", `${o.band} m`)), cell("", o.name), beam(o), cell("", meter(o.score)),
      cell(o.trend, TREND[o.trend]), cell("dim", `${evidenceText(o)}. ${cap(o.confidence)}`),
      cell("dim", o.latest ? age(serverAge(o.latest)) : "Under 30 min"));
    return tr;
  }) : empty(7, none));
  $("note-evidence").textContent = state.live.notes.evidence;
}

function drawForecast() {
  const f = state.forecast; if (!f) return;
  // Drop entries whose predicted start has passed; the live list takes over from there.
  const rows = f.windows[settings.hours].filter(x => shown(x.band) && Date.parse(x.start) > nowMs() - 6e5);
  fit($("forecast"), rows.length ? rows.map(x => {
    const tr = clickable(el("tr"), x.region); tr.title = x.reasons.join(", ");
    const lasts = x.duration_minutes ? `About ${x.duration_minutes >= 90 ? Math.round(x.duration_minutes / 60) + " h" : x.duration_minutes + " min"}` : "Past 12 h";
    tr.append(cell("", el("b", "", hhmm(x.start))), cell("", el("b", "", `${x.band} m`)), cell("", x.name), beam(x), cell("dim", lasts),
      cell("dim", `${cap(x.confidence)}. ${cap(x.reasons.find(r => !/history|days/.test(r)) || x.reasons[0] || "sun position")}`));
    return tr;
  }) : empty(6, `No new openings predicted in the next ${settings.hours} h${state.band ? ` on ${state.band} m` : ""}.`));
  const assumed = f.inputs.assumed.length ? ` No current ${f.inputs.assumed.join(" or ")}, so typical values are assumed.` : "";
  $("note-forecast").textContent = `Worked out at ${hhmm(f.generated_at)}. Uncalibrated ranking, not a probability.${assumed}`;
}

function drawGrey() {
  const g = state.live.greyline, s = g.station, sun = $("sun");
  const bits = [["Sunrise", s.sunrise], ["Sunset", s.sunset]].filter(x => x[1]).flatMap(([k, v]) => [`${k} `, el("b", "", hhmm(v)), ". "]);
  sun.replaceChildren(...(bits.length ? bits : [s.is_day ? "The sun does not set today. " : "The sun does not rise today. "]));
  sun.append(s.station_on_greyline ? el("span", "on", "You are on the grey line now") : s.is_day ? "Daylight here now" : "Dark here now");
  const rows = [...g.active, ...g.upcoming].filter(w => state.band === null || w.bands.includes(state.band));
  fit($("grey"), rows.length ? rows.map(w => {
    const tr = clickable(el("tr", w.active ? "live" : ""), w.region);
    const e = w.evidence;
    tr.append(cell("", w.active ? `Now to ${hhmm(w.end)}` : `${hhmm(w.start)} to ${hhmm(w.end)}`), cell("", w.name), beam(w),
      cell("", w.bands.map(b => `${b}`).join(", ") + " m"), cell(e ? e.status : "dim", e ? `${STATUS[e.status]} on ${e.band} m` : "None yet"));
    return tr;
  }) : empty(5, state.band === null || [160, 80, 40].includes(state.band) ? "No grey-line windows over 2,500 km in the next 12 h."
    : "Grey-line windows are worked out for 160, 80 and 40 m only. Show all bands to see them."));
}

function drawSolar() {
  const {items, impacts} = state.live.solar;
  $("solar").replaceChildren(...items.map(i => {
    const row = el("div", i.state), dd = el("dd", "", i.value === null ? "Unavailable" : typeof i.value === "number" ? +i.value.toFixed(1) : i.value);
    if (i.unit && i.value !== null) dd.append(el("small", "", ` ${i.unit}`));
    const a = serverAge(i.time);
    row.append(el("dt", "", i.label), dd, el("span", "age", i.value === null ? "" : i.state === "stale" ? `Stale, ${age(a, true)}` : age(a)));
    row.title = [i.source && `Source: ${i.source}`, i.note].filter(Boolean).join(". ");
    return row;
  }));
  $("impacts").replaceChildren(...impacts.slice(0, innerWidth >= 1200 && innerHeight < 900 ? 1 : 2).map(i => el("li", i.level, i.text)));
}

function drawDetail(dirs) {
  const box = $("detail"), r = state.live.regions.find(x => x.code === state.region);
  box.hidden = !r; if (!r) return;
  box.classList.toggle("left", r.lon > 15);   // never cover the region just picked
  const x = el("button", "x", "Close"); x.type = "button"; x.onclick = () => pickRegion(r.code);
  const big = el("div", "big");
  for (const [k, v] of [["Short path", r.near ? "Local" : `${r.bearing}° ${r.compass}`], ["Distance", `${r.distance_km.toLocaleString("en-GB")} km`]]) {
    const d = el("div"); d.append(el("b", "", v), el("span", "", k)); big.append(d);
  }
  const list = el("ul"), rows = r.bands.filter(b => b.count > 0);
  for (const b of rows) {
    const li = el("li", b.status); li.append(el("b", "", `${b.band} m ${STATUS[b.status].toLowerCase()}`), `, ${TREND[b.trend].toLowerCase()}`, el("br"),
      el("span", "fine", `${evidenceText(b)}. ${cap(b.confidence)} confidence${b.stale ? ". Stale" : ""}`)); list.append(li);
  }
  if (!rows.length) list.append(el("li", "", "No spots in 30 minutes. That does not mean the path is closed."));
  const heard = state.live.paths.filter(p => p.region === r.code).slice(0, 5), hl = el("ul");
  for (const p of heard) hl.append(el("li", "", `${p.band} m: ${p.tx} heard by ${p.rx}, ${p.snr} dB, ${p.distance_km.toLocaleString("en-GB")} km, ${p.bearing}°`));
  box.replaceChildren(x, el("h3", "", r.name), el("p", "fine", r.note || ""), big, el("h4", "", "Bands with evidence"), list,
    ...(heard.length ? [el("h4", "", "Stations heard"), hl] : []),
    el("h4", "", `Long path ${r.lp_bearing}°, ${r.lp_distance_km.toLocaleString("en-GB")} km`), el("p", "fine", state.live.notes.long_path), el("p", "fine", state.live.notes.bearings));
}

function drawTop() {
  const L = state.live, s = station(), o = L.outlook;
  const st = $("station"); st.textContent = s.call; st.append(el("span", "", L.locator));
  const out = $("outlook"); out.replaceChildren();
  if (o.direction === "unknown") out.append(L.monitored ? "Waiting for current evidence" : `No live spots for ${L.square}`);
  else {
    const word = {improving: "Conditions improving", deteriorating: "Conditions deteriorating", steady: "Conditions steady"}[o.direction];
    out.append(el("b", "", word), o.open_bands.length ? `. Open: ${o.open_bands.join(", ")} m` : ". No band clearly open");
  }
  drawFeeds();
}
function drawFeeds() {
  const L = state.live; if (!L) return;
  const pick = p => L.feeds.find(f => f.name.startsWith(p)), out = [], cp = pick("contestprop-live"), lost = isLost();
  const add = (label, st, title) => out.push([label, lost ? "stale" : st, title]);
  if (cp) {
    const up = k => cp.upstream?.[k]?.health;
    const w = cp.state !== "live" && cp.detail === null ? cp.state : ["LIVE", "DELAYED", undefined].includes(up("wspr")) && cp.state === "live" ? "live" : cp.data === null ? cp.state : "stale";
    add("WSPR", cp.age_seconds === null ? cp.state : w, cp.detail || cp.label);
    add("RBN", cp.age_seconds === null ? cp.state : ["LIVE", "DELAYED"].includes(up("rbn")) && serverAge(cp.fetched_at) < 1200 ? "live" : "stale", "Reverse Beacon Network CW, through ContestProp");
  }
  const d = pick("wspr-bands"); if (d) add(cp ? "WARC" : "WSPR", d.state, cp ? "WSPR.live for 60, 30, 17 and 12 m" : "WSPR.live, all bands");
  const sw = L.solar.items.find(i => i.key === "wind"); add("Solar", sw.state, "NOAA SWPC");
  $("feeds").replaceChildren(...out.map(([label, st, title]) => {
    const li = el("li", st === "live" ? "strong" : st === "unavailable" ? "poor bad" : st === "starting" ? "none" : "marginal bad", st === "live" ? label : `${label} ${st}`);
    li.title = title; return li;
  }));
}

function draw() {
  if (!state.live) return;
  drawTop(); drawBands(); drawOpenings(); drawForecast(); drawGrey(); drawSolar();
  const dirs = directions(), grey = state.live.greyline;
  $("map-scope").textContent = state.band ? `${state.band} m` : "All bands";
  $("btn-clear").hidden = state.band === null;
  const paths = state.live.paths.filter(p => shown(p.band));
  map.update({home: [state.live.lat, state.live.lon], call: station().call, dirs, paths, regions: state.live.regions, selected: state.region, now: nowMs(), stale: isLost(), grey});
  compass.update(dirs.filter(r => !r.near), state.region, state.live.regions);
  const sel = state.live.regions.find(r => r.code === state.region) || dirs.find(r => !r.near) || dirs[0], row = sel && dirs.find(d => d.code === sel.code)?.row;
  $("compass-read").replaceChildren(...(sel ? [el("b", "", sel.near ? "Local" : `${sel.bearing}°`), el("span", "", `${sel.name}${row ? `, ${row.band} m ${STATUS[row.status].toLowerCase()}` : ", no evidence now"}`)] : [el("span", "", "No open directions in the current evidence")]));
  drawDetail(dirs);
}

// ---- refresh loop: one timer, bounded retry, cached last snapshot ----
async function getJson(url, ms = 15000) {
  const ctl = new AbortController(), t = setTimeout(() => ctl.abort(), ms);
  try {
    const r = await fetch(url, {signal: ctl.signal, cache: "no-store"});
    if (!r.ok) { const e = new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`); e.status = r.status; throw e; }
    return await r.json();
  } finally { clearTimeout(t); }
}
let timer = 0, running = false, forecastAt = 0;
const isLost = () => state.live && (Date.now() - state.receivedAt) / 1000 > Math.max(LOST_AFTER, 2.5 * settings.refresh);

async function refresh() {
  if (running) return;
  running = true; clearTimeout(timer);
  let wait = settings.refresh * 1000;
  const q = `locator=${encodeURIComponent(station().locator)}`;
  try {
    const live = await getJson(`/api/live?${q}`);
    if (live.version !== document.body.dataset.version) return location.reload();   // pick up an upgrade unattended
    state.live = live; state.receivedAt = Date.now(); state.skew = Date.parse(live.served_at) - Date.now(); state.failures = 0;
    write(SNAP, {live, at: state.receivedAt});
    if (live.pending) wait = 8000;
    if (!state.forecast || Date.now() - forecastAt > 3e5 || live.pending || state.forecast.locator !== live.locator || state.wasPending) {
      state.forecast = await getJson(`/api/forecast?${q}`); forecastAt = Date.now();
    }
    state.wasPending = live.pending;
  } catch (err) {
    state.failures++; state.error = err.status === 400 ? err.message : null;
    wait = Math.min(60000, 5000 * 2 ** Math.min(state.failures - 1, 4));
  } finally { running = false; timer = setTimeout(refresh, wait); }
  try { draw(); } catch (e) { console.error(e); }
  tick();
}
function tick() {
  const t = new Date(nowMs());
  const c = $("clock"); c.textContent = clockTime(t, settings.tz, true); c.append(el("small", "", settings.tz === "utc" ? "UTC" : "Local"));
  if (state.live) { $("updated").textContent = `Updated ${age((Date.now() - state.receivedAt) / 1000)}`; }
  const b = $("banner"), lost = isLost();
  let text = "";
  if (state.error) text = state.error;
  else if (lost || (state.failures >= 2 && state.live)) text = `Connection to HFProp lost. Showing data from ${hhmm(new Date(state.receivedAt + state.skew))}. Retrying automatically.`;
  else if (state.failures >= 2) text = "Cannot reach the HFProp server. Retrying automatically.";
  else if (state.live?.demo) text = "Demonstration data. Nothing on this screen is a real observation.";
  else if (state.live?.evidence.contestprop.state === "stale" || state.live?.evidence.contestprop.state === "expired")
    text = `${state.live.evidence.contestprop.reason}. Last evidence ${age(serverAge(state.live.evidence.contestprop.time))}.`;
  else if (state.live?.monitored && state.live.evidence.contestprop.state === "unavailable" && !state.live.pending) text = "ContestProp is not answering, so 160, 80, 40, 20, 15 and 10 m have no live data. Retrying automatically.";
  else if (state.live?.coverage === "wspr" && !state.live.pending && state.live.evidence.direct.state !== "live")
    text = state.live.evidence.direct.time ? `WSPR.live is not updating. Last evidence ${age(serverAge(state.live.evidence.direct.time))}. Retrying automatically.` : "WSPR.live is not answering, so there are no live spots. Retrying automatically.";
  b.className = lost || state.failures >= 2 ? "lost" : ""; b.hidden = !text; if (b.textContent !== text) b.textContent = text;
  if (lost !== state.wasLost) { state.wasLost = lost; document.body.classList.toggle("stale-all", lost); draw(); }
}
setInterval(tick, 1000);
setInterval(() => { if (state.live && !running) { drawFeeds(); map.sun(nowMs()); drawSolar(); } }, 60000);
addEventListener("online", refresh);
document.addEventListener("visibilitychange", () => { if (!document.hidden) { wake(); if (Date.now() - state.receivedAt > settings.refresh * 1000) refresh(); } });
let rs = 0; addEventListener("resize", () => { clearTimeout(rs); rs = setTimeout(draw, 200); });

// ---- settings, full screen, kiosk ----
function applyLook() {
  $("btn-station").hidden = !!settings.locator || params.has("kiosk");   // first visit: the display starts as the owner's station
  document.documentElement.dataset.theme = settings.theme;
  $("desk").style.filter = settings.brightness < 100 ? `brightness(${settings.brightness}%)` : "";
  for (const [id, key] of [["sw-dx", "scope"], ["sw-hours", "hours"]])
    for (const b of $(id).children) b.setAttribute("aria-pressed", b.dataset.v === settings[key]);
  map.theme();
}
for (const [id, key] of [["sw-dx", "scope"], ["sw-hours", "hours"]])
  $(id).onclick = e => { if (e.target.dataset.v) { settings[key] = e.target.dataset.v; write(KEY, settings); applyLook(); draw(); } };

$("set-bands").append(...BANDS.map(b => { const l = el("label"), i = el("input"); i.type = "checkbox"; i.name = "band"; i.value = b; l.append(i, `${b}`); return l; }));
const form = $("set-form"), dlg = $("settings");
$("btn-station").onclick = () => $("btn-settings").click();
$("btn-settings").onclick = () => {
  const s = station(), f = form.elements;
  f.callsign.value = s.call; f.locator.value = s.locator; f.tz.value = settings.tz; f.theme.value = settings.theme; f.brightness.value = settings.brightness; f.refresh.value = settings.refresh;
  for (const i of form.querySelectorAll("[name=band]")) i.checked = settings.bands.includes(+i.value);
  $("set-error").textContent = "";
  $("about").textContent = `HFProp ${cfg.version}. ${cfg.monitored_squares.join(" and ")} has WSPR and CW spots. ${cfg.worldwide ? "Everywhere else has WSPR only. " : ""}WSPR data from WSPR.live and wsprnet.org, CW from the Reverse Beacon Network, solar data from NOAA SWPC.`;
  dlg.showModal();
};
form.elements.brightness.oninput = e => { $("desk").style.filter = `brightness(${e.target.value}%)`; };
form.onsubmit = e => {
  if (e.submitter?.value !== "save") return;
  const f = form.elements, loc = f.locator.value.trim().toUpperCase(), bands = [...form.querySelectorAll("[name=band]:checked")].map(i => +i.value);
  const bad = !/^[A-R]{2}\d{2}([A-X]{2}(\d{2})?)?$/.test(loc) ? "Enter a locator with 4, 6 or 8 characters, such as IO92VU." : !bands.length ? "Choose at least one band." : "";
  if (bad) { e.preventDefault(); $("set-error").textContent = bad; return; }
  settings = {...settings, callsign: f.callsign.value.trim().toUpperCase(), locator: loc, bands, tz: f.tz.value, theme: f.theme.value, brightness: +f.brightness.value, refresh: +f.refresh.value};
  if (state.band && !bands.includes(state.band)) state.band = null;
  write(KEY, settings); state.error = null; running = false; refresh();
};
dlg.onclose = applyLook;

let lock = null;
async function wake() { try { if (!document.hidden && (document.fullscreenElement || params.has("kiosk"))) lock = await navigator.wakeLock?.request("screen"); } catch { /* not allowed here */ } }
$("btn-full").onclick = () => document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen?.().then(wake, () => {});
document.addEventListener("fullscreenchange", () => { $("btn-full").textContent = document.fullscreenElement ? "Exit full screen" : "Full screen"; if (!document.fullscreenElement) lock?.release?.(); });
let still = 0;
const moved = () => { document.body.classList.remove("idle"); clearTimeout(still); if (document.fullscreenElement || params.has("kiosk")) still = setTimeout(() => document.body.classList.add("idle"), 6000); };
for (const ev of ["pointermove", "pointerdown", "keydown"]) addEventListener(ev, moved, {passive: true});

// ---- start: paint the last snapshot at once, then go live ----
async function start() {
  applyLook(); tick(); moved(); wake();
  try { cfg = {...cfg, ...await getJson("/api/config")}; } catch { /* the refresh loop reports it */ }
  const old = read(SNAP);
  if (old?.live?.version === document.body.dataset.version && old.live.locator === station().locator && Date.now() - old.at < 108e5) {
    state.live = old.live; state.receivedAt = old.at; try { draw(); } catch { state.live = null; }
  }
  refresh();
}
start();
