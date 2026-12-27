import type { Feature, FeatureCollection, LineString, Polygon } from "geojson";
import type { Track } from "../types";

/** Grow the view to a coarse grid, so small pans reuse the same reply. Far out, everyone shares one reply for the whole world. */
export function snapBounds(b: [number, number, number, number], zoom: number): [number, number, number, number] {
  const [w, s, e, n] = b;
  if (e - w >= 300 || zoom < 3) return [-180, -90, 180, 90];
  const step = 360 / 2 ** (Math.floor(zoom) + 2);
  const f = (v: number) => Number((Math.floor(v / step) * step).toFixed(5)), c = (v: number) => Number((Math.ceil(v / step) * step).toFixed(5));
  return [f(w), Math.max(f(s), -90), Math.min(c(e), f(w) + 360), Math.min(c(n), 90)];
}

export function inBounds([lng, lat]: [number, number], [w, s, e, n]: [number, number, number, number]): boolean {
  if (lat < s || lat > n) return false;
  return e - w >= 360 || [lng, lng + 360, lng - 360].some((x) => x >= w && x <= e);
}

/** Segments of a track. Gaps in the record are drawn as gaps, never bridged with an invented path. */
export function trackLines(t: Track, now: number): FeatureCollection<LineString> {
  const features: Feature<LineString>[] = [];
  let line: [number, number][] = [], kind = "", offset = 0;
  const flush = () => { if (line.length > 1) features.push({ type: "Feature", properties: { kind }, geometry: { type: "LineString", coordinates: line } }); };
  for (let i = 0; i < t.points.length; i++) {
    const p = t.points[i]!, prev = t.points[i - 1], ms = Date.parse(p.observed_at);
    const k = t.kind === "recorded" ? "recorded" : ms > now ? "future" : "past";
    if (prev && (ms - Date.parse(prev.observed_at)) / 1000 > t.gap_sec) { flush(); line = []; offset = 0; }
    // Keep longitudes continuous across the antimeridian.
    if (prev && line.length) { const d = p.longitude - prev.longitude; if (d > 180) offset -= 360; else if (d < -180) offset += 360; }
    const at: [number, number] = [p.longitude + offset, p.latitude];
    if (k !== kind && line.length) { line.push(at); flush(); line = []; }
    kind = k; line.push(at);
  }
  flush();
  return { type: "FeatureCollection", features };
}

export function sunPosition(ms: number): { lat: number; lng: number } {
  const d = ms / 86400000 + 2440587.5 - 2451545, rad = Math.PI / 180;
  const g = (357.529 + 0.98560028 * d) * rad, q = 280.459 + 0.98564736 * d;
  const l = (q + 1.915 * Math.sin(g) + 0.02 * Math.sin(2 * g)) * rad, e = (23.439 - 0.00000036 * d) * rad;
  const ra = Math.atan2(Math.cos(e) * Math.sin(l), Math.cos(l)) / rad, gmst = (280.46061837 + 360.98564736629 * d) % 360;
  return { lat: Math.asin(Math.sin(e) * Math.sin(l)) / rad, lng: ((((ra - gmst) % 360) + 540) % 360) - 180 };
}
/** The night side of the Earth, as a polygon bounded by the terminator. */
export function nightPolygon(ms: number): Feature<Polygon> {
  const sun = sunPosition(ms), rad = Math.PI / 180, ring: [number, number][] = [];
  const dec = Math.abs(sun.lat) < 0.1 ? 0.1 : sun.lat, pole = dec > 0 ? -90 : 90;
  for (let lng = -180; lng <= 180; lng += 2) ring.push([lng, Math.atan(-Math.cos((lng - sun.lng) * rad) / Math.tan(dec * rad)) / rad]);
  for (let lng = 180; lng >= -180; lng -= 30) ring.push([lng, pole]);
  ring.push(ring[0]!);
  return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [ring] } };
}
