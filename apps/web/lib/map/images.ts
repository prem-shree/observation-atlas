import type { Map as MapGL } from "maplibre-gl";
import { CATEGORY_ORDER, COLOR } from "../categories";
import { compact } from "../format";
import { GLYPHS, type GlyphDef, type GlyphName } from "../icons";
import type { CategoryId, ClusterProps, PointProps } from "../types";

const RATIO = 2;
const DARK = "#0c0f10";

function canvas(size: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement("canvas");
  c.width = c.height = size * RATIO;
  const g = c.getContext("2d", { willReadFrequently: true })!;
  g.scale(RATIO, RATIO);
  return [c, g];
}
function glyph(g: CanvasRenderingContext2D, def: GlyphDef, cx: number, cy: number, size: number, color: string, width = 1.9) {
  g.save();
  g.translate(cx - size / 2, cy - size / 2);
  g.scale(size / 24, size / 24);
  g.lineWidth = width; g.lineCap = "round"; g.lineJoin = "round"; g.strokeStyle = g.fillStyle = color;
  const path = new Path2D(def.d);
  for (const [x, y, r] of def.circles ?? []) { path.moveTo(x + r, y); path.arc(x, y, r, 0, Math.PI * 2); }
  if (def.fill) g.fill(path); else g.stroke(path);
  g.restore();
}
/** Fixed sites: a dark disc with a coloured rim, so they stay legible on imagery and on the dark base. */
function badge(name: GlyphName, color: string, size: number): ImageData {
  const [c, g] = canvas(size + 4), m = (size + 4) / 2;
  g.beginPath(); g.arc(m, m, size / 2, 0, Math.PI * 2);
  g.fillStyle = DARK; g.fill(); g.strokeStyle = color; g.lineWidth = 1.3; g.stroke();
  glyph(g, GLYPHS[name], m, m, size * 0.64, color);
  return g.getImageData(0, 0, c.width, c.height);
}
/** Moving objects: a bare silhouette pointing north, rotated by the map. */
function silhouette(name: GlyphName, color: string, size: number): ImageData {
  const [c, g] = canvas(size + 6), m = (size + 6) / 2;
  g.save(); g.translate(3, 3); g.scale(size / 24, size / 24);
  const p = new Path2D(GLYPHS[name].d);
  g.lineJoin = "round"; g.lineWidth = 4.5; g.strokeStyle = DARK; g.stroke(p); g.fillStyle = color; g.fill(p);
  g.restore(); void m;
  return g.getImageData(0, 0, c.width, c.height);
}
function dot(color: string, size: number, shape: "circle" | "diamond" | "square"): ImageData {
  const [c, g] = canvas(size + 4), m = (size + 4) / 2, r = size / 2;
  g.beginPath();
  if (shape === "circle") g.arc(m, m, r, 0, Math.PI * 2);
  else if (shape === "diamond") { g.moveTo(m, m - r); g.lineTo(m + r, m); g.lineTo(m, m + r); g.lineTo(m - r, m); g.closePath(); }
  else g.rect(m - r * 0.8, m - r * 0.8, r * 1.6, r * 1.6);
  g.fillStyle = color; g.fill(); g.strokeStyle = DARK; g.lineWidth = 2; g.stroke();
  return g.getImageData(0, 0, c.width, c.height);
}
/** The direction a fixed camera faces. */
function cone(color: string): ImageData {
  const [c, g] = canvas(72);
  const grad = g.createRadialGradient(36, 36, 8, 36, 36, 34);
  grad.addColorStop(0, `${color}88`); grad.addColorStop(1, `${color}00`);
  g.beginPath(); g.moveTo(36, 36); g.arc(36, 36, 34, -Math.PI / 2 - 0.42, -Math.PI / 2 + 0.42); g.closePath();
  g.fillStyle = grad; g.fill();
  return g.getImageData(0, 0, c.width, c.height);
}

