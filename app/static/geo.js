const R = Math.PI / 180, D = 180 / Math.PI;

/** Great-circle points, split where the line crosses the 180 degree meridian. */
export function greatCircle(a, b, {long = false, steps = 72} = {}) {
  const v = ([lat, lon]) => [Math.cos(lat * R) * Math.cos(lon * R), Math.cos(lat * R) * Math.sin(lon * R), Math.sin(lat * R)];
  const p = v(a), q = v(b), w = Math.acos(Math.max(-1, Math.min(1, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])));
  if (w < 1e-6 || Math.PI - w < 1e-6) return [[a, b]];
  const total = long ? w - 2 * Math.PI : w, parts = [[]];
  let prev = null;
  for (let i = 0; i <= steps; i++) {
    const t = total * i / steps, s = Math.sin(w), k1 = Math.sin(w - t) / s, k2 = Math.sin(t) / s;
    const [x, y, z] = [0, 1, 2].map(j => k1 * p[j] + k2 * q[j]);
    const pt = [Math.atan2(z, Math.hypot(x, y)) * D, Math.atan2(y, x) * D];
    if (prev && Math.abs(pt[1] - prev[1]) > 180) {
      const side = prev[1] > 0 ? 180 : -180, span = 360 - Math.abs(pt[1] - prev[1]), f = span ? Math.abs(side - prev[1]) / span : 0;
      const lat = prev[0] + f * (pt[0] - prev[0]);
      parts.at(-1).push([lat, side]); parts.push([[lat, -side]]);
    }
    parts.at(-1).push(pt); prev = pt;
  }
  return parts;
}

/** Point under the sun, from the same low-precision solar terms the server uses. */
export function subsolar(ms) {
  const n = ms / 86400000 + 2440587.5 - 2451545, L = (280.46 + 0.9856474 * n) % 360, g = (357.528 + 0.9856003 * n) * R;
  const lam = (L + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * R, eps = (23.439 - 4e-7 * n) * R;
  const dec = Math.asin(Math.sin(eps) * Math.sin(lam)) * D, ra = Math.atan2(Math.cos(eps) * Math.sin(lam), Math.cos(lam)) * D;
  const gmst = (280.46061837 + 360.98564736629 * n) % 360;
  return [dec, ((ra - gmst + 540) % 360 + 360) % 360 - 180];
}
export function sinElevation(lat, lon, [dec, slon]) {
  return Math.sin(lat * R) * Math.sin(dec * R) + Math.cos(lat * R) * Math.cos(dec * R) * Math.cos((lon - slon) * R);
}
/** Latitude of the terminator at each longitude. */
export function terminator(sun) {
  const dec = Math.abs(sun[0]) < 0.05 ? 0.05 * (Math.sign(sun[0]) || 1) : sun[0], out = [];
  for (let lon = -180; lon <= 180; lon += 2) out.push([Math.atan(-Math.cos((lon - sun[1]) * R) / Math.tan(dec * R)) * D, lon]);
  return out;
}
