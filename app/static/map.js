import {greatCircle, subsolar, sinElevation, terminator} from "./geo.js";
import {STATUS, el} from "./util.js";

const L = window.L, css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const VIEW = [[-52, -178], [76, 180]];
const MAX_LABELS = 9;

export function createMap(node, onPick, onMoved = () => {}) {
  const map = L.map(node, {crs: L.CRS.EPSG4326, zoomSnap: 0.05, zoomDelta: 0.5, wheelPxPerZoomLevel: 140, minZoom: 0.5, maxZoom: 6,
    maxBounds: [[-95, -200], [95, 200]], maxBoundsViscosity: 0.8, attributionControl: false, preferCanvas: true});
  map.fitBounds(VIEW, {animate: false});
  let moved = false, land = null, borders = null, shade = null, line = null, last = null;
  const setMoved = on => { if (moved !== on) { moved = on; onMoved(on); } };
  map.on("dragstart", () => setMoved(true));
  node.addEventListener("wheel", () => setMoved(true), {passive: true});
  node.querySelector(".leaflet-control-zoom").addEventListener("click", () => setMoved(true));
  for (const [name, z] of [["shade", 300], ["paths", 420]]) map.createPane(name).style.zIndex = z;
  map.getPane("shade").style.pointerEvents = "none";
  const pathRenderer = L.canvas({pane: "paths", tolerance: 6});
  const layer = L.layerGroup().addTo(map), labels = L.layerGroup().addTo(map);

  fetch("/static/vendor/world.json").then(r => r.json()).then(w => {
    land = L.geoJSON(w.land, {interactive: false}).addTo(map);
    borders = L.geoJSON(w.borders, {interactive: false}).addTo(map);
    theme();
  }).catch(() => { /* paths still draw without a coastline */ });

  function theme() {
    land?.setStyle({color: css("--border"), weight: 0.8, fillColor: css("--land"), fillOpacity: 1});
    borders?.setStyle({color: css("--border"), weight: 0.6, opacity: 0.6, fill: false});
    if (last) { sun(last.now); update(last); }
  }

  /** Night shading and grey-line glow painted into one small image. */
  function sun(ms) {
    const s = subsolar(ms), W = 360, H = 180, c = document.createElement("canvas"), day = document.documentElement.dataset.theme === "day";
    c.width = W; c.height = H;
    const g = c.getContext("2d"), img = g.createImageData(W, H);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const e = Math.asin(sinElevation(89.5 - y, x - 179.5, s)) * 180 / Math.PI, i = 4 * (y * W + x);
      const night = Math.min(1, Math.max(0, -e / 14)), glow = Math.exp(-(((e + 3) / 4.5) ** 2));
      const a = (day ? 0.3 : 0.62) * night, b = (day ? 0.5 : 0.34) * glow, t = a + b * (1 - a);
      if (t > 0.004) { // blend a dark night layer with a warm twilight band
        const k = b / (a + b);
        img.data[i] = 243 * k + 3 * (1 - k); img.data[i + 1] = 172 * k + 9 * (1 - k); img.data[i + 2] = 80 * k + 18 * (1 - k); img.data[i + 3] = 255 * t;
      }
    }
    g.putImageData(img, 0, 0);
    const url = c.toDataURL();
    if (shade) shade.setUrl(url); else shade = L.imageOverlay(url, [[-90, -180], [90, 180]], {pane: "shade", interactive: false}).addTo(map);
    const pts = terminator(s);
    if (line) line.setLatLngs(pts).setStyle({color: css("--sun")});
    else line = L.polyline(pts, {pane: "shade", renderer: L.svg({pane: "shade"}), color: css("--sun"), weight: 1.6, opacity: 0.9, interactive: false}).addTo(map);
  }

  function label(at, text, cls = "") {
    const span = el("span", `lbl ${cls}`, text);
    return L.marker(at, {interactive: false, keyboard: false, icon: L.divIcon({className: "", html: span, iconSize: [0, 0], iconAnchor: [-9, 9]})}).addTo(labels);
  }

  function update(d) {
    last = d; layer.clearLayers(); labels.clearLayers();
    if (!shade || Math.abs((sun.at || 0) - d.now) > 55000) { sun(d.now); sun.at = d.now; }
    const colour = s => css(`--${s}`), dim = d.stale ? 0.35 : 1, placed = [];
    const status = new Map(d.dirs.flatMap(r => r.bands.map(b => [`${b.band}${r.code}`, b.status])));
    // Real observations: solid, thin, drawn between the two stations.
    for (const p of d.paths) {
      const st = status.get(`${p.band}${p.region}`), on = !d.selected || d.selected === p.region;
      const style = {pane: "paths", renderer: pathRenderer, color: colour(st && st !== "none" ? st : "soft"), weight: on ? 1.7 : 1, opacity: (on ? 0.8 : 0.18) * dim * (p.stale ? 0.5 : 1)};
      const tip = el("span", "", `${p.band} m: ${p.tx} heard by ${p.rx}, ${p.snr} dB, ${p.distance_km.toLocaleString("en-GB")} km`);
      L.polyline(greatCircle(p.from, p.to), style).bindTooltip(tip, {sticky: true}).on("click", () => p.region && onPick(p.region)).addTo(layer);
      L.circleMarker(p.to, {...style, radius: 3, fill: true, fillOpacity: style.opacity}).bindTooltip(tip).addTo(layer);
    }
    // Regions: dashed, to an approximate centre.
    d.dirs.forEach((r, i) => {
      const on = !d.selected || d.selected === r.code, c = colour(r.row.status), centre = [r.lat, r.lon];
      const o = (on ? 0.95 : 0.2) * dim * (r.row.stale ? 0.5 : 1);
      L.polyline(greatCircle(d.home, centre), {pane: "paths", renderer: pathRenderer, color: c, weight: 1.5 + r.row.score / 32, opacity: o, dashArray: "7 7"}).on("click", () => onPick(r.code)).addTo(layer);
      L.circleMarker(centre, {pane: "paths", renderer: pathRenderer, radius: 6 + r.row.score / 16, color: c, weight: 2.5, opacity: o, fillColor: c, fillOpacity: 0.28 * o})
        .bindTooltip(el("span", "", `${r.name}: ${r.row.band} m ${STATUS[r.row.status].toLowerCase()}${r.near ? ", local" : `, ${r.bearing}°`}`)).on("click", () => onPick(r.code)).addTo(layer);
      const at = map.latLngToContainerPoint(centre), w = 9 * (r.name.length + 5);
      const clash = placed.some(q => Math.abs(q.y - at.y) < 19 && at.x < q.x + q.w && q.x < at.x + w);
      if (r.code === d.selected || (!d.selected && i < 18 && placed.length < MAX_LABELS && !clash && at.x + w < node.clientWidth)) { placed.push({x: at.x, y: at.y, w}); label(centre, r.near ? r.name : `${r.name} ${r.bearing}°`); }
    });
    const quiet = d.regions.filter(r => !d.dirs.some(x => x.code === r.code));
    for (const r of quiet) L.circleMarker([r.lat, r.lon], {pane: "paths", renderer: pathRenderer, radius: 4, color: colour("none"), weight: 1.5, opacity: 0.8, fillOpacity: 0.1})
      .bindTooltip(el("span", "", `${r.name}: no evidence${r.near ? "" : `, ${r.bearing}°`}`)).on("click", () => onPick(r.code)).addTo(layer);
    const sel = d.regions.find(r => r.code === d.selected);
    if (sel) {
      if (quiet.includes(sel)) L.polyline(greatCircle(d.home, [sel.lat, sel.lon]), {pane: "paths", renderer: pathRenderer, color: colour("none"), weight: 2, dashArray: "7 7"}).addTo(layer);
      L.polyline(greatCircle(d.home, [sel.lat, sel.lon], {long: true, steps: 160}), {pane: "paths", renderer: pathRenderer, color: colour("soft"), weight: 1.6, opacity: 0.75, dashArray: "2 8", interactive: false}).addTo(layer);
    }
    // Same canvas as the paths: a second one on top would swallow every click.
    L.circleMarker(d.home, {pane: "paths", renderer: pathRenderer, radius: 6, color: css("--sea"), weight: 2, fillColor: css("--sun"), fillOpacity: 1}).bindTooltip(el("span", "", d.call)).addTo(layer);
  }

  function resize() { map.invalidateSize({animate: false}); if (!moved) map.fitBounds(VIEW, {animate: false}); if (last) update(last); }
  function reset() { setMoved(false); resize(); }
  // The panel also changes height when the band strip above it fills in, with no window resize.
  new ResizeObserver(() => resize()).observe(node);
  map.on("zoomend", () => last && update(last));
  return {update, theme, reset, sun: ms => { sun(ms); sun.at = ms; }};
}
