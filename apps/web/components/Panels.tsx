"use client";
import { useState } from "react";
import { CATEGORY_ORDER, COLOR, DOT, LABEL, STATE, TONE } from "@/lib/categories";
import { age, clock, coord, count, duration } from "@/lib/format";
import { useMap, usePrefs } from "@/lib/store";
import type { Source } from "@/lib/types";
import { HOME } from "@/lib/url";
import { Glyph } from "./Glyph";
import { useCategories, useNow, useSources, useStatistics } from "./hooks";

export function Panels() {
  const { panel, set } = useMap();
  if (!panel) return null;
  const title = { overview: "Overview", saved: "Saved locations", sources: "Data sources" }[panel];
  return (
    <section aria-label={title} className={`panel rise absolute bottom-0 left-0 top-0 z-20 flex max-w-full flex-col border-r border-line-strong ${panel === "sources" ? "w-155" : "w-84"}`}>
      <div className="flex h-11 flex-none items-center justify-between border-b border-line pl-4 pr-1.5"><h2 className="text-[15px] font-semibold">{title}</h2><button className="icon-btn" aria-label="Close panel" onClick={() => set({ panel: null })}><Glyph name="close" size={15} /></button></div>
      <div className="scroll min-h-0 flex-1">{panel === "overview" ? <Overview /> : panel === "saved" ? <Saved /> : <Sources />}</div>
    </section>
  );
}

function Overview() {
  const cats = useCategories(), stats = useStatistics(), now = useNow(10_000), mode = usePrefs((s) => s.clock), { set, active } = useMap();
  const max = Math.max(1, ...(cats.data?.categories.map((c) => c.count) ?? [1]));
  if (cats.error) return <p className="p-4 text-soft">{cats.error.message}</p>;
  return (
    <div className="p-4">
      <div className="num text-[30px] leading-none">{stats.data ? count(stats.data.observations) : "···"}</div>
      <p className="mt-1.5 text-soft">places and objects from {stats.data?.sources_reporting ?? "several"} public sources</p>
      <ul className="mt-5 space-y-3">
        {CATEGORY_ORDER.map((id) => { const c = cats.data?.categories.find((x) => x.id === id); return (
          <li key={id} className={active.includes(id) ? "" : "opacity-55"}>
            <div className="flex items-baseline justify-between"><span>{LABEL[id]}</span><span className="num text-soft">{c ? count(c.count) : ""}</span></div>
            {/* Square-root scale: the largest layer is hundreds of times the smallest. */}
            <div className="mt-1 h-1 bg-raised"><div className="h-full" style={{ width: `${Math.sqrt((c?.count ?? 0) / max) * 100}%`, background: COLOR[id] }} /></div>
            <div className="mt-1 text-mute">{id === "satellite" ? "Positions are computed, not measured" : c?.latest_observation ? `Newest report ${age(c.latest_observation, now)}` : id === "infrastructure" ? "Fixed reference sites" : ""}</div>
          </li>); })}
      </ul>
      <p className="mt-2 text-mute">Bars use a square-root scale.</p>
      <div className="mt-5 border-t border-line pt-4">
        <h3 className="font-medium">Recorded history</h3>
        <p className="mt-1 text-soft">{stats.data?.history.oldest ? `This Atlas has recorded positions and readings since ${clock(stats.data.history.oldest, mode, { date: true })}. Camera images are never archived.` : "Nothing has been recorded yet. Tracks build up while the ingestion worker runs."}</p>
        <button className="btn mt-3" onClick={() => set({ timelineOpen: true, panel: null })}><Glyph name="clock" size={15} />Open the timeline</button>
      </div>
    </div>
  );
}

function Saved() {
  const { view, flyTo, set } = useMap(), { saved, set: prefs } = usePrefs(), [name, setName] = useState("");
  const add = () => { prefs({ saved: [{ id: crypto.randomUUID(), name: name.trim() || coord(view.lat, view.lng, 2), view, savedAt: Date.now() }, ...saved].slice(0, 200) }); setName(""); };
  return (
    <div>
      <form className="border-b border-line p-4" onSubmit={(e) => { e.preventDefault(); add(); }}>
        <label htmlFor="save-name" className="mb-1.5 block text-soft">Save the current view as</label>
        <div className="flex gap-1.5"><input id="save-name" className="field" value={name} maxLength={80} placeholder={coord(view.lat, view.lng, 2)} onChange={(e) => setName(e.target.value)} /><button className="btn">Save</button></div>
      </form>
      {!saved.length && <p className="p-4 text-soft">No saved locations. Move the map to a place you want to come back to, then save it here.</p>}
      <ul>{saved.map((s) => (
        <li key={s.id} className="flex items-center border-b border-line hover:bg-hover">
          <button className="min-w-0 flex-1 px-4 py-2.5 text-left" onClick={() => { flyTo(s.view); if (innerWidth < 768) set({ panel: null }); }}><span className="block truncate">{s.name}</span><span className="num text-[12px] text-mute">{coord(s.view.lat, s.view.lng, 2)}</span></button>
          <button className="icon-btn mr-1.5" aria-label={`Delete ${s.name}`} onClick={() => prefs({ saved: saved.filter((x) => x.id !== s.id) })}><Glyph name="trash" size={15} /></button>
        </li>))}</ul>
      <div className="p-4"><button className="btn" onClick={() => flyTo(HOME)}><Glyph name="home" size={15} />World view</button></div>
    </div>
  );
}

