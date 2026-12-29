export const $ = id => document.getElementById(id);
export const STATUS = {strong: "Strong", moderate: "Moderate", marginal: "Marginal", poor: "Poor", none: "No evidence", unavailable: "No data"};
export const TREND = {opening: "Opening", stable: "Steady", closing: "Closing"};
export function el(tag, cls = "", text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}
export function age(s, bare = false) {
  if (s === null || s === undefined || Number.isNaN(s)) return "";
  const v = s < 60 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.round(s / 3600)} h` : `${Math.round(s / 86400)} days`;
  return bare ? v : `${v} ago`;
}
export function clockTime(when, tz, seconds = false) {
  const o = {hour: "2-digit", minute: "2-digit", hourCycle: "h23"};
  if (seconds) o.second = "2-digit";
  if (tz === "utc") o.timeZone = "UTC";
  return new Date(when).toLocaleTimeString("en-GB", o);
}
export const compact = n => n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`;
export function meter(score) {
  const m = el("span", "meter"), lit = Math.round((score || 0) / 10);
  m.setAttribute("role", "img"); m.setAttribute("aria-label", `Signal ${Math.round(score || 0)} of 100`);
  for (let i = 0; i < 10; i++) m.append(el("i", i < lit ? "on" : ""));
  return m;
}
