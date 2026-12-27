"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { COLOR, DOT, FRESHNESS, LABEL, TONE } from "@/lib/categories";
import { age, altitude, clock, coord, count, duration, heading, speed, temperature, type Units } from "@/lib/format";
import { useMap, usePrefs } from "@/lib/store";
import type { Observation, Track } from "@/lib/types";
import { Glyph } from "./Glyph";
import { useNow, useObservation, useTrack } from "./hooks";
import { MediaPlayer } from "./MediaPlayer";
import { Spark } from "./Spark";

export function Drawer() {
  const { selected, select } = useMap();
  const q = useObservation(selected);
  if (!selected) return null;
  return (
    <aside key={selected} aria-label="Observation details" className="panel drawer-in absolute bottom-0 right-0 top-0 z-20 flex w-92 flex-col border-l border-line-strong max-md:left-0 max-md:top-auto max-md:h-[62%] max-md:w-auto max-md:border-l-0 max-md:border-t">
      {q.data ? <Detail o={q.data} close={() => select(null)} /> : (
        <>
          <div className="flex h-12 items-center justify-end border-b border-line px-1.5"><button className="icon-btn" aria-label="Close details" onClick={() => select(null)}><Glyph name="close" size={15} /></button></div>
          {q.error ? <div className="p-4"><p>{(q.error as { status?: number }).status === 404 ? "This observation is no longer available. It may have left coverage or been withdrawn by its source." : q.error.message}</p><button className="btn mt-3" onClick={() => void q.refetch()}>Try again</button></div>
            : <div className="space-y-3 p-4" role="status" aria-label="Loading details"><div className="sweep h-5 w-2/3 rounded-sm bg-raised" /><div className="sweep h-40 rounded-sm bg-raised" /><div className="sweep h-24 rounded-sm bg-raised" /></div>}
        </>)}
    </aside>
  );
}

