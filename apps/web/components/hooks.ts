"use client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, obsPath } from "@/lib/api";
import { useMap } from "@/lib/store";
import type { Category, Observation, Source, Statistics, TimelineData, Track } from "@/lib/types";

/** Re-render on a timer so ages stay truthful while a page is left open. */
export function useNow(ms = 1000): number {
  const [now, set] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => set(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}
export const useCategories = () => useQuery({ queryKey: ["categories"], queryFn: ({ signal }) => api<{ categories: Category[] }>("/categories", { signal }), refetchInterval: 30_000 });
export const useStatistics = () => useQuery({ queryKey: ["statistics"], queryFn: ({ signal }) => api<Statistics>("/statistics", { signal }), refetchInterval: 30_000 });
export const useSources = (enabled = true) => useQuery({
  queryKey: ["sources"], enabled, refetchInterval: 60_000,
  queryFn: ({ signal }) => api<{ sources: Source[]; not_included: { source_id: string; name: string; decision: string; basis: string; terms_url: string | null }[] }>("/sources", { signal }),
});
export const useTimeline = (hours: number, enabled: boolean) => useQuery({ queryKey: ["timeline", hours], enabled, refetchInterval: 60_000, queryFn: ({ signal }) => api<TimelineData>(`/timeline?hours=${hours}`, { signal }) });
export const useObservation = (id: string | null) => useQuery({
  queryKey: ["observation", id], enabled: !!id, queryFn: ({ signal }) => api<Observation>(`/observations/${obsPath(id!)}`, { signal }),
  refetchInterval: (q) => (q.state.data?.category === "satellite" ? 15_000 : q.state.data?.has_track ? 30_000 : 120_000),
});
export const useTrack = (id: string | null, enabled: boolean, hours: number) => {
  const at = useMap((s) => s.at);
  const key = at ? Math.floor(at / 300_000) * 300_000 : null;
  return useQuery<Track, Error>({
    queryKey: ["track", id, hours, key], enabled: enabled && !!id, refetchInterval: at ? false : 60_000, placeholderData: (prev: Track | undefined) => (prev?.id === id ? prev : undefined),
    queryFn: ({ signal }) => api<Track>(`/tracks/${obsPath(id!)}?hours=${hours}${at ? `&at=${new Date(at).toISOString()}` : ""}`, { signal }),
  });
};
export function useOutside(ref: React.RefObject<HTMLElement | null>, close: () => void, active: boolean) {
  useEffect(() => {
    if (!active) return;
    const down = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) close(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("pointerdown", down); document.addEventListener("keydown", key, true);
    return () => { document.removeEventListener("pointerdown", down); document.removeEventListener("keydown", key, true); };
  }, [ref, close, active]);
}
