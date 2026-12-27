import { CATEGORY_ORDER, DEFAULT_ACTIVE, DEFAULT_HIDDEN } from "./categories";
import type { CategoryId } from "./types";

export type Basemap = "dark" | "imagery";
export interface ViewState { lat: number; lng: number; zoom: number; bearing: number; pitch: number }
export interface Shared {
  view: ViewState; active: CategoryId[]; hidden: string[]; basemap: Basemap; globe: boolean; terrain: boolean; selected: string | null; at: number | null;
}
export const HOME: ViewState = { lat: 34, lng: -20, zoom: 2.1, bearing: 0, pitch: 0 };
const ID = /^[a-z0-9_]+:[A-Za-z0-9._-]{1,120}$/;

export function encode(s: Shared): string {
  const p = new URLSearchParams();
  const v = s.view;
  p.set("v", [v.lat.toFixed(4), v.lng.toFixed(4), v.zoom.toFixed(2), v.bearing.toFixed(0), v.pitch.toFixed(0)].join(","));
  if (s.active.join() !== DEFAULT_ACTIVE.join()) p.set("l", s.active.join(".") || "none");
  if ([...s.hidden].sort().join() !== [...DEFAULT_HIDDEN].sort().join()) p.set("x", s.hidden.join(",") || "none");
  if (s.basemap !== "dark") p.set("b", s.basemap);
  if (s.globe) p.set("g", "1");
  if (s.terrain) p.set("r", "1");
  if (s.selected) p.set("s", s.selected);
  if (s.at) p.set("t", new Date(s.at).toISOString().slice(0, 19) + "Z");
  return p.toString().replaceAll("%2C", ",").replaceAll("%3A", ":");
}

/** Everything in the address bar is untrusted, so each part is checked and falls back on its own. */
export function decode(search: string): Shared {
  const p = new URLSearchParams(search);
  const n = (p.get("v") ?? "").split(",").map(Number);
  const [lat, lng, zoom, bearing = 0, pitch = 0] = n;
  const ok = n.length >= 3 && n.every(Number.isFinite) && Math.abs(lat!) <= 90 && Math.abs(lng!) <= 540 && zoom! >= 0 && zoom! <= 22;
  const l = p.get("l"), x = p.get("x"), t = Date.parse(p.get("t") ?? ""), s = p.get("s") ?? "";
  return {
    view: ok ? { lat: lat!, lng: lng!, zoom: zoom!, bearing: bearing % 360, pitch: Math.min(Math.max(pitch, 0), 80) } : HOME,
    active: l === null ? DEFAULT_ACTIVE : CATEGORY_ORDER.filter((c) => l.split(".").includes(c)),
    hidden: x === null ? DEFAULT_HIDDEN : x.split(",").filter((h) => /^[a-z_]+\.[a-z_]+$/.test(h)).slice(0, 40),
    basemap: p.get("b") === "imagery" ? "imagery" : "dark", globe: p.get("g") === "1", terrain: p.get("r") === "1",
    selected: ID.test(s) ? s : null, at: Number.isFinite(t) && t < Date.now() ? t : null,
  };
}
