"use client";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { FeatureCollection } from "geojson";
import type { ExpressionSpecification, GeoJSONSource, Map as MapGL, MapGeoJSONFeature, MapLayerMouseEvent, RasterTileSource } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { COLOR, FRESHNESS, LABEL } from "@/lib/categories";
import { age, wrapLng } from "@/lib/format";
import { inBounds, nightPolygon, snapBounds, trackLines } from "@/lib/map/geo";
import { addImages, clusterIcon, clusterLabel, drawCluster, pointIcon } from "@/lib/map/images";
import { buildStyle, imageryDate, imageryTiles, TERRAIN_SOURCE } from "@/lib/map/style";
import { useMap, usePrefs } from "@/lib/store";
import { isCluster, type PointProps, type ViewportResult } from "@/lib/types";

const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };
const POINT_LAYERS = ["points", "clusters"];
interface Hover { x: number; y: number; props: PointProps | null; count?: number }
let instance: MapGL | null = null;
export const getMap = () => instance;

function useViewport() {
  const { bounds, view, active, hidden, at, maxAgeHours, playing } = useMap();
  const refresh = usePrefs((s) => s.refreshSec);
  const [slow, setSlow] = useState({ bounds, zoom: view.zoom });
  useEffect(() => { const t = setTimeout(() => setSlow({ bounds, zoom: view.zoom }), 120); return () => clearTimeout(t); }, [bounds, view.zoom]);
  // Replay asks for whole half-minutes, so scrubbing back over a moment is served from cache.
  const tick = at ? Math.floor(at / 30_000) * 30_000 : null;
  const params = useMemo(() => {
    if (!slow.bounds) return null;
    const p = new URLSearchParams({ bbox: snapBounds(slow.bounds, slow.zoom).join(","), zoom: String(Math.floor(slow.zoom)), categories: [...active].sort().join(",") });
    const off = hidden.filter((h) => active.includes(h.split(".")[0] as never)).sort();
    if (off.length) p.set("hidden", off.join(","));
    if (tick) p.set("at", new Date(tick).toISOString());
    return p.toString();
  }, [slow, active, hidden, tick]);
  return useQuery({
    queryKey: ["viewport", params, tick ? null : maxAgeHours], enabled: !!params && active.length > 0, placeholderData: keepPreviousData, gcTime: playing ? 20_000 : 60_000,
    refetchInterval: tick ? false : refresh * 1000,
    queryFn: ({ signal }) => {
      const since = !tick && maxAgeHours ? `&since=${new Date(Math.floor((Date.now() - maxAgeHours * 3600_000) / 60_000) * 60_000).toISOString()}` : "";
      return api<ViewportResult>(`/observations/viewport?${params}${since}`, { signal });
    },
  });
}

