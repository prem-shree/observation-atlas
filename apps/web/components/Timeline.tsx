"use client";
import { useEffect, useRef, useState } from "react";
import { COLOR, LABEL } from "@/lib/categories";
import { clock, count } from "@/lib/format";
import { useMap, usePrefs } from "@/lib/store";
import type { CategoryId } from "@/lib/types";
import { Glyph } from "./Glyph";
import { useNow, useTimeline } from "./hooks";

const RATES = [10, 60, 300, 900], SPANS = [1, 6, 24, 48], LANES: CategoryId[] = ["aviation", "maritime", "weather"];
const AGES: [number | null, string][] = [[null, "Any age"], [1, "Past hour"], [6, "Past 6 h"], [24, "Past day"]];

export function Timeline() {
  const { timelineOpen, at, playing, rate, maxAgeHours, set } = useMap(), mode = usePrefs((s) => s.clock);
  const [hours, setHours] = useState(6), now = useNow(5000), q = useTimeline(hours, timelineOpen), track = useRef<HTMLDivElement>(null);
  const start = now - hours * 3600_000;

  // Playback advances the replay clock; reaching the present returns to live.
  useEffect(() => {
    if (!playing || !timelineOpen) return;
    const t = setInterval(() => {
      const s = useMap.getState(), next = (s.at ?? Date.now() - 3600_000) + s.rate * 500;
      s.set(next >= Date.now() ? { at: null, playing: false } : { at: next });
    }, 500);
    return () => clearInterval(t);
  }, [playing, timelineOpen]);
  if (!timelineOpen) return null;

  const seek = (ms: number) => set({ at: ms >= now - 15_000 ? null : Math.max(ms, now - 47.9 * 3600_000) });
  const fromEvent = (e: React.PointerEvent) => { const r = track.current!.getBoundingClientRect(); seek(start + Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * (now - start)); };
  const cats = q.data?.categories ?? {}, any = LANES.some((c) => cats[c]?.length), pos = at ? ((at - start) / (now - start)) * 100 : 100;
  const ticks = Array.from({ length: 7 }, (_, i) => start + ((now - start) * i) / 6);
  return (
    <section aria-label="Timeline" className="panel z-10 flex-none border-t border-line px-3 pb-2 pt-2.5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <button className="btn" aria-label={playing ? "Pause replay" : "Play recorded history"} onClick={() => set({ playing: !playing, at: at ?? start })}><Glyph name={playing ? "pause" : "play"} size={13} />{playing ? "Pause" : "Play"}</button>
        <div className="flex gap-1" role="group" aria-label="Playback speed">{RATES.map((r) => <button key={r} className="btn num !min-h-7 !px-1.5" aria-pressed={r === rate} onClick={() => set({ rate: r })}>{r}×</button>)}</div>
        <span className="num min-w-36">{at ? clock(at, mode, { date: true, seconds: rate < 60 }) : "Now"}</span>
        {at && <button className="btn !min-h-7" onClick={() => set({ at: null, playing: false })}>Back to now</button>}
        <div className="ml-auto flex flex-wrap items-center gap-x-3 gap-y-2">
          <label className="flex items-center gap-2 text-soft"><span className="max-md:hidden">Show reports from</span>
            <select className="field !w-auto !py-1" disabled={!!at} value={maxAgeHours ?? ""} title={at ? "Applies to the present only" : undefined} onChange={(e) => set({ maxAgeHours: e.target.value ? Number(e.target.value) : null })}>{AGES.map(([v, l]) => <option key={l} value={v ?? ""}>{l}</option>)}</select></label>
          <div className="flex gap-1" role="group" aria-label="Timeline span">{SPANS.map((h) => <button key={h} className="btn num !min-h-7 !px-1.5" aria-pressed={h === hours} onClick={() => setHours(h)}>{h} h</button>)}</div>
          <button className="icon-btn !size-7" aria-label="Close timeline" onClick={() => set({ timelineOpen: false, at: null, playing: false })}><Glyph name="close" size={13} /></button>
        </div>
      </div>
      <div className="mt-2 flex gap-3">
        <div className="flex w-32 flex-none flex-col text-[12px] text-soft max-md:hidden">{LANES.map((c) => <span key={c} className="h-4 truncate leading-4">{LABEL[c]}</span>)}</div>
        <div className="min-w-0 flex-1">
          <div ref={track} role="slider" tabIndex={0} aria-label="Replay time" aria-valuemin={start} aria-valuemax={now} aria-valuenow={at ?? now} aria-valuetext={at ? clock(at, mode, { date: true }) : "Now"} className="relative touch-none select-none"
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); set({ playing: false }); fromEvent(e); }} onPointerMove={(e) => { if (e.buttons) fromEvent(e); }}
            onKeyDown={(e) => { const step = { ArrowLeft: -300_000, ArrowRight: 300_000, PageDown: -3600_000, PageUp: 3600_000 }[e.key]; if (step) { e.preventDefault(); seek((at ?? now) + step); } else if (e.key === "End") seek(now); else if (e.key === "Home") seek(start); }}>
            {LANES.map((c) => { const lane = cats[c] ?? [], max = Math.max(1, ...lane.map((l) => l[1])), w = ((q.data?.bucket_sec ?? 900) * 1000 * 100) / (now - start); return (
              <div key={c} className="relative h-4 overflow-hidden border-b border-line">{lane.map(([t, n]) => { const l = ((t * 1000 - start) / (now - start)) * 100; return l + w > 0 ? <i key={t} title={`${count(n)} reports`} className="absolute bottom-0" style={{ left: `${l}%`, width: `max(${w}% - 1px, 1px)`, height: `${20 + Math.sqrt(n / max) * 70}%`, background: COLOR[c], opacity: 0.75 }} /> : null; })}</div>); })}
            <div className="pointer-events-none absolute -bottom-0.5 -top-0.5 w-px bg-ink" style={{ left: `${Math.min(Math.max(pos, 0), 100)}%` }}><i className="absolute -left-[4px] -top-1 size-[9px] rounded-full border-2 border-panel bg-ink" /></div>
          </div>
          <div className="num mt-1 flex justify-between text-[11px] text-mute">{ticks.map((t, i) => <span key={i} className={i % 2 ? "max-md:hidden" : ""}>{i === 6 ? "now" : clock(t, mode, { date: hours > 24 }).replace(" UTC", "")}</span>)}</div>
        </div>
      </div>
      <p className="mt-1 text-[12px] text-mute">{q.error ? q.error.message : q.data && !any ? "Nothing recorded yet in this period. History starts when the ingestion worker first runs." : "Bars show what this Atlas recorded. Cameras have no archive. Satellites are computed for the chosen time."}</p>
    </section>
  );
}
