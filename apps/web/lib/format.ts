export type Units = "metric" | "imperial" | "nautical";
export type Clock = "utc" | "local";

export function age(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "unknown";
  const s = Math.round((now - Date.parse(iso)) / 1000);
  if (s < -5) return "in the future";
  if (s < 5) return "just now";
  if (s < 90) return `${s} s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 129600) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
export function clock(value: string | number | Date, mode: Clock, opts: { seconds?: boolean; date?: boolean } = {}): string {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "unknown";
  const f = new Intl.DateTimeFormat("en-GB", {
    timeZone: mode === "utc" ? "UTC" : undefined, hour: "2-digit", minute: "2-digit", second: opts.seconds ? "2-digit" : undefined,
    ...(opts.date ? { day: "2-digit", month: "short" } : {}), hourCycle: "h23",
  });
  return `${f.format(d)}${mode === "utc" ? " UTC" : ""}`;
}
export function duration(sec: number): string {
  if (sec < 120) return `${sec} s`;
  if (sec < 7200) return `${Math.round(sec / 60)} min`;
  if (sec < 172800) return `${Math.round(sec / 3600)} h`;
  return `${Math.round(sec / 86400)} days`;
}
export const coord = (lat: number, lng: number, digits = 4) =>
  `${Math.abs(lat).toFixed(digits)}° ${lat < 0 ? "S" : "N"}  ${Math.abs(lng).toFixed(digits)}° ${lng < 0 ? "W" : "E"}`;
export const wrapLng = (lng: number) => ((((lng + 180) % 360) + 360) % 360) - 180;
export const count = (n: number) => n.toLocaleString("en-US");
export const compact = (n: number) => (n < 1000 ? String(n) : n < 10000 ? `${(n / 1000).toFixed(1).replace(/\.0$/, "")}k` : `${Math.round(n / 1000)}k`);

export function speed(ms: number, u: Units): string {
  if (u === "metric") return `${Math.round(ms * 3.6)} km/h`;
  return u === "imperial" ? `${Math.round(ms * 2.23694)} mph` : `${(ms * 1.94384).toFixed(ms < 15 ? 1 : 0)} kn`;
}
export function altitude(m: number, u: Units): string {
  if (Math.abs(m) > 100_000) return u === "imperial" ? `${count(Math.round(m / 1609.34))} mi` : u === "nautical" ? `${count(Math.round(m / 1852))} nmi` : `${count(Math.round(m / 1000))} km`;
  return u === "metric" ? `${count(Math.round(m))} m` : `${count(Math.round(m * 3.28084))} ft`;
}
export const temperature = (c: number, u: Units) => (u === "imperial" ? `${Math.round(c * 1.8 + 32)} °F` : `${c.toFixed(1)} °C`);
const POINTS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
export const heading = (deg: number) => `${String(Math.round(deg) % 360).padStart(3, "0")}° ${POINTS[Math.round(deg / 22.5) % 16]}`;