function Detail({ o, close }: { o: Observation; close: () => void }) {
  const [hours, setHours] = useState(6);
  const now = useNow(), { units, clock: mode } = usePrefs(), { at, set, flyTo, view } = useMap(), track = useTrack(o.id, o.has_track, hours);
  useEffect(() => { set({ track: track.data && o.category !== "weather" ? track.data : null }); }, [track.data, o.category, set]);
  useEffect(() => () => set({ track: null }), [set]);
  const past = at && track.data?.points.findLast((p) => Date.parse(p.observed_at) <= at);
  const f = o.source_type === "stream" && !o.observed_at ? { label: "Live while it plays", tone: "mute" as const, note: "The stream comes straight from the operator. Still images carry their own time." } : FRESHNESS[at && o.has_track && o.category !== "satellite" ? "historical" : o.freshness];
  const lat = past ? past.latitude : o.latitude, lng = past ? past.longitude : o.longitude, seen = past ? past.observed_at : o.observed_at;
  const hdg = past ? past.heading : o.heading, alt = past ? past.altitude : o.altitude;
  return (
    <>
      <header className="flex flex-none items-start gap-2 border-b border-line py-2.5 pl-4 pr-1.5">
        <div className="min-w-0 flex-1">
          <h2 className="text-[16px] font-semibold leading-snug">{o.name}</h2>
          <p className="mt-0.5 flex items-center gap-1.5 text-soft"><i className="size-1.5 rounded-full" style={{ background: COLOR[o.category] }} />{LABEL[o.category]}{o.subcategory_label ? `, ${o.subcategory_label.toLowerCase()}` : ""}</p>
        </div>
        <button className="icon-btn" title="Centre on map" aria-label="Centre on map" onClick={() => flyTo({ lat, lng, zoom: Math.max(view.zoom, o.category === "satellite" ? 3 : 11) })}><Glyph name="locate" size={16} /></button>
        <button className="icon-btn" aria-label="Close details" onClick={close}><Glyph name="close" size={15} /></button>
      </header>
      <div className="scroll min-h-0 flex-1">
        {at && o.media.length > 0 ? <p className="border-b border-line p-4 text-soft">Camera images are not archived, so there is nothing to replay. Return to the present to see this camera.</p> : <MediaPlayer key={o.id} media={o.media} name={o.name} />}
        <section className="border-b border-line px-4 py-3">
          <div className="flex items-center gap-2"><i className={`size-2 rounded-full ${DOT[f.tone]}`} /><span className={`font-medium ${TONE[f.tone]}`}>{f.label}</span>{seen && o.category !== "satellite" && o.source_type !== "static_location" && <span className="text-soft">{at ? clock(seen, mode, { date: true, seconds: true }) : age(seen, now)}</span>}</div>
          <p className="mt-1 text-mute">{f.note}</p>
          {o.availability_status === "offline" && <p className="mt-1.5 text-warn">The operator reports this site as out of service.</p>}
          {typeof o.metadata.notice === "string" && <p className="mt-1.5 text-bad">{o.metadata.notice}</p>}
        </section>
        <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 border-b border-line px-4 py-3">
          <Row k="Position" v={<button className="num whitespace-pre-wrap text-left hover:underline" title="Copy coordinates" onClick={() => void navigator.clipboard?.writeText(`${lat.toFixed(6)}, ${lng.toFixed(6)}`)}>{coord(lat, lng)}</button>} />
          {hdg !== null && <Row k={o.source_type === "track" ? "Heading" : "Faces"} v={<span className="num inline-flex items-center gap-1.5"><svg viewBox="0 0 12 12" width="11" height="11" style={{ transform: `rotate(${hdg}deg)` }} aria-hidden><path d="M6 1l3.5 9L6 8 2.5 10z" fill="currentColor" /></svg>{heading(hdg)}</span>} />}
          {alt !== null && !(o.metadata.on_ground === true) && <Row k={o.source_type !== "track" || o.category === "weather" ? "Elevation" : "Altitude"} v={<span className="num">{altitude(alt, units)}</span>} />}
          <Facts o={o} units={units} mode={mode} />
          {o.refresh_interval_sec && o.category !== "satellite" && o.source_type !== "static_location" && <Row k="Expected every" v={duration(o.refresh_interval_sec)} />}
          <Row k="Last seen in feed" v={age(o.last_seen, now)} />
        </dl>
        {o.category === "weather" ? <Readings o={o} track={track.data} loading={track.isPending} at={past ? past.data : null} units={units} hours={hours} setHours={setHours} />
          : o.has_track && <TrackInfo o={o} track={track.data} loading={track.isPending} error={track.error} hours={hours} setHours={setHours} units={units} />}
        <section className="px-4 py-3">
          <h3 className="font-medium">Source</h3>
          <p className="mt-1">{o.source.organization}</p><p className="text-soft">{o.source.attribution_text}</p>
          <p className="mt-1.5 text-soft">Licence: {o.source.license_url ? <a className="underline underline-offset-2 hover:text-ink" href={o.source.license_url} target="_blank" rel="noreferrer">{o.source.license_name}</a> : o.source.license_name}</p>
          {o.source.notes && <p className="mt-1.5 text-mute">{o.source.notes}</p>}
          <div className="mt-3 flex flex-wrap gap-1.5">
            {o.attribution_url && <a className="btn" href={o.attribution_url} target="_blank" rel="noreferrer"><Glyph name="link" size={13} />Original source</a>}
            <Share />
          </div>
          <Removal id={o.id} />
          <p className="num mt-4 break-all text-[11px] text-mute">{o.id}</p>
        </section>
      </div>
    </>
  );
}
const Row = ({ k, v }: { k: string; v: React.ReactNode }) => <><dt className="text-mute">{k}</dt><dd className="min-w-0 break-words">{v}</dd></>;