export function MapView() {
  const box = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  const [hover, setHover] = useState<Hover | null>(null);
  const { globe, terrain, basemap, selected, at, track, flight, active, set } = useMap();
  const { night, labels } = usePrefs();
  const query = useViewport();
  const data = active.length ? query.data : undefined;

  useEffect(() => {
    let map: MapGL | undefined, dead = false;
    void import("maplibre-gl").then((gl) => {
      if (dead || !box.current) return;
      gl.setWorkerUrl(new URL("/vendor/maplibre-gl-worker.mjs", location.href).href);
      // The default is one worker, which makes observations queue behind basemap tiles.
      gl.setWorkerCount(Math.min(Math.max(Math.floor((navigator.hardwareConcurrency || 4) / 2), 2), 4));
      const v = useMap.getState().view;
      try {
        map = new gl.Map({ container: box.current, style: buildStyle(), center: [v.lng, v.lat], zoom: v.zoom, bearing: v.bearing, pitch: v.pitch, attributionControl: false, maxPitch: 80, minZoom: 1, fadeDuration: 120 });
      } catch {
        set({ mapError: "This browser could not start WebGL, which the map needs." });
        return;
      }
      instance = map;
      if (process.env.NEXT_PUBLIC_TEST_HOOKS) (window as unknown as { __map: MapGL }).__map = map;
      const m = map;
      const sync = () => {
        const c = m.getCenter(), b = m.getBounds();
        set({ view: { lat: c.lat, lng: wrapLng(c.lng), zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() }, bounds: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()] });
      };
      m.on("moveend", sync);
      m.on("mousemove", (e) => set({ cursor: [wrapLng(e.lngLat.lng), e.lngLat.lat] }));
      m.on("mouseout", () => set({ cursor: null }));
      m.on("load", () => { addImages(m); addLayers(m); sync(); setReady(true); });
      m.on("error", (e) => { if (process.env.NODE_ENV === "development") console.warn("map", e.error?.message); });

      const enter = (e: MapLayerMouseEvent) => {
        m.getCanvas().style.cursor = "pointer";
        const f = e.features?.[0] as MapGeoJSONFeature | undefined;
        if (f) setHover({ x: e.point.x, y: e.point.y, props: f.layer.id === "clusters" ? null : (f.properties as PointProps), count: f.properties.count });
      };
      for (const id of POINT_LAYERS) {
        m.on("mousemove", id, enter);
        m.on("mouseleave", id, () => { m.getCanvas().style.cursor = ""; setHover(null); });
      }
      m.on("click", (e) => {
        const r = 4, hit = m.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: POINT_LAYERS });
        const point = hit.find((f) => f.layer.id === "points"), cluster = hit.find((f) => f.layer.id === "clusters");
        setHover(null);
        if (point) useMap.getState().select(String(point.properties.id));
        else if (cluster && cluster.geometry.type === "Point") m.easeTo({ center: cluster.geometry.coordinates as [number, number], zoom: Math.min(m.getZoom() + 2, 16), duration: 500 });
      });
    }).catch(() => set({ mapError: "The map library did not load. Check the connection and reload." }));
    return () => { dead = true; map?.remove(); instance = null; };
  }, [set]);

  // Observations
  useEffect(() => {
    const m = instance;
    if (!ready || !m) return;
    const next = data ? toMapData(data) : EMPTY;
    // Cluster images are named after their contents, so each mix is drawn once and reused.
    for (const f of next.features) {
      const icon = f.properties?.cluster ? String(f.properties.icon) : null;
      if (icon && !m.hasImage(icon)) { const img = drawCluster(icon); if (img) m.addImage(icon, img, { pixelRatio: 2 }); }
    }
    (m.getSource("obs") as GeoJSONSource).setData(next);
  }, [data, ready]);
  // The reply covers a slightly larger area than the screen, so count only what is on it.
  const bounds = useMap((s) => s.bounds);
  useEffect(() => {
    if (!data || !bounds) return set({ result: null });
    const total = data.features.reduce((n, f) => (inBounds(f.geometry.coordinates, bounds) ? n + (isCluster(f.properties) ? f.properties.count : 1) : n), 0);
    set({ result: { ...data.meta, total } });
  }, [data, bounds, set]);

  // Track and selection
  useEffect(() => {
    const m = instance;
    if (!ready || !m) return;
    (m.getSource("track") as GeoJSONSource).setData(track ? trackLines(track, at ?? Date.now()) : EMPTY);
  }, [track, at, ready]);
  const chosen = useSelectedPosition(data);
  useEffect(() => {
    const m = instance;
    if (!ready || !m) return;
    (m.getSource("selected") as GeoJSONSource).setData(selected && chosen ? { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: chosen } } : EMPTY);
  }, [selected, chosen, ready]);

  // Keep the point of interest in the part of the map that the panels leave free.
  const panel = useMap((s) => s.panel);
  useEffect(() => {
    const m = instance, el = box.current;
    if (!ready || !m || !el) return;
    const wide = innerWidth >= 768, left = wide && panel && el.clientWidth > 1000 ? (panel === "sources" ? 620 : 336) : 0;
    m.easeTo({ padding: { top: 0, left, right: wide && selected ? 368 : 0, bottom: !wide && selected ? el.clientHeight * 0.62 : 0 }, duration: 220 });
  }, [selected, panel, ready]);

  // View options
  useEffect(() => {
    if (!ready || !instance) return;
    instance.setProjection({ type: globe ? "globe" : "mercator" });
    instance.setSky(globe ? { "sky-color": "#0b0d0e", "horizon-color": "#2b3c45", "fog-color": "#0b0d0e", "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 0, 0.55, 5, 0.25, 7, 0] } : { "sky-color": "#0b0d0e", "horizon-color": "#1b2529", "fog-color": "#0b0d0e", "atmosphere-blend": 0 });
  }, [globe, ready]);
  useEffect(() => {
    const m = instance;
    if (!ready || !m) return;
    m.setTerrain(terrain ? { source: TERRAIN_SOURCE, exaggeration: 1.35 } : (null as never));
    m.setLayoutProperty("building-3d", "visibility", terrain ? "visible" : "none");
  }, [terrain, ready]);
  const day = imageryDate(at);
  useEffect(() => {
    const m = instance;
    if (!ready || !m) return;
    const on = basemap === "imagery";
    if (on) (m.getSource("imagery") as RasterTileSource).setTiles([imageryTiles(day)]);
    m.setLayoutProperty("imagery", "visibility", on ? "visible" : "none");
    for (const id of ["water", "wood", "ice", "urban", "park", "hillshade", "river"]) m.setLayoutProperty(id, "visibility", on ? "none" : "visible");
  }, [basemap, day, ready]);
  useEffect(() => {
    if (!ready || !instance) return;
    for (const l of instance.getStyle().layers) if (l.id.startsWith("label-")) instance.setLayoutProperty(l.id, "visibility", labels ? "visible" : "none");
  }, [labels, ready]);
  const nightTick = Math.floor((at ?? Date.now()) / 60_000);
  useEffect(() => {
    if (!ready || !instance) return;
    (instance.getSource("night") as GeoJSONSource).setData(night ? nightPolygon(nightTick * 60_000) : EMPTY);
  }, [night, nightTick, ready]);

  useEffect(() => {
    if (!ready || !instance || !flight) return;
    const t = flight.target, reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const opts = { duration: reduce ? 0 : 1400, essential: true };
    if (t.bbox) instance.fitBounds([[t.bbox[0]!, t.bbox[1]!], [t.bbox[2]!, t.bbox[3]!]], { padding: 60, maxZoom: 12, ...opts });
    else instance.flyTo({ center: t.lng !== undefined ? [t.lng, t.lat!] : undefined, zoom: t.zoom, bearing: t.bearing, pitch: t.pitch, ...opts });
  }, [flight, ready]);

  return (
    <>
      {/* MapLibre sets position: relative on its container, so the sizing lives on a wrapper. */}
      <div className="absolute inset-0"><div ref={box} className="size-full" role="application" aria-label="Map of observations" data-ready={ready || undefined} /></div>
      <Loading busy={!ready || (query.isFetching && !query.data)} />
      <Notice error={query.error} stale={!!query.data} empty={ready && !!data && data.meta.total === 0 && !query.isPlaceholderData} off={active.length === 0} retry={() => void query.refetch()} />
      {hover && <HoverCard {...hover} />}
    </>
  );
}

function useSelectedPosition(data?: ViewportResult): [number, number] | null {
  const selected = useMap((s) => s.selected), track = useMap((s) => s.track), at = useMap((s) => s.at);
  const [pos, setPos] = useState<{ id: string; at: [number, number] } | null>(null);
  useEffect(() => {
    if (!selected) return;
    const f = data?.features.find((x) => x.id === selected);
    if (f) return setPos({ id: selected, at: f.geometry.coordinates });
    // Clustered or outside the view: fall back to the track, then to the record itself.
    if (track?.id === selected && at) {
      const p = track.points.findLast((x) => Date.parse(x.observed_at) <= at);
      if (p) return setPos({ id: selected, at: [p.longitude, p.latitude] });
    }
    let live = true;
    void api<{ longitude: number; latitude: number }>(`/observations/${encodeURIComponent(selected)}`).then((o) => { if (live) setPos({ id: selected, at: [o.longitude, o.latitude] }); }).catch(() => {});
    return () => { live = false; };
  }, [selected, data, track, at]);
  return pos && pos.id === selected ? pos.at : null;
}

function toMapData(d: ViewportResult): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: d.features.map((f) => ({
      ...f, id: undefined,
      properties: isCluster(f.properties)
        ? { cluster: true, count: f.properties.count, icon: clusterIcon(f.properties), label: clusterLabel(f.properties) }
        : { ...f.properties, icon: pointIcon(f.properties), dim: f.properties.freshness === "stale" || f.properties.status === "offline", color: COLOR[f.properties.category],
            spin: f.properties.subcategory === "aircraft" || (f.properties.category === "maritime" && f.properties.subcategory !== "port") ? (f.properties.heading ?? 0) : 0 },
    })),
  };
}

