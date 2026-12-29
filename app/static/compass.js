import {STATUS} from "./util.js";

const NS = "http://www.w3.org/2000/svg", R = 138;
const n = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
const at = (deg, r) => { const a = (deg - 90) * Math.PI / 180; return [r * Math.cos(a), r * Math.sin(a)]; };

export function createCompass(svg, onPick) {
  const dial = n("g", {}), rays = n("g", {});
  for (const r of [46, 92, R]) dial.append(n("circle", {r, class: "ring"}));
  for (let d = 0; d < 360; d += 10) {
    const [x1, y1] = at(d, R), [x2, y2] = at(d, R + (d % 30 ? 5 : 9));
    dial.append(n("line", {x1, y1, x2, y2, class: "tick"}));
  }
  for (let d = 0; d < 360; d += 30) { const [x, y] = at(d, R + 25), c = {0: "N", 90: "E", 180: "S", 270: "W"}[d]; dial.append(n("text", {x, y, class: c ? "card" : "deg"}, c || d)); }
  svg.append(dial, rays);

  function update(dirs, selected, regions) {
    rays.replaceChildren(); svg.classList.toggle("has", !!selected);
    const sel = regions.find(r => r.code === selected);
    if (sel) { const [x2, y2] = at(sel.lp_bearing, R); rays.append(n("line", {x1: 0, y1: 0, x2, y2, class: "lp"})); }
    const labelled = [];
    for (const d of [...dirs].reverse()) {
      // Length shows strength; the wedge is drawn wider than a line because a region is wide.
      const len = 34 + (R - 38) * Math.min(1, d.row.score / 90), half = 1.6 + d.row.score / 42;
      const [ax, ay] = at(d.bearing - half, len), [bx, by] = at(d.bearing + half, len), [tx, ty] = at(d.bearing, len + 5);
      const g = n("g", {class: `ray ${d.row.status}${d.code === selected ? " sel" : ""}${d.row.stale ? " old" : ""}`, tabindex: 0, role: "button", "aria-label": `${d.name}, ${d.bearing} degrees, ${d.row.band} metres ${STATUS[d.row.status]}`});
      g.append(n("path", {d: `M0 0 ${ax} ${ay} ${tx} ${ty} ${bx} ${by}Z`}), n("title", {}, `${d.name} ${d.bearing}°, ${d.row.band} m ${STATUS[d.row.status].toLowerCase()}`));
      g.onclick = () => onPick(d.code);
      g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(d.code); } };
      rays.append(g);
    }
    for (const d of dirs) {
      if (labelled.length >= 7 || labelled.some(b => Math.abs(((b - d.bearing + 540) % 360) - 180) < 15)) continue;
      labelled.push(d.bearing);
      const [x, y] = at(d.bearing, R + 41); rays.append(n("text", {x, y}, `${d.bearing}°`));
    }
    rays.append(n("circle", {r: 5, fill: "var(--sun)"}));
  }
  return {update};
}
