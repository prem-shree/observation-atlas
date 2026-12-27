"use client";
import { useState } from "react";
import { clock, type Clock } from "@/lib/format";

/** A small time series with a readout. Points are plotted at their real times. */
export function Spark({ label, data, format, color, mode }: { label: string; data: [number, number][]; format: (v: number) => string; color: string; mode: Clock }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 328, H = 44, t0 = data[0]![0], t1 = data.at(-1)![0], vs = data.map((d) => d[1]), lo = Math.min(...vs), hi = Math.max(...vs);
  const x = (t: number) => ((t - t0) / Math.max(t1 - t0, 1)) * W, y = (v: number) => H - 4 - ((v - lo) / Math.max(hi - lo, 1e-9)) * (H - 8);
  const p = data[hover ?? data.length - 1]!;
  return (
    <figure className="mt-3">
      <figcaption className="flex justify-between"><span className="text-soft">{label}</span><span className="num">{format(p[1])} <span className="text-mute">{clock(p[0], mode)}</span></span></figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="mt-1 block w-full" preserveAspectRatio="none" style={{ height: H }} role="img" aria-label={`${label} from ${format(lo)} to ${format(hi)}`}
        onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), t = t0 + ((e.clientX - r.left) / r.width) * (t1 - t0); setHover(data.reduce((b, d, i) => (Math.abs(d[0] - t) < Math.abs(data[b]![0] - t) ? i : b), 0)); }} onPointerLeave={() => setHover(null)}>
        <line x1="0" x2={W} y1={H - 0.5} y2={H - 0.5} stroke="var(--color-line)" />
        <path d={data.map((d, i) => `${i ? "L" : "M"}${x(d[0]).toFixed(1)} ${y(d[1]).toFixed(1)}`).join("")} fill="none" stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        {hover !== null && <line x1={x(p[0])} x2={x(p[0])} y1="0" y2={H} stroke="var(--color-line-strong)" vectorEffect="non-scaling-stroke" />}
      </svg>
      <div className="num flex justify-between text-[11px] text-mute"><span>low {format(lo)}</span><span>high {format(hi)}</span></div>
    </figure>
  );
}
