import { describe, expect, it } from "vitest";
import { DEFAULT_ACTIVE, DEFAULT_HIDDEN } from "@/lib/categories";
import { age, altitude, clock, coord, heading, speed, temperature, wrapLng } from "@/lib/format";
import { inBounds, nightPolygon, snapBounds, sunPosition, trackLines } from "@/lib/map/geo";
import { clusterIcon } from "@/lib/map/images";
import type { Track } from "@/lib/types";
import { decode, encode, HOME, type Shared } from "@/lib/url";
import { retryDelay } from "@/components/MediaPlayer";
import { withCountry } from "@/components/Search";

const pt = (min: number, lat: number, lng: number) => ({ observed_at: new Date(min * 60_000).toISOString(), latitude: lat, longitude: lng, altitude: null, heading: null, speed: null });
const track = (points: Track["points"], kind: Track["kind"] = "recorded"): Track => ({ id: "a:1", kind, points, retention_hours: 48, gap_sec: 900 });

describe("shared links", () => {
  const state: Shared = { view: { lat: 51.5, lng: -0.12, zoom: 10.25, bearing: 20, pitch: 45 }, active: ["webcam", "weather"], hidden: ["weather.marine"], basemap: "imagery", globe: true, terrain: true, selected: "tfl_jamcams:JamCams_00001.07450", at: Date.parse("2026-01-02T03:04:05Z") };
  it("round-trip", () => expect(decode(`?${encode(state)}`)).toEqual(state));
  it("keep an empty selection", () => expect(decode(`?${encode({ ...state, active: [], hidden: [] })}`)).toMatchObject({ active: [], hidden: [] }));
  it("fall back on junk", () => {
    expect(decode("?v=abc&l=evil&s=<script>&t=never&x=../..")).toMatchObject({ view: HOME, active: [], selected: null, at: null, hidden: [] });
    expect(decode("?v=999,0,3").view).toEqual(HOME);
    expect(decode("")).toMatchObject({ active: DEFAULT_ACTIVE, hidden: DEFAULT_HIDDEN });
    expect(decode("?t=2999-01-01T00:00:00Z").at).toBeNull();
  });
});

describe("tracks", () => {
  it("leave gaps open", () => expect(trackLines(track([pt(0, 1, 1), pt(5, 1, 2), pt(60, 1, 9), pt(65, 1, 10)]), 1e15).features.map((f) => f.geometry.coordinates.length)).toEqual([2, 2]));
  it("cross the antimeridian without wrapping round the world", () => expect(trackLines(track([pt(0, 0, 179), pt(1, 0, -179), pt(2, 0, -178)]), 1e15).features[0]!.geometry.coordinates.map((c) => c[0])).toEqual([179, 181, 182]));
  it("separate past from future orbits", () => expect(trackLines(track([pt(0, 0, 0), pt(1, 0, 1), pt(2, 0, 2), pt(3, 0, 3)], "estimated"), 1.5 * 60_000).features.map((f) => f.properties!.kind)).toEqual(["past", "future"]));
});

describe("geometry", () => {
  it("snaps outward", () => { const [w, s, e, n] = snapBounds([-0.31, 51.4, 0.11, 51.6], 10); expect(w).toBeLessThanOrEqual(-0.31); expect(s).toBeLessThanOrEqual(51.4); expect(e).toBeGreaterThanOrEqual(0.11); expect(n).toBeGreaterThanOrEqual(51.6); });
  it("is stable for small pans", () => expect(snapBounds([0.21, 51.43, 0.31, 51.46], 10)).toEqual(snapBounds([0.22, 51.44, 0.32, 51.47], 10)));
  it("asks for the world when zoomed out", () => expect(snapBounds([-200, -80, 200, 80], 2.5)).toEqual([-180, -90, 180, 90]));
  it("counts points on screen, across the antimeridian too", () => { expect(inBounds([-179, 0], [170, -10, 190, 10])).toBe(true); expect(inBounds([100, 0], [170, -10, 190, 10])).toBe(false); });
  it("puts the sun over the tropics at the solstice, near Greenwich at noon", () => { const s = sunPosition(Date.parse("2026-06-21T12:00:00Z")); expect(s.lat).toBeCloseTo(23.43, 1); expect(Math.abs(s.lng)).toBeLessThan(1); });
  it("closes the night polygon over the dark pole", () => { const r = nightPolygon(Date.parse("2026-12-27T12:00:00Z")).geometry.coordinates[0]!; expect(r[0]).toEqual(r.at(-1)); expect(r.some((c) => c[1] === 90)).toBe(true); });
});

describe("formatting", () => {
  const now = Date.parse("2026-01-01T12:00:00Z");
  it("states ages", () => expect([4, 60, 600, 7200, 259200].map((s) => age(new Date(now - s * 1000).toISOString(), now))).toEqual(["just now", "60 s ago", "10 min ago", "2 h ago", "3 days ago"]));
  it("handles missing times", () => { expect(age(null)).toBe("unknown"); expect(clock("nope", "utc")).toBe("unknown"); });
  it("uses the chosen units", () => { expect(speed(100, "metric")).toBe("360 km/h"); expect(speed(10, "nautical")).toBe("19.4 kn"); expect(altitude(10000, "imperial")).toBe("32,808 ft"); expect(altitude(421000, "metric")).toBe("421 km"); expect(temperature(0, "imperial")).toBe("32 °F"); });
  it("writes positions", () => { expect(coord(-33.5, 151.25, 2)).toBe("33.50° S  151.25° E"); expect(wrapLng(190)).toBe(-170); expect(heading(359.8)).toBe("000° N"); });
  it("names countries", () => { expect(withCountry("RTM, Rotterdam, NL")).toBe("RTM, Rotterdam, Netherlands"); expect(withCountry("Saved location")).toBe("Saved location"); });
  it("names cluster images by content", () => expect(clusterIcon({ cluster: true, count: 60, mix: { aviation: 45, weather: 15 } })).toBe("cl|2|0.0.15.0.5.0.0"));
  it("backs off and respects the server's hint", () => { expect([1, 2, 3, 9].map((n) => retryDelay(n))).toEqual([4, 8, 16, 120]); expect(retryDelay(1, 300)).toBe(300); });
});