const FACTS: [string, string, ((v: never, u: Units, mode: "utc" | "local") => React.ReactNode)?][] = [
  ["locality", "Area"], ["near", "Near"], ["county", "County"], ["route", "Route"], ["view", "View"], ["volcano", "Volcano"], ["operator", "Operator"], ["platform", "Platform"],
  ["iata", "IATA"], ["icao", "ICAO"], ["municipality", "City"], ["country", "Country"], ["scheduled_service", "Airline service", (v: boolean) => (v ? "Yes" : "No scheduled service")],
  ["callsign", "Callsign"], ["registration", "Registration"], ["aircraft_type", "Aircraft type"], ["on_ground", "Status", (v: boolean) => (v ? "On the ground" : "Airborne")], ["squawk", "Squawk"], ["position_source", "Position from", (v: string) => v.replaceAll("_", " ")],
  ["speed_ms", "Speed", (v: number, u: Units) => <span className="num">{v > 2000 ? `${(v / 1000).toFixed(2)} km/s` : speed(v, u)}</span>], ["navigation_status", "Status"], ["ship_type", "Type"], ["destination", "Destination (reported)"], ["length_m", "Length", (v: number) => `${v} m`], ["draught_m", "Draught", (v: number) => `${v} m`], ["mmsi", "MMSI"], ["imo", "IMO"],
  ["norad_id", "NORAD ID"], ["international_designator", "Designator"], ["period_min", "Orbital period", (v: number) => `${v.toFixed(1)} min`], ["inclination_deg", "Inclination", (v: number) => `${v.toFixed(2)}°`], ["elements_epoch", "Elements from", (v: string, _u: Units, m: "utc" | "local") => clock(v, m, { date: true })],
  ["capacity_mw", "Capacity", (v: number) => `${count(v)} MW`], ["primary_fuel", "Fuel"], ["owner", "Owner"], ["commissioned", "Commissioned"], ["data_vintage", "Data from"], ["bundled_snapshot", "Bundled copy from"], ["navaid_type", "Type"], ["frequency", "Frequency"], ["associated_airport", "Airport"], ["website_as_published", "Website (as published)"],
];
function Facts({ o, units, mode }: { o: Observation; units: Units; mode: "utc" | "local" }) {
  return <>{FACTS.map(([key, label, fmt]) => { const v = o.metadata[key]; return v === null || v === undefined || v === "" ? null : <Row key={key} k={label} v={fmt ? fmt(v as never, units, mode) : <span className={typeof v === "number" ? "num" : ""}>{String(v)}</span>} />; })}</>;
}

function Hours({ hours, set }: { hours: number; set: (h: number) => void }) {
  return <div className="flex gap-1" role="group" aria-label="History length">{[1, 6, 24].map((h) => <button key={h} className="btn !min-h-6 !px-1.5" aria-pressed={h === hours} onClick={() => set(h)}>{h} h</button>)}</div>;
}
function TrackInfo({ o, track, loading, error, hours, setHours, units }: { o: Observation; track?: Track; loading: boolean; error: Error | null; hours: number; setHours: (h: number) => void; units: Units }) {
  const mode = usePrefs((s) => s.clock), set = useMap((s) => s.set), pts = track?.points ?? [];
  if (o.category === "satellite") return <section className="border-b border-line px-4 py-3"><h3 className="font-medium">Orbit</h3><p className="mt-1 text-soft">The solid line is the past half orbit, the dashed line the next full one. Both are computed from the elements above.</p></section>;
  const alts = pts.filter((p) => p.altitude !== null).map((p) => [Date.parse(p.observed_at), p.altitude!] as [number, number]);
  const speeds = pts.filter((p) => p.speed !== null).map((p) => [Date.parse(p.observed_at), p.speed!] as [number, number]);
  return (
    <section className="border-b border-line px-4 py-3">
      <div className="flex items-center justify-between"><h3 className="font-medium">Recorded track</h3><Hours hours={hours} set={setHours} /></div>
      {loading ? <div className="sweep mt-2 h-10 bg-raised" /> : error ? <p className="mt-1 text-soft">{error.message}</p> : pts.length < 2 ? <p className="mt-1 text-soft">{pts.length ? "One position recorded so far. A line appears after the next report from a new place." : "No positions recorded in this period."}</p> : (
        <>
          <p className="mt-1 text-soft"><span className="num">{pts.length}</span> positions since {clock(pts[0]!.observed_at, mode)}. Breaks in the line are gaps in reception.</p>
          {alts.length > 2 && o.category === "aviation" && <Spark label="Altitude" data={alts} format={(v) => altitude(v, units)} color={COLOR.aviation} mode={mode} />}
          {speeds.length > 2 && <Spark label="Speed" data={speeds} format={(v) => speed(v, units)} color={COLOR[o.category]} mode={mode} />}
          <button className="btn mt-3" onClick={() => set({ timelineOpen: true, at: Date.parse(pts[0]!.observed_at), playing: true })}><Glyph name="play" size={12} />Replay from the start</button>
        </>)}
    </section>
  );
}

