"use client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { api } from "@/lib/api";
import { COLOR } from "@/lib/categories";
import type { GlyphName } from "@/lib/icons";
import { useMap, usePrefs } from "@/lib/store";
import type { CategoryId, SearchResult } from "@/lib/types";
import { Glyph } from "./Glyph";
import { useOutside } from "./hooks";

type Scope = "all" | "places" | "observations";
const SCOPES: { id: Scope; label: string }[] = [{ id: "all", label: "Everything" }, { id: "places", label: "Places" }, { id: "observations", label: "Observations" }];
const isPlace = (r: SearchResult) => ["coordinates", "city", "country", "saved"].includes(r.kind);

function glyphFor(r: SearchResult): GlyphName {
  if (r.kind === "source") return "sources";
  if (r.kind === "saved") return "saved";
  if (r.kind !== "observation") return r.kind === "country" ? "overview" : "locate";
  if (r.subcategory?.endsWith("airport")) return "airport";
  if (r.subcategory === "port") return "port";
  return (r.category ?? "overview") as GlyphName;
}

const regions = new Intl.DisplayNames(["en"], { type: "region" });
/** Search details end in an ISO country code; people read names. */
export function withCountry(detail: string | null): string | null {
  return detail?.replace(/(^|, )([A-Z]{2})$/, (all, lead: string, code: string) => { try { return lead + (regions.of(code) ?? code); } catch { return all; } }) ?? null;
}

export function Search() {
  const [text, setText] = useState(""), [q, setQ] = useState(""), [open, setOpen] = useState(false), [cursor, setCursor] = useState(0), [scope, setScope] = useState<Scope>("all");
  const box = useRef<HTMLDivElement>(null), input = useRef<HTMLInputElement>(null), listId = useId();
  const saved = usePrefs((s) => s.saved);
  const { flyTo, select, set } = useMap();
  useOutside(box, () => setOpen(false), open);
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 160); return () => clearTimeout(t); }, [text]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const typing = (e.target as HTMLElement).closest("input,textarea,select");
      if ((e.key === "/" && !typing) || (e.key === "k" && (e.metaKey || e.ctrlKey))) { e.preventDefault(); input.current?.focus(); input.current?.select(); }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  const res = useQuery({ queryKey: ["search", q], enabled: q.length > 0, staleTime: 60_000, queryFn: ({ signal }) => api<{ results: SearchResult[] }>(`/search?q=${encodeURIComponent(q.slice(0, 80))}&limit=12`, { signal }) });
  const mine: SearchResult[] = saved.filter((s) => (q ? s.name.toLowerCase().includes(q.toLowerCase()) : true)).slice(0, q ? 4 : 6)
    .map((s) => ({ kind: "saved", id: s.id, name: s.name, detail: "Saved location", latitude: s.view.lat, longitude: s.view.lng, zoom: s.view.zoom }));
  const results = [...mine, ...(q ? (res.data?.results ?? []) : [])].filter((r) => scope === "all" || (scope === "places") === isPlace(r));

  function go(r: SearchResult) {
    setOpen(false); input.current?.blur();
    if (r.kind === "source") { set({ panel: "sources" }); if (r.bbox) flyTo({ bbox: r.bbox }); return; }
    setText(r.name);
    if (r.bbox && r.kind === "country") flyTo({ bbox: r.bbox });
    else flyTo({ lat: r.latitude!, lng: r.longitude!, zoom: r.category === "satellite" ? 3 : (r.zoom ?? 10) });
    if (r.kind === "observation" && r.id) select(r.id);
  }
  function key(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setOpen(true); setCursor((c) => (results.length ? (c + (e.key === "ArrowDown" ? 1 : -1) + results.length) % results.length : 0)); }
    else if (e.key === "Enter" && results[cursor]) go(results[cursor]);
    else if (e.key === "Escape") { setOpen(false); input.current?.blur(); }
  }
  const waiting = q !== text.trim() || res.isFetching;
  return (
    <div ref={box} className="relative w-full max-w-120">
      <Glyph name="search" size={16} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-mute" />
      <input ref={input} id="global-search" value={text} placeholder="Search places, airports, ships, cameras or coordinates" autoComplete="off" spellCheck={false} maxLength={80}
        role="combobox" aria-label="Search" aria-expanded={open} aria-controls={listId} aria-activedescendant={open && results[cursor] ? `${listId}-${cursor}` : undefined}
        className="field !pl-8.5 !pr-9 max-md:text-[16px]" onFocus={() => setOpen(true)} onKeyDown={key} onChange={(e) => { setText(e.target.value); setCursor(0); setOpen(true); }} />
      {text ? <button className="icon-btn absolute right-0.5 top-1/2 !size-7 -translate-y-1/2" aria-label="Clear search" onClick={() => { setText(""); input.current?.focus(); }}><Glyph name="close" size={13} /></button>
        : <kbd className="num absolute right-2.5 top-1/2 -translate-y-1/2 rounded-sm border border-line px-1.5 text-[11px] text-mute max-md:hidden">/</kbd>}
      {open && (text.trim() || mine.length > 0) && (
        <div className="panel rise absolute inset-x-0 top-full z-50 mt-1.5 overflow-hidden rounded-md border border-line-strong shadow-2xl shadow-black/50">
          {text.trim() && <div className="flex gap-1 border-b border-line p-1.5" role="group" aria-label="Limit results">
            {SCOPES.map((s) => <button key={s.id} className="btn !min-h-6.5 !border-transparent !px-2" aria-pressed={scope === s.id} onClick={() => { setScope(s.id); setCursor(0); }}>{s.label}</button>)}
          </div>}
          <ul id={listId} role="listbox" aria-label="Results" className="scroll max-h-[60vh] py-1">
            {results.map((r, i) => (
              <li key={`${r.kind}-${r.id ?? r.name}-${i}`} id={`${listId}-${i}`} role="option" aria-selected={i === cursor} onPointerMove={() => setCursor(i)} onClick={() => go(r)}
                className={`flex cursor-pointer items-center gap-2.5 px-3 py-1.5 ${i === cursor ? "bg-hover" : ""}`}>
                <Glyph name={glyphFor(r)} size={16} style={{ color: r.category ? COLOR[r.category as CategoryId] : "var(--color-mute)" }} />
                <span className="min-w-0 flex-1 truncate">{r.name}</span><span className="max-w-[45%] truncate text-mute">{withCountry(r.detail)}</span>
              </li>
            ))}
            {text.trim() && !results.length && <li className="px-3 py-3 text-mute">{waiting ? "Searching" : res.error ? res.error.message : `Nothing matches “${text.trim()}”. Try a city, an airport code such as JFK, or coordinates.`}</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
