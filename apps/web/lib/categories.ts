import type { CategoryId, Freshness, SourceState } from "./types";

export const CATEGORY_ORDER: CategoryId[] = ["traffic_camera", "webcam", "aviation", "maritime", "weather", "satellite", "infrastructure"];
export const COLOR: Record<CategoryId, string> = {
  traffic_camera: "#d9a657", webcam: "#d08463", aviation: "#86b6d6", maritime: "#58aba0", weather: "#a8b86a", satellite: "#b7a3dc", infrastructure: "#a39e93",
};
export const LABEL: Record<CategoryId, string> = {
  traffic_camera: "Traffic Cameras", webcam: "Public Webcams", aviation: "Airports & Aviation", maritime: "Maritime & Ports",
  weather: "Weather Stations", satellite: "Satellite Tracking", infrastructure: "Geographic Infrastructure",
};
/** Off at first: tens of thousands of small sites that would bury everything else. */
export const DEFAULT_HIDDEN = ["aviation.small_airport", "aviation.heliport", "aviation.seaplane_base", "infrastructure.navaid"];
export const DEFAULT_ACTIVE: CategoryId[] = ["traffic_camera", "webcam", "aviation", "maritime", "weather", "satellite"];

export const FRESHNESS: Record<Freshness, { label: string; tone: "ok" | "warn" | "bad" | "mute"; note: string }> = {
  current: { label: "Current", tone: "ok", note: "Within the normal reporting interval." },
  delayed: { label: "Delayed", tone: "warn", note: "Older than the normal reporting interval." },
  stale: { label: "Stale", tone: "bad", note: "Much older than expected. Do not read this as the present situation." },
  reference: { label: "Reference", tone: "mute", note: "A fixed location, not a live observation." },
  estimated: { label: "Estimated", tone: "warn", note: "Computed from published orbital elements with SGP4, not measured." },
  on_view: { label: "Time shown with image", tone: "mute", note: "The feed gives no capture time. It is read from the image itself." },
  historical: { label: "Recorded", tone: "mute", note: "A past position recorded by this Atlas." },
  demo: { label: "Demo", tone: "bad", note: "Synthetic demonstration data. Not a real observation." },
};
export const STATE: Record<SourceState, { label: string; tone: "ok" | "warn" | "bad" | "mute" }> = {
  healthy: { label: "Healthy", tone: "ok" }, degraded: { label: "Retrying", tone: "warn" }, quarantined: { label: "Quarantined", tone: "bad" },
  pending: { label: "Waiting for first run", tone: "mute" }, awaiting_credentials: { label: "Needs credentials", tone: "mute" }, disabled: { label: "Off", tone: "mute" },
};
export const TONE = { ok: "text-ok", warn: "text-warn", bad: "text-bad", mute: "text-soft" } as const;
export const DOT = { ok: "bg-ok", warn: "bg-warn", bad: "bg-bad", mute: "bg-mute" } as const;