const READINGS: [string, string, (v: never, u: Units) => string][] = [
  ["temperature_c", "Air temperature", (v: number, u) => temperature(v, u)], ["water_temperature_c", "Water temperature", (v: number, u) => temperature(v, u)], ["dewpoint_c", "Dew point", (v: number, u) => temperature(v, u)],
  ["wind_speed_ms", "Wind", (v: number, u) => speed(v, u)], ["wind_gust_ms", "Gusts", (v: number, u) => speed(v, u)], ["wind_direction", "Wind from", (v: number) => heading(v)], ["pressure_hpa", "Pressure", (v: number) => `${v} hPa`],
  ["wave_height_m", "Wave height", (v: number, u) => (u === "imperial" ? `${(v * 3.28084).toFixed(1)} ft` : `${v} m`)], ["wave_period_s", "Wave period", (v: number) => `${v} s`], ["visibility_mi", "Visibility", (v: string) => `${v} mi`], ["weather", "Weather codes", (v: string) => v], ["flight_category", "Flight category", (v: string) => v],
];
function Readings({ o, track, loading, at, units, hours, setHours }: { o: Observation; track?: Track; loading: boolean; at: TrackPointData; units: Units; hours: number; setHours: (h: number) => void }) {
  const mode = usePrefs((s) => s.clock), r = (at ?? o.metadata.readings ?? {}) as Record<string, unknown>;
  const series = (key: string) => (track?.points ?? []).filter((p) => typeof p.data?.[key] === "number").map((p) => [Date.parse(p.observed_at), p.data![key] as number] as [number, number]);
  const main = series("temperature_c").length > 2 ? "temperature_c" : "water_temperature_c", temps = series(main), pressure = series("pressure_hpa");
  return (
    <>
      <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 border-b border-line px-4 py-3">{READINGS.map(([k, l, f]) => (r[k] === undefined || r[k] === null ? null : <Row key={k} k={l} v={<span className="num">{f(r[k] as never, units)}</span>} />))}
        {typeof o.metadata.raw === "string" && !at && <Row k="Raw report" v={<span className="num text-[12px] text-soft">{o.metadata.raw}</span>} />}</dl>
      <section className="border-b border-line px-4 py-3">
        <div className="flex items-center justify-between"><h3 className="font-medium">Recorded readings</h3><Hours hours={hours} set={setHours} /></div>
        {loading ? <div className="sweep mt-2 h-10 bg-raised" /> : temps.length > 2 ? <><Spark label={main === "temperature_c" ? "Air temperature" : "Water temperature"} data={temps} format={(v) => temperature(v, units)} color={COLOR.weather} mode={mode} />{pressure.length > 2 && <Spark label="Pressure" data={pressure} format={(v) => `${v.toFixed(1)} hPa`} color="#8fa5a0" mode={mode} />}</> : <p className="mt-1 text-soft">Not enough readings recorded yet for a chart. Most stations report hourly.</p>}
      </section>
    </>
  );
}
type TrackPointData = Record<string, number | string> | null | undefined;

function Share() {
  const [done, setDone] = useState(false);
  return <button className="btn" onClick={() => { void navigator.clipboard?.writeText(location.href).then(() => { setDone(true); setTimeout(() => setDone(false), 1800); }); }}><Glyph name="share" size={13} />{done ? "Link copied" : "Copy link"}</button>;
}
function Removal({ id }: { id: string }) {
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle"), [error, setError] = useState("");
  async function send(form: FormData) {
    setState("sending"); setError("");
    try { await api("/takedown", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ observation_id: id, contact: form.get("contact"), reason: form.get("reason") }) }); setState("sent"); }
    catch (e) { setError((e as Error).message); setState("idle"); }
  }
  return (
    <details className="mt-3 text-soft">
      <summary className="w-fit hover:text-ink">Report or request removal</summary>
      {state === "sent" ? <p role="status" className="mt-2">Request received. An administrator will review it.</p> : (
        <form className="mt-2 space-y-2" onSubmit={(e) => { e.preventDefault(); void send(new FormData(e.currentTarget)); }}>
          <label className="block"><span className="mb-1 block">What is wrong</span><textarea name="reason" required minLength={10} maxLength={4000} rows={3} className="field" /></label>
          <label className="block"><span className="mb-1 block">How to reach you</span><input name="contact" required minLength={3} maxLength={200} className="field" placeholder="Email or phone" /></label>
          {error && <p role="alert" className="text-bad">{error}</p>}
          <button className="btn" disabled={state === "sending"}>{state === "sending" ? "Sending" : "Send request"}</button>
        </form>)}
    </details>
  );
}