const MEDIA: Record<string, string> = { proxy: "Images relayed, as the terms allow", direct: "Loaded from the provider", link_only: "Link only", none: "No media" };
function Sources() {
  const q = useSources(), now = useNow(10_000), flyTo = useMap((s) => s.flyTo);
  if (q.error) return <p className="p-4 text-soft">{q.error.message}</p>;
  if (!q.data) return <div className="space-y-3 p-4">{[0, 1, 2, 3].map((i) => <div key={i} className="sweep h-16 rounded-md bg-raised" />)}</div>;
  return (
    <div className="pb-6">
      <p className="border-b border-line p-4 text-soft">Every record comes from one of these published sources, used within its terms. To ask for something to be removed, select it on the map and use “Report or request removal”.</p>
      {CATEGORY_ORDER.map((c) => { const list = q.data.sources.filter((s) => s.category === c); return list.length > 0 && (
        <section key={c}><h3 className="flex items-center gap-2 px-4 pb-1 pt-4 font-medium" style={{ color: COLOR[c] }}>{LABEL[c]}</h3>{list.map((s) => <SourceRow key={s.id} s={s} now={now} locate={s.coverage_bbox ? () => flyTo({ bbox: s.coverage_bbox! }) : undefined} />)}</section>); })}
      <section className="px-4 pt-6"><h3 className="font-medium">Reviewed and left out</h3>
        <ul className="mt-2 space-y-2.5">{q.data.not_included.map((n) => <li key={n.source_id}><span>{n.name}</span><p className="text-mute">{n.basis}</p></li>)}</ul></section>
      <section className="px-4 pt-6 text-mute"><h3 className="font-medium text-ink">Map data</h3><p className="mt-1">Basemap: OpenFreeMap, © OpenMapTiles, data from OpenStreetMap. Terrain: Mapzen terrain tiles on AWS. Imagery: NASA EOSDIS GIBS. Place search: GeoNames (CC BY 4.0) and Natural Earth.</p></section>
    </div>
  );
}
function SourceRow({ s, now, locate }: { s: Source; now: number; locate?: () => void }) {
  const st = STATE[s.state];
  const row = (k: string, v: React.ReactNode) => v ? <><dt className="text-mute">{k}</dt><dd className="min-w-0 break-words">{v}</dd></> : null;
  return (
    <details className="border-b border-line">
      <summary className="flex list-none items-center gap-3 px-4 py-2.5 hover:bg-hover">
        <i className={`size-2 flex-none rounded-full ${DOT[st.tone]}`} />
        <span className="min-w-0 flex-1"><span className="block truncate">{s.name}</span><span className="block truncate text-mute">{s.organization}, {s.license_name}</span></span>
        <span className="flex-none text-right"><span className="num block">{count(s.observations)}</span><span className={`block ${TONE[st.tone]}`}>{s.state === "healthy" ? age(s.last_success_at, now) : st.label}</span></span>
      </summary>
      <dl className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3 gap-y-1 bg-ground/50 py-3 pl-9 pr-4 text-soft">
        {row("Attribution", s.attribution_text)}{row("Licence", s.license_url ? <a className="underline underline-offset-2 hover:text-ink" href={s.license_url} target="_blank" rel="noreferrer">{s.license_name}</a> : s.license_name)}
        {row("Coverage", <>{s.coverage}{locate && <button className="ml-2 underline underline-offset-2 hover:text-ink" onClick={locate}>Show on map</button>}</>)}{row("Provider updates", s.update_frequency)}{row("Atlas checks", `every ${duration(s.interval_sec)}`)}
        {row("Rate limit", s.rate_limit)}{row("Media", MEDIA[s.media_policy])}{row("Format", s.data_format)}{row("Access", s.auth === "none" ? "Open, no key" : s.auth)}{row("Notes", s.notes)}
        {row("Links", <span className="flex flex-wrap gap-x-3">{([["Provider", s.attribution_url], ["Documentation", s.docs_url], ["Terms", s.terms_url]] as const).map(([l, u]) => u && <a key={l} className="underline underline-offset-2 hover:text-ink" href={u} target="_blank" rel="noreferrer">{l}</a>)}</span>)}
      </dl>
    </details>
  );
}
