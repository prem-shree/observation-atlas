"use client";
import { useState } from "react";
import { CATEGORY_ORDER, COLOR, DOT, LABEL, STATE } from "@/lib/categories";
import { age, compact, count } from "@/lib/format";
import type { GlyphName } from "@/lib/icons";
import { type Panel, useMap, usePrefs } from "@/lib/store";
import type { Category, CategoryId } from "@/lib/types";
import { Glyph } from "./Glyph";
import { useCategories, useNow, useStatistics } from "./hooks";
import { Switch } from "./TopBar";

const SHORT_GLYPH: Record<CategoryId, GlyphName> = { traffic_camera: "traffic_camera", webcam: "webcam", aviation: "aviation", maritime: "maritime", weather: "weather", satellite: "satellite", infrastructure: "infrastructure" };

function worst(c?: Category) {
  const live = c?.sources.filter((s) => s.state !== "disabled" && s.state !== "awaiting_credentials") ?? [];
  return live.find((s) => s.state === "quarantined") ?? live.find((s) => s.state === "degraded");
}

function LayerRow({ id, data, loading, failed }: { id: CategoryId; data?: Category; loading: boolean; failed: boolean }) {
  const [open, setOpen] = useState(false);
  const { active, hidden, toggleCategory, toggleSub, result, sidebarOpen, at } = useMap();
  const on = active.includes(id), problem = worst(data), noHistory = !!at && result?.no_history.includes(id), now = useNow(30_000);
  const total = data?.subcategories.filter((s) => !hidden.includes(`${id}.${s.id}`)).reduce((n, s) => n + s.count, 0);
  if (!sidebarOpen) return (
    <button className="icon-btn mx-auto my-0.5 max-md:hidden" aria-pressed={on} title={`${LABEL[id]}: ${on ? "on" : "off"}`} aria-label={LABEL[id]} onClick={() => toggleCategory(id)}>
      <Glyph name={SHORT_GLYPH[id]} style={{ color: on ? COLOR[id] : "var(--color-mute)" }} />
    </button>
  );
  return (
    <li>
      <div className="group flex h-9 items-center gap-2 pr-3 hover:bg-hover">
        <button className="flex h-full min-w-0 flex-1 items-center gap-2.5 pl-3 text-left" aria-expanded={open} onClick={() => setOpen(!open)}>
          <Glyph name={SHORT_GLYPH[id]} size={17} style={{ color: on ? COLOR[id] : "var(--color-mute)" }} className="flex-none" />
          <span className={`truncate ${on ? "" : "text-mute"}`}>{LABEL[id]}</span>
          <Glyph name="chevron" size={11} className={`flex-none text-mute transition-transform ${open ? "rotate-90" : ""}`} />
          {(problem || failed) && <span title={failed ? "Counts could not be loaded" : `${problem!.name}: ${STATE[problem!.state].label}`} className={problem?.state === "quarantined" || failed ? "text-bad" : "text-warn"}><Glyph name="warning" size={13} /></span>}
        </button>
        <span className="num text-[12px] text-soft">{noHistory ? "no archive" : loading ? <i className="sweep block h-2.5 w-7 rounded-sm bg-raised" /> : total === undefined ? "" : compact(total)}</span>
        <Switch on={on} label={`Show ${LABEL[id]}`} color={COLOR[id]} onChange={() => toggleCategory(id)} />
      </div>
      {open && data && (
        <div className="border-b border-line bg-ground/50 py-1.5 pl-10 pr-3">
          {data.subcategories.map((s) => {
            const shown = on && !hidden.includes(`${id}.${s.id}`);
            return (
              <button key={s.id} role="checkbox" aria-checked={shown} onClick={() => { if (!on && !hidden.includes(`${id}.${s.id}`)) toggleCategory(id); else toggleSub(`${id}.${s.id}`); }} className="flex h-7 w-full items-center gap-2 text-left text-soft hover:text-ink">
                <i className="grid size-3 flex-none place-items-center rounded-sm border" style={{ borderColor: shown ? COLOR[id] : "var(--color-line-strong)", background: shown ? COLOR[id] : "transparent" }} />
                <span className="flex-1 truncate">{s.label}</span><span className="num text-[12px] text-mute">{count(s.count)}</span>
              </button>
            );
          })}
          <ul className="mt-1.5 border-t border-line pt-1.5">
            {data.sources.map((s) => <li key={s.id} className="flex items-center gap-2 py-0.5 text-mute"><i className={`size-1.5 flex-none rounded-full ${DOT[STATE[s.state].tone]}`} /><span className="flex-1 truncate">{s.name}</span><span className="flex-none">{s.state === "healthy" ? age(s.last_success_at, now) : STATE[s.state].label}</span></li>)}
          </ul>
        </div>
      )}
    </li>
  );
}

function PanelButton({ id, label, icon, extra }: { id: Exclude<Panel, null>; label: string; icon: GlyphName; extra?: React.ReactNode }) {
  const { panel, set, sidebarOpen } = useMap(), on = panel === id;
  if (!sidebarOpen) return <button className="icon-btn mx-auto my-0.5 max-md:hidden" title={label} aria-label={label} aria-pressed={on} onClick={() => set({ panel: on ? null : id })}><Glyph name={icon} /></button>;
  return (
    <button aria-expanded={on} onClick={() => set({ panel: on ? null : id, mobileNav: false })} className={`flex h-9 w-full items-center gap-2.5 px-3 text-left hover:bg-hover ${on ? "bg-hover" : ""}`}>
      <Glyph name={icon} size={17} className="text-soft" /><span className="flex-1">{label}</span><span className="num text-[12px] text-soft">{extra}</span>
    </button>
  );
}

export function Sidebar() {
  const { sidebarOpen, mobileNav, set } = useMap();
  const cats = useCategories(), stats = useStatistics(), saved = usePrefs((s) => s.saved.length);
  const by = new Map(cats.data?.categories.map((c) => [c.id, c]));
  return (
    <>
      {mobileNav && <button className="fixed inset-0 z-30 bg-black/50 md:hidden" aria-label="Close menu" onClick={() => set({ mobileNav: false })} />}
      <nav aria-label="Observation layers" className={`panel scroll z-30 flex flex-none flex-col border-r border-line transition-[width] duration-150 ${sidebarOpen ? "w-74" : "w-12 max-md:w-74"} max-md:fixed max-md:bottom-0 max-md:left-0 max-md:top-12 max-md:transition-transform ${mobileNav ? "" : "max-md:-translate-x-full max-md:invisible"}`}>
        <div className="py-1.5"><PanelButton id="overview" label="Overview" icon="overview" extra={stats.data ? compact(stats.data.observations) : ""} /></div>
        <ul className="border-y border-line py-1.5">{CATEGORY_ORDER.map((c) => <LayerRow key={c} id={c} data={by.get(c)} loading={cats.isPending} failed={!!cats.error} />)}</ul>
        <div className="py-1.5">
          <PanelButton id="saved" label="Saved Locations" icon="saved" extra={saved || ""} />
          <PanelButton id="sources" label="Data Sources" icon="sources" extra={stats.data ? Object.values(stats.data.sources).reduce((a, b) => a + (b ?? 0), 0) : ""} />
        </div>
        <div className="mt-auto border-t border-line p-1 max-md:hidden">
          <button className="icon-btn" aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"} title={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"} onClick={() => set({ sidebarOpen: !sidebarOpen })}><Glyph name="collapse" className={sidebarOpen ? "" : "rotate-180"} /></button>
        </div>
      </nav>
    </>
  );
}
