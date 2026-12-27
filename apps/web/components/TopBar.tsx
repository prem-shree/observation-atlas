"use client";
import { useCallback, useRef, useState } from "react";
import { DOT, STATE } from "@/lib/categories";
import { age, clock } from "@/lib/format";
import { useMap, usePrefs } from "@/lib/store";
import type { SourceState } from "@/lib/types";
import { Glyph, Logo } from "./Glyph";
import { useNow, useOutside, useStatistics } from "./hooks";
import { Search } from "./Search";

function Popover({ label, icon, children, wide }: { label: string; icon: React.ReactNode; children: React.ReactNode; wide?: boolean }) {
  const [open, setOpen] = useState(false), ref = useRef<HTMLDivElement>(null);
  const close = useCallback(() => setOpen(false), []);
  useOutside(ref, close, open);
  return (
    <div ref={ref} className="relative">
      <button className="icon-btn" aria-label={label} title={label} aria-expanded={open} onClick={() => setOpen(!open)}>{icon}</button>
      {open && <div role="dialog" aria-label={label} className={`panel rise absolute right-0 top-full z-50 mt-1.5 rounded-md border border-line-strong p-3 shadow-2xl shadow-black/50 max-md:fixed max-md:inset-x-2 max-md:top-13 ${wide ? "w-80" : "w-68"} max-md:w-auto`}>{children}</div>}
    </div>
  );
}
function Choice<T extends string | number>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <fieldset className="mb-3">
      <legend className="mb-1.5 text-soft">{label}</legend>
      <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${options.length}, minmax(0,1fr))` }}>{options.map(([v, l]) => <button key={String(v)} className="btn !px-1" aria-pressed={v === value} onClick={() => onChange(v)}>{l}</button>)}</div>
    </fieldset>
  );
}
export function Toggle({ label, note, on, onChange }: { label: string; note?: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 py-1.5">
      <span><span className="block">{label}</span>{note && <span className="block text-mute">{note}</span>}</span>
      <Switch on={on} label={label} onChange={onChange} />
    </label>
  );
}
export function Switch({ on, label, onChange, color }: { on: boolean; label: string; onChange: (v: boolean) => void; color?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={(e) => { e.preventDefault(); e.stopPropagation(); onChange(!on); }}
      className="relative h-4 w-7 flex-none rounded-full border transition-colors before:absolute before:-inset-2.5" style={{ borderColor: on ? (color ?? "var(--color-ink)") : "var(--color-line-strong)", background: on ? (color ?? "var(--color-ink)") : "transparent" }}>
      <i className="absolute top-1/2 size-2.5 -translate-y-1/2 rounded-full transition-[left]" style={{ left: on ? 14 : 2, background: on ? "var(--color-ground)" : "var(--color-mute)" }} />
    </button>
  );
}

function LiveStatus() {
  const stats = useStatistics(), { at, set } = useMap(), mode = usePrefs((s) => s.clock), now = useNow();
  const s = stats.data, last = s?.last_hour.last_success, bad = (s?.sources.degraded ?? 0) + (s?.sources.quarantined ?? 0);
  const tone = stats.error ? "bad" : !s ? "mute" : last && now - Date.parse(last) > 600_000 ? "warn" : bad ? "warn" : "ok";
  if (at) return <button className="btn whitespace-nowrap border-warn !text-warn" onClick={() => set({ at: null, playing: false })} title="Return to the present">Replay<span className="num max-md:hidden">{clock(at, mode)}</span></button>;
  return (
    <Popover wide label="Data status" icon={<i className={`size-2 rounded-full ${DOT[tone]}`} />}>
      <div className="mb-2 font-medium">{stats.error ? "Server unreachable" : tone === "ok" ? "All feeds are updating" : tone === "warn" ? "Some feeds are behind" : "Checking feeds"}</div>
      {s && <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-soft">
        <dt>Last successful update</dt><dd className="num text-ink">{age(last, now)}</dd>
        <dt>Runs in the last hour</dt><dd className="num text-ink">{s.last_hour.runs}</dd>
        <dt>Failed runs</dt><dd className="num text-ink">{s.last_hour.errors}</dd>
        {(Object.entries(s.sources) as [SourceState, number][]).map(([k, n]) => <div key={k} className="contents"><dt className="flex items-center gap-2"><i className={`size-1.5 rounded-full ${DOT[STATE[k].tone]}`} />{STATE[k].label}</dt><dd className="num text-ink">{n}</dd></div>)}
      </dl>}
      <button className="btn mt-3 w-full" onClick={() => set({ panel: "sources" })}>See data sources</button>
    </Popover>
  );
}

export function TopBar() {
  const { basemap, globe, terrain, timelineOpen, mobileNav, at, set } = useMap();
  const p = usePrefs(), now = useNow();
  const file = useRef<HTMLInputElement>(null);
  function exportSaved() {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify({ atlas: 1, saved: p.saved }, null, 2)], { type: "application/json" }));
    a.download = "atlas-saved-locations.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  async function importSaved(f: File) {
    try {
      const d = JSON.parse(await f.text()) as { saved?: { name: unknown; view: Record<string, unknown> }[] };
      const good = (d.saved ?? []).filter((s) => typeof s.name === "string" && ["lat", "lng", "zoom"].every((k) => Number.isFinite(s.view?.[k])));
      p.set({ saved: [...p.saved, ...good.map((s) => ({ id: crypto.randomUUID(), name: String(s.name).slice(0, 80), savedAt: Date.now(), view: { lat: Number(s.view.lat), lng: Number(s.view.lng), zoom: Number(s.view.zoom), bearing: Number(s.view.bearing) || 0, pitch: Number(s.view.pitch) || 0 } }))].slice(0, 200) });
    } catch { alert("That file is not an Atlas export."); }
  }
  return (
    <header className="panel relative z-40 flex h-12 flex-none items-center gap-2 border-b border-line px-2">
      <button className="icon-btn md:hidden" aria-label="Layers and menu" aria-expanded={mobileNav} onClick={() => set({ mobileNav: !mobileNav })}><Glyph name="menu" /></button>
      <a href="/" className="flex flex-none items-center gap-2 pl-1 pr-3 max-md:hidden lg:w-66"><Logo /><span className="text-[15px] font-semibold tracking-tight max-lg:hidden">Observation Atlas</span></a>
      <div className="flex min-w-0 flex-1 md:justify-center"><Search /></div>
      <div className="flex flex-none items-center gap-0.5 lg:w-66 lg:justify-end">
        <button className="btn num whitespace-nowrap border-transparent max-lg:hidden" aria-pressed={timelineOpen} title="Show or hide the timeline" onClick={() => set({ timelineOpen: !timelineOpen })}><Glyph name="clock" size={15} />{clock(now, p.clock, { seconds: false })}</button>
        <button className="icon-btn lg:hidden" aria-label="Timeline" aria-pressed={timelineOpen} onClick={() => set({ timelineOpen: !timelineOpen })}><Glyph name="clock" /></button>
        <div className={at ? "" : "max-md:hidden"}><LiveStatus /></div>
        <Popover label="Map style" icon={<Glyph name="layers" />}>
          <Choice label="Basemap" value={basemap} options={[["dark", "Dark"], ["imagery", "Imagery"]]} onChange={(v) => set({ basemap: v })} />
          {basemap === "imagery" && <p className="-mt-1 mb-3 text-mute">NASA VIIRS true colour, one image per day. It is not live.</p>}
          <Choice label="Projection" value={globe ? "globe" : "flat"} options={[["flat", "Flat"], ["globe", "Globe"]]} onChange={(v) => set({ globe: v === "globe" })} />
          <Toggle label="Terrain and buildings" on={terrain} onChange={(v) => set({ terrain: v })} />
          <Toggle label="Place labels" on={p.labels} onChange={(v) => p.set({ labels: v })} />
          <Toggle label="Night shading" on={p.night} onChange={(v) => p.set({ night: v })} />
        </Popover>
        <Popover wide label="Settings" icon={<Glyph name="settings" />}>
          <Choice label="Units" value={p.units} options={[["metric", "Metric"], ["imperial", "Imperial"], ["nautical", "Nautical"]]} onChange={(v) => p.set({ units: v })} />
          <Choice label="Clock" value={p.clock} options={[["utc", "UTC"], ["local", "Local"]]} onChange={(v) => p.set({ clock: v })} />
          <Choice label="Refresh the map every" value={p.refreshSec} options={[[10, "10 s"], [20, "20 s"], [60, "1 min"], [300, "5 min"]]} onChange={(v) => p.set({ refreshSec: v })} />
          <Toggle label="Load camera images automatically" note="Turn off to save data" on={p.autoMedia} onChange={(v) => p.set({ autoMedia: v })} />
        </Popover>
        <Popover wide label="Profile" icon={<Glyph name="user" />}>
          <label className="mb-1.5 block text-soft" htmlFor="profile-name">Display name</label>
          <input id="profile-name" className="field" value={p.name} maxLength={40} placeholder="Optional" onChange={(e) => p.set({ name: e.target.value })} />
          <p className="mt-2 text-mute">Your name, settings and {p.saved.length} saved {p.saved.length === 1 ? "location" : "locations"} stay in this browser. The Atlas has no accounts.</p>
          <div className="mt-3 grid grid-cols-2 gap-1.5">
            <button className="btn" disabled={!p.saved.length} onClick={exportSaved}>Export saved</button><button className="btn" onClick={() => file.current?.click()}>Import saved</button>
            <input ref={file} type="file" accept="application/json" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void importSaved(f); e.target.value = ""; }} />
          </div>
          <a className="btn mt-1.5 w-full" href="/admin">Source administration</a>
        </Popover>
      </div>
    </header>
  );
}
