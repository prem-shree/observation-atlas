"use client";
import { useEffect, useState } from "react";
import { COLOR, DEFAULT_ACTIVE, LABEL } from "@/lib/categories";
import type { GlyphName } from "@/lib/icons";
import { SHIP_COLOR } from "@/lib/map/images";
import { useMap, usePrefs } from "@/lib/store";
import { HOME } from "@/lib/url";
import { Glyph } from "./Glyph";
import { getMap } from "./MapView";

export function MapControls({ shell }: { shell: React.RefObject<HTMLDivElement | null> }) {
  const { view, globe, terrain, selected, flyTo, set } = useMap(), [legend, setLegend] = useState(false), [msg, setMsg] = useState("");
  const btn = (icon: GlyphName, label: string, onClick: () => void, pressed?: boolean, style?: React.CSSProperties) =>
    <button className="icon-btn !rounded-none" aria-label={label} title={label} aria-pressed={pressed} onClick={onClick}><Glyph name={icon} size={17} style={style} /></button>;
  const locate = () => navigator.geolocation?.getCurrentPosition((p) => flyTo({ lat: p.coords.latitude, lng: p.coords.longitude, zoom: 10 }), () => { setMsg("Your browser did not share a location."); setTimeout(() => setMsg(""), 4000); });
  return (
    <div className={`pointer-events-none absolute inset-y-3 z-10 flex flex-col items-end justify-between gap-2 transition-[right] duration-150 ${selected ? "right-95 max-md:right-3" : "right-3"}`}>
      <div className="flex flex-col gap-2 *:pointer-events-auto">
        <div className="panel flex flex-col divide-y divide-line overflow-hidden rounded-md border border-line-strong">
          {btn("plus", "Zoom in", () => getMap()?.zoomIn())}{btn("minus", "Zoom out", () => getMap()?.zoomOut())}
          {btn("compass", "Reset north", () => flyTo({ bearing: 0, pitch: 0 }), undefined, { transform: `rotate(${-view.bearing}deg)` })}
        </div>
        <div className={`panel flex flex-col divide-y divide-line overflow-hidden rounded-md border border-line-strong ${selected ? "max-md:hidden" : ""}`}>
          {btn("overview", globe ? "Flat map" : "Globe", () => set({ globe: !globe }), globe)}
          {btn("tilt", view.pitch > 5 ? "2D view" : "3D view", () => { const on = view.pitch <= 5; flyTo({ pitch: on ? 58 : 0 }); if (!on) set({ terrain: false }); }, view.pitch > 5)}
          {btn("terrain", "Terrain", () => { set({ terrain: !terrain }); if (!terrain && view.pitch <= 5) flyTo({ pitch: 58 }); }, terrain)}
        </div>
        <div className={`panel flex flex-col divide-y divide-line overflow-hidden rounded-md border border-line-strong ${selected ? "max-md:hidden" : ""}`}>
          {btn("home", "World view", () => flyTo(HOME))}{btn("locate", "My location", locate)}
          {btn("fullscreen", "Full screen", () => { if (document.fullscreenElement) void document.exitFullscreen(); else void shell.current?.requestFullscreen?.(); })}
        </div>
      </div>
      {msg && <p role="status" className="panel pointer-events-auto rounded-md border border-line-strong px-3 py-2">{msg}</p>}
      <div className={`flex flex-col items-end gap-2 *:pointer-events-auto ${selected ? "max-md:hidden" : ""}`}>
        {legend && <Legend />}
        <div className="flex items-center gap-3"><Scale /><button className="btn bg-panel" aria-expanded={legend} onClick={() => setLegend(!legend)}>Legend</button></div>
      </div>
    </div>
  );
}

