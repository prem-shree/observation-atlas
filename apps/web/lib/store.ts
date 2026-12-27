import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { DEFAULT_ACTIVE, DEFAULT_HIDDEN } from "./categories";
import type { Clock, Units } from "./format";
import type { CategoryId, Track, ViewportResult } from "./types";
import { type Basemap, HOME, type Shared, type ViewState } from "./url";

export type Panel = "overview" | "saved" | "sources" | null;
export interface SavedPlace { id: string; name: string; view: ViewState; savedAt: number }

interface MapState {
  view: ViewState; bounds: [number, number, number, number] | null; cursor: [number, number] | null;
  active: CategoryId[]; hidden: string[]; basemap: Basemap; globe: boolean; terrain: boolean; selected: string | null;
  at: number | null; playing: boolean; rate: number; maxAgeHours: number | null;
  panel: Panel; timelineOpen: boolean; sidebarOpen: boolean; mobileNav: boolean;
  result: ViewportResult["meta"] | null; track: Track | null; mapError: string | null;
  flight: { target: Partial<ViewState> & { bbox?: number[] }; n: number } | null;
  set: (patch: Partial<MapState>) => void;
  toggleCategory: (c: CategoryId) => void;
  toggleSub: (key: string) => void;
  select: (id: string | null) => void;
  flyTo: (target: Partial<ViewState> & { bbox?: number[] }) => void;
  hydrate: (s: Shared) => void;
}

export const useMap = create<MapState>()((set) => ({
  view: HOME, bounds: null, cursor: null, active: DEFAULT_ACTIVE, hidden: DEFAULT_HIDDEN, basemap: "dark", globe: false, terrain: false, selected: null,
  at: null, playing: false, rate: 60, maxAgeHours: null, panel: null, timelineOpen: false, sidebarOpen: true, mobileNav: false,
  result: null, track: null, mapError: null, flight: null,
  set,
  toggleCategory: (c) => set((s) => ({ active: s.active.includes(c) ? s.active.filter((x) => x !== c) : [...s.active, c] })),
  toggleSub: (key) => set((s) => {
    const cat = key.split(".")[0] as CategoryId;
    const hidden = s.hidden.includes(key) ? s.hidden.filter((x) => x !== key) : [...s.hidden, key];
    // Turning on a subcategory of a layer that is off should show it.
    return { hidden, active: !hidden.includes(key) && !s.active.includes(cat) ? [...s.active, cat] : s.active };
  }),
  select: (selected) => set((s) => ({ selected, track: s.selected === selected ? s.track : null })),
  flyTo: (target) => set((s) => ({ flight: { target, n: (s.flight?.n ?? 0) + 1 } })),
  hydrate: (s) => set({ ...s, timelineOpen: s.at !== null }),
}));

interface Prefs {
  units: Units; clock: Clock; refreshSec: number; night: boolean; labels: boolean; autoMedia: boolean; name: string; saved: SavedPlace[];
  set: (patch: Partial<Prefs>) => void;
}
/** Preferences and saved places stay in this browser. There are no accounts. */
export const usePrefs = create<Prefs>()(persist((set) => ({
  units: "metric", clock: "utc", refreshSec: 20, night: true, labels: true, autoMedia: true, name: "", saved: [], set,
}), { name: "atlas-prefs", storage: createJSONStorage(() => localStorage), skipHydration: true, version: 1 }));