export function pointIcon(p: Pick<PointProps, "category" | "subcategory">): string {
  if (p.category === "aviation") return p.subcategory === "aircraft" ? "aircraft" : p.subcategory === "large_airport" ? "airport" : p.subcategory === "heliport" ? "heliport" : "airfield";
  if (p.category === "maritime") return p.subcategory === "port" ? "port" : `ship-${p.subcategory}`;
  if (p.category === "infrastructure") return p.subcategory === "navaid" ? "navaid" : "power";
  if (p.category === "satellite") return p.subcategory === "station" ? "station" : "satellite";
  return p.category;
}
export const SHIP_COLOR: Record<string, string> = { cargo: "#58aba0", tanker: "#c98f6b", passenger: "#8fc7dc", vessel: "#8fa5a0" };

export function addImages(map: MapGL) {
  const add = (id: string, data: ImageData) => { if (!map.hasImage(id)) map.addImage(id, data, { pixelRatio: RATIO }); };
  add("traffic_camera", badge("traffic_camera", COLOR.traffic_camera, 21));
  add("webcam", badge("webcam", COLOR.webcam, 21));
  add("aircraft", silhouette("aviation", COLOR.aviation, 21));
  add("airport", badge("airport", COLOR.aviation, 20));
  add("airfield", dot(COLOR.aviation, 9, "square"));
  add("heliport", badge("heliport", COLOR.aviation, 14));
  add("port", badge("port", COLOR.maritime, 19));
  for (const [k, c] of Object.entries(SHIP_COLOR)) add(`ship-${k}`, silhouette("maritime", c, 18));
  add("weather", dot(COLOR.weather, 9, "circle"));
  add("station", badge("satellite", COLOR.satellite, 24));
  add("satellite", dot(COLOR.satellite, 10, "diamond"));
  add("power", badge("power", COLOR.infrastructure, 16));
  add("navaid", dot(COLOR.infrastructure, 8, "diamond"));
  add("cone-traffic_camera", cone(COLOR.traffic_camera));
  add("cone-webcam", cone(COLOR.webcam));
}

/** The image name for a cluster: size tier, then each layer's share in twentieths. */
export function clusterIcon(p: ClusterProps): string {
  const parts = CATEGORY_ORDER.map((c) => Math.round(((p.mix[c] ?? 0) / p.count) * 20));
  return `cl|${p.count >= 5000 ? 4 : p.count >= 500 ? 3 : p.count >= 50 ? 2 : p.count >= 10 ? 1 : 0}|${parts.join(".")}`;
}
export function drawCluster(id: string): ImageData | null {
  const [tag, tier, mix] = id.split("|");
  if (tag !== "cl" || !mix) return null;
  const size = [24, 30, 36, 42, 50][Number(tier)] ?? 30, [c, g] = canvas(size), m = size / 2, r = m - 2.5;
  const parts = mix.split(".").map(Number), total = parts.reduce((a, b) => a + b, 0) || 1;
  g.beginPath(); g.arc(m, m, m - 1, 0, Math.PI * 2); g.fillStyle = "#0c0f10ee"; g.fill();
  g.lineWidth = 2.4;
  let a = -Math.PI / 2;
  parts.forEach((n, i) => {
    if (!n) return;
    const sweep = (n / total) * Math.PI * 2, gap = n === total ? 0 : 0.05;
    g.beginPath(); g.arc(m, m, r, a + gap, a + Math.max(sweep - gap, gap + 0.02)); g.strokeStyle = COLOR[CATEGORY_ORDER[i]!]; g.stroke();
    a += sweep;
  });
  return g.getImageData(0, 0, c.width, c.height);
}
export const clusterLabel = (p: ClusterProps) => compact(p.count);
export const dominant = (p: ClusterProps): CategoryId => CATEGORY_ORDER.reduce((a, b) => ((p.mix[b] ?? 0) > (p.mix[a] ?? 0) ? b : a));