function Scale() {
  const view = useMap((s) => s.view), units = usePrefs((s) => s.units), [w, setW] = useState<{ px: number; label: string } | null>(null);
  useEffect(() => {
    const perPx = (40075016.686 * Math.cos((view.lat * Math.PI) / 180)) / (512 * 2 ** view.zoom);
    const [unit, small, smallName, name] = units === "imperial" ? [1609.344, 0.3048, "ft", "mi"] as const : units === "nautical" ? [1852, 1, "m", "nmi"] as const : [1000, 1, "m", "km"] as const;
    const max = perPx * 90, big = max >= unit, base = big ? max / unit : max / small, mag = 10 ** Math.floor(Math.log10(base)), nice = [5, 3, 2, 1].map((n) => n * mag).find((n) => n <= base) ?? mag;
    setW({ px: (nice * (big ? unit : small)) / perPx, label: `${nice.toLocaleString("en-US")} ${big ? name : smallName}` });
  }, [view.lat, view.zoom, units]);
  return w && view.pitch < 30 ? <div className="num rounded-md bg-panel px-2 py-1.5 text-[11px] text-soft max-md:hidden" title="Scale at the centre of the map"><div className="text-right">{w.label}</div><div className="mt-0.5 h-1.5 border-x border-b border-soft" style={{ width: w.px }} /></div> : null;
}

function Legend() {
  const active = useMap((s) => s.active);
  const row = (icon: React.ReactNode, text: string) => <li key={text} className="flex items-center gap-2.5"><span className="grid w-5 place-items-center">{icon}</span>{text}</li>;
  const g = (n: GlyphName, c: string, s = 15) => <Glyph name={n} size={s} style={{ color: c }} />;
  return (
    <div className="panel rise max-h-[55vh] w-60 overflow-y-auto rounded-md border border-line-strong p-3">
      <ul className="space-y-1.5">
        {active.includes("traffic_camera") && row(g("traffic_camera", COLOR.traffic_camera), "Traffic camera")}
        {active.includes("webcam") && row(g("webcam", COLOR.webcam), "Public webcam")}
        {active.includes("aviation") && <>{row(g("aviation", COLOR.aviation), "Aircraft, pointing along its track")}{row(g("airport", COLOR.aviation), "Large airport")}{row(<i className="size-2" style={{ background: COLOR.aviation }} />, "Other airfield")}</>}
        {active.includes("maritime") && <>{row(g("port", COLOR.maritime), "Port")}{Object.entries({ cargo: "Cargo ship", tanker: "Tanker", passenger: "Passenger ship", vessel: "Other vessel" }).map(([k, l]) => row(g("maritime", SHIP_COLOR[k]!), l))}</>}
        {active.includes("weather") && row(<i className="size-2 rounded-full" style={{ background: COLOR.weather }} />, "Weather station, °C on the map")}
        {active.includes("satellite") && <>{row(g("satellite", COLOR.satellite), "Space station (estimated)")}{row(<i className="size-1.5 rotate-45" style={{ background: COLOR.satellite }} />, "Satellite (estimated)")}</>}
        {active.includes("infrastructure") && row(g("power", COLOR.infrastructure), "Power plant")}
        {row(<ClusterKey />, "Group. The ring shows its mix of layers.")}
        {row(<i className="size-2 rounded-full opacity-40" style={{ background: "#e8e6df" }} />, "Faded: stale or out of service")}
      </ul>
      {active.length < DEFAULT_ACTIVE.length && <p className="mt-2 text-mute">Shows the layers that are on: {active.length ? active.map((a) => LABEL[a]).join(", ") : "none"}.</p>}
    </div>
  );
}
const ClusterKey = () => <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden><g fill="none" strokeWidth="2.5" pathLength={100}><circle cx="10" cy="10" r="8" stroke={COLOR.aviation} pathLength={100} strokeDasharray="48 52" transform="rotate(-90 10 10)" /><circle cx="10" cy="10" r="8" stroke={COLOR.maritime} pathLength={100} strokeDasharray="28 72" strokeDashoffset="-50" transform="rotate(-90 10 10)" /><circle cx="10" cy="10" r="8" stroke={COLOR.weather} pathLength={100} strokeDasharray="18 82" strokeDashoffset="-80" transform="rotate(-90 10 10)" /></g></svg>;
