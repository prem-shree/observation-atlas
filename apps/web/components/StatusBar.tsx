"use client";
import { DOT } from "@/lib/categories";
import { age, coord, count } from "@/lib/format";
import { useMap } from "@/lib/store";
import { useNow, useStatistics } from "./hooks";

export function StatusBar() {
  const { cursor, view, result, active } = useMap(), stats = useStatistics(), now = useNow();
  const last = stats.data?.last_hour.last_success, late = !last || now - Date.parse(last) > 600_000;
  return (
    <footer className="panel num z-10 flex h-7 flex-none items-center gap-5 overflow-hidden whitespace-nowrap border-t border-line px-3 text-[11.5px] text-soft">
      <span className="w-52 flex-none whitespace-pre max-md:hidden" title="Cursor position">{cursor ? coord(cursor[1], cursor[0]) : coord(view.lat, view.lng)}</span>
      <span className="flex-none" title="Map zoom">z{view.zoom.toFixed(1)}</span>
      <span className="flex-none" data-testid="visible-count">{result ? `${count(result.total)} in view` : "··· in view"}{result?.truncated ? " (list cut short)" : ""}</span>
      <span className="flex-none max-md:hidden">{active.length} of 7 layers</span>
      <span className="ml-auto flex flex-none items-center gap-2"><i className={`size-1.5 rounded-full ${stats.error ? DOT.bad : late ? DOT.warn : DOT.ok}`} />{stats.error ? "Server unreachable" : <>Synced {last ? age(last, now) : "never"}</>}</span>
      <span className="flex-none text-mute max-xl:hidden"><a className="hover:text-ink" href="https://openfreemap.org" target="_blank" rel="noreferrer">OpenFreeMap</a> <a className="hover:text-ink" href="https://www.openmaptiles.org/" target="_blank" rel="noreferrer">© OpenMapTiles</a> <a className="hover:text-ink" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">Data from OpenStreetMap</a></span>
    </footer>
  );
}