function addLayers(m: MapGL) {
  for (const id of ["night", "track", "obs", "selected"]) m.addSource(id, { type: "geojson", data: EMPTY });
  const single: ExpressionSpecification = ["!", ["has", "cluster"]];
  const zoomSize = (a: number, b: number): ExpressionSpecification => ["interpolate", ["linear"], ["zoom"], 2, a, 12, b];
  m.addLayer({ id: "night", type: "fill", source: "night", paint: { "fill-color": "#000000", "fill-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.34, 8, 0], "fill-antialias": false } }, "border-state");
  m.addLayer({ id: "track-past", type: "line", source: "track", filter: ["!=", ["get", "kind"], "future"], layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["match", ["get", "kind"], "past", COLOR.satellite, "#e8e6df"], "line-width": 1.6, "line-opacity": ["match", ["get", "kind"], "past", 0.45, 0.8] } });
  m.addLayer({ id: "track-future", type: "line", source: "track", filter: ["==", ["get", "kind"], "future"], paint: { "line-color": COLOR.satellite, "line-width": 1.4, "line-dasharray": [2, 2.5], "line-opacity": 0.9 } });
  m.addLayer({ id: "cones", type: "symbol", source: "obs", minzoom: 11, filter: ["all", single, ["match", ["get", "category"], ["traffic_camera", "webcam"], true, false], ["!=", ["typeof", ["get", "heading"]], "null"]],
    layout: { "icon-image": ["concat", "cone-", ["get", "category"]], "icon-rotate": ["get", "heading"], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-size": zoomSize(0.6, 1) } });
  m.addLayer({ id: "selected-ring", type: "circle", source: "selected", paint: { "circle-radius": 18, "circle-color": "#e8e6df", "circle-opacity": 0.1, "circle-stroke-color": "#e8e6df", "circle-stroke-width": 1.4 } });
  m.addLayer({ id: "clusters", type: "symbol", source: "obs", filter: ["has", "cluster"], layout: {
    "icon-image": ["get", "icon"], "icon-allow-overlap": true, "icon-ignore-placement": true, "text-field": ["get", "label"], "text-font": ["Noto Sans Regular"], "text-size": 10.5, "text-allow-overlap": true, "text-ignore-placement": true,
    "symbol-sort-key": ["get", "count"] }, paint: { "text-color": "#e8e6df" } });
  m.addLayer({ id: "points", type: "symbol", source: "obs", filter: single, layout: {
    "icon-image": ["get", "icon"], "icon-size": zoomSize(0.8, 1.05), "icon-rotate": ["get", "spin"], "icon-rotation-alignment": ["match", ["get", "icon"], ["aircraft", "ship-cargo", "ship-tanker", "ship-passenger", "ship-vessel"], "map", "viewport"] as never,
    "icon-allow-overlap": true, "icon-ignore-placement": true }, paint: { "icon-opacity": ["case", ["get", "dim"], 0.45, 1] } });
  m.addLayer({ id: "values", type: "symbol", source: "obs", minzoom: 4.5, filter: ["all", single, ["==", ["get", "category"], "weather"], ["!=", ["typeof", ["get", "value"]], "null"]],
    layout: { "text-field": ["get", "value"], "text-font": ["Noto Sans Regular"], "text-size": 11, "text-offset": [0, -0.95] }, paint: { "text-color": COLOR.weather, "text-halo-color": "#0b0d0e", "text-halo-width": 1.3, "text-opacity": ["case", ["get", "dim"], 0.5, 1] } });
  m.addLayer({ id: "names", type: "symbol", source: "obs", minzoom: 8.5, filter: ["all", single, ["!=", ["get", "category"], "weather"]],
    layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 10.5, "text-offset": [0, 1.35], "text-anchor": "top", "text-max-width": 11, "text-optional": true },
    paint: { "text-color": "#c3c7c2", "text-halo-color": "#0b0d0e", "text-halo-width": 1.3, "text-opacity": ["interpolate", ["linear"], ["zoom"], 8.5, 0, 9.5, 1] } });
  m.addLayer({ id: "sat-names", type: "symbol", source: "obs", maxzoom: 8.5, filter: ["all", single, ["==", ["get", "subcategory"], "station"]],
    layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"], "text-size": 10.5, "text-offset": [0, 1.4], "text-anchor": "top" }, paint: { "text-color": COLOR.satellite, "text-halo-color": "#0b0d0e", "text-halo-width": 1.3 } });
}

function HoverCard({ x, y, props, count: n }: Hover) {
  const right = typeof window !== "undefined" && x > window.innerWidth - 280;
  return (
    <div className="panel rise pointer-events-none absolute z-20 max-w-64 rounded-md border border-line-strong px-3 py-2 max-md:hidden" style={{ left: right ? undefined : x + 16, right: right ? `calc(100% - ${x - 16}px)` : undefined, top: Math.max(y - 14, 8) }}>
      {props ? (
        <>
          <div className="font-medium">{props.name}</div>
          <div className="mt-0.5 flex items-center gap-1.5 text-soft"><i className="size-1.5 rounded-full" style={{ background: COLOR[props.category] }} />{LABEL[props.category]}</div>
          <div className="mt-1 text-mute">{FRESHNESS[props.freshness]?.label}{props.observed_at && props.freshness !== "estimated" && props.freshness !== "reference" ? `, ${age(props.observed_at)}` : ""}</div>
        </>
      ) : <div><span className="num">{n?.toLocaleString("en-US")}</span> observations. Click to zoom in.</div>}
    </div>
  );
}

function Loading({ busy }: { busy: boolean }) {
  return busy ? <div className="absolute inset-x-0 top-0 z-10 h-0.5 bg-line sweep" role="status" aria-label="Loading observations" /> : null;
}
function Notice({ error, stale, empty, off, retry }: { error: Error | null; stale: boolean; empty: boolean; off: boolean; retry: () => void }) {
  const mapError = useMap((s) => s.mapError), at = useMap((s) => s.at);
  const text = mapError ?? (error ? `${error.message}${stale ? " Showing the last positions received." : ""}` : off ? "Every layer is off. Turn one on in the sidebar." : empty ? (at ? "Nothing was recorded in this view at that time." : "No observations in this view. Zoom out or turn on more layers.") : null);
  if (!text) return null;
  return (
    <div role="status" className="panel rise absolute left-1/2 top-3 z-20 flex max-w-[90%] -translate-x-1/2 items-center gap-3 rounded-md border border-line-strong px-3 py-1.5 text-soft">
      <span>{text}</span>{error && !mapError && <button className="btn" onClick={retry}>Retry</button>}
    </div>
  );
}
