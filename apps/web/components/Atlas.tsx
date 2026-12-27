"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { useMap, usePrefs } from "@/lib/store";
import { decode, encode } from "@/lib/url";
import { Drawer } from "./Drawer";
import { MapControls } from "./MapControls";
import { MapView } from "./MapView";
import { Panels } from "./Panels";
import { Sidebar } from "./Sidebar";
import { StatusBar } from "./StatusBar";
import { Timeline } from "./Timeline";
import { TopBar } from "./TopBar";

export const makeClient = () => new QueryClient({ defaultOptions: { queries: {
  staleTime: 5000, refetchOnWindowFocus: true,
  retry: (n, e) => n < 2 && !(e instanceof ApiError && e.status >= 400 && e.status < 500),
  retryDelay: (n) => Math.min(1000 * 2 ** n, 15_000),
} } });

export function Atlas() {
  const [client] = useState(makeClient), [ready, setReady] = useState(false), shell = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The address bar and saved preferences exist only in the browser, so they are read after the first paint.
    useMap.getState().hydrate(decode(location.search));
    if (innerWidth < 1100) useMap.getState().set({ sidebarOpen: innerWidth < 768 });
    void usePrefs.persist.rehydrate();
    setReady(true);
    let timer = 0;
    const stop = useMap.subscribe((s, p) => {
      if (s.view === p.view && s.active === p.active && s.hidden === p.hidden && s.basemap === p.basemap && s.globe === p.globe && s.terrain === p.terrain && s.selected === p.selected && s.at === p.at) return;
      clearTimeout(timer);
      timer = window.setTimeout(() => history.replaceState(null, "", `?${encode(useMap.getState())}`), 250);
    });
    const key = (e: KeyboardEvent) => { const s = useMap.getState(); if (e.key === "Escape" && !e.defaultPrevented && !(e.target as HTMLElement).closest("input,textarea,select")) { if (s.selected) s.select(null); else if (s.panel) s.set({ panel: null }); } };
    document.addEventListener("keydown", key);
    return () => { stop(); clearTimeout(timer); document.removeEventListener("keydown", key); };
  }, []);
  return (
    <QueryClientProvider client={client}>
      <div ref={shell} className="flex h-dvh flex-col overflow-hidden bg-ground">
        {ready ? (
          <>
            <TopBar />
            <div className="flex min-h-0 flex-1">
              <Sidebar />
              <div className="flex min-w-0 flex-1 flex-col">
                <main className="relative min-h-0 flex-1 overflow-hidden"><MapView /><MapControls shell={shell} /><Panels /><Drawer /></main>
                <Timeline /><StatusBar />
              </div>
            </div>
          </>
        ) : <div className="sweep h-0.5 bg-line" role="status" aria-label="Loading the Atlas" />}
      </div>
    </QueryClientProvider>
  );
}
