import type { LayerSpecification, StyleSpecification } from "maplibre-gl";

const FONT = ["Noto Sans Regular"];
const name = ["coalesce", ["get", "name_en"], ["get", "name:latin"], ["get", "name"]] as unknown as string;
const omt = (id: string, layer: Record<string, unknown>) => ({ id, source: "omt", ...layer }) as unknown as LayerSpecification;
const road = (id: string, classes: string[], minzoom: number, color: string, w: [number, number]) => omt(id, {
  type: "line", "source-layer": "transportation", minzoom, filter: ["match", ["get", "class"], classes, true, false],
  layout: { "line-cap": "round", "line-join": "round" },
  paint: { "line-color": color, "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], minzoom, w[0], 18, w[1]], "line-opacity": ["interpolate", ["linear"], ["zoom"], minzoom, 0, minzoom + 1, 1] },
});
const label = (id: string, filter: unknown[], size: [number, number, number, number], color: string, extra: object = {}, zooms: object = {}) => omt(id, {
  type: "symbol", "source-layer": "place", filter, ...zooms,
  layout: { "text-field": name, "text-font": FONT, "text-size": ["interpolate", ["linear"], ["zoom"], ...size], "text-max-width": 8, ...extra },
  paint: { "text-color": color, "text-halo-color": "#0b0d0e", "text-halo-width": 1.2 },
});

export const TERRAIN_SOURCE = "terrain-dem";
/** VIIRS imagery is published a few hours after each pass, so yesterday is the newest complete day. */
export const imageryDate = (at: number | null) => new Date(Math.min(at ?? Date.now(), Date.now() - 86400_000)).toISOString().slice(0, 10);
export const imageryTiles = (date: string) =>
  `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`;

export function buildStyle(): StyleSpecification {
  return {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: {
      // A bundled coastline keeps the map readable when the tile server cannot be reached.
      land: { type: "geojson", data: "/land.geojson" },
      omt: { type: "vector", url: "https://tiles.openfreemap.org/planet" },
      imagery: { type: "raster", tiles: [imageryTiles(imageryDate(null))], tileSize: 256, maxzoom: 9 },
      [TERRAIN_SOURCE]: { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], encoding: "terrarium", tileSize: 256, maxzoom: 13 },
      "hillshade-dem": { type: "raster-dem", tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], encoding: "terrarium", tileSize: 256, maxzoom: 12 },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#0a1114" } },
      { id: "land", type: "fill", source: "land", paint: { "fill-color": "#1a1f20" } },
      { id: "imagery", type: "raster", source: "imagery", layout: { visibility: "none" }, paint: { "raster-opacity": 0.82, "raster-saturation": -0.15, "raster-brightness-max": 0.72, "raster-fade-duration": 200 } },
      omt("wood", { type: "fill", "source-layer": "landcover", minzoom: 6, filter: ["==", ["get", "class"], "wood"], paint: { "fill-color": "#1b2320", "fill-opacity": 0.8 } }),
      omt("ice", { type: "fill", "source-layer": "landcover", filter: ["==", ["get", "class"], "ice"], paint: { "fill-color": "#1e2425" } }),
      omt("urban", { type: "fill", "source-layer": "landuse", minzoom: 7, filter: ["match", ["get", "class"], ["residential", "commercial", "industrial"], true, false], paint: { "fill-color": "#20272a" } }),
      omt("park", { type: "fill", "source-layer": "park", minzoom: 8, paint: { "fill-color": "#1a261f", "fill-opacity": 0.7 } }),
      // Barely visible at world scale, and decoding elevation tiles there held back the observations by seconds.
      { id: "hillshade", type: "hillshade", source: "hillshade-dem", minzoom: 5, maxzoom: 13, paint: { "hillshade-exaggeration": 0.28, "hillshade-shadow-color": "#050708", "hillshade-highlight-color": "#2b3233", "hillshade-accent-color": "#0c0f10" } },
      omt("water", { type: "fill", "source-layer": "water", paint: { "fill-color": "#0a1114" } }),
      omt("river", { type: "line", "source-layer": "waterway", minzoom: 7, paint: { "line-color": "#0a1114", "line-width": ["interpolate", ["linear"], ["zoom"], 7, 0.6, 14, 2.5] } }),
      omt("runway", { type: "line", "source-layer": "aeroway", minzoom: 9, filter: ["match", ["get", "class"], ["runway", "taxiway"], true, false],
        paint: { "line-color": "#39474f", "line-width": ["interpolate", ["exponential", 1.6], ["zoom"], 9, 0.8, 16, ["match", ["get", "class"], "runway", 26, 6]] } }),
      road("road-minor", ["minor", "service", "tertiary"], 12, "#2a3132", [0.4, 9]),
      road("road-major", ["secondary", "primary", "trunk"], 7, "#333c3d", [0.4, 14]),
      road("road-motorway", ["motorway"], 5, "#414c4d", [0.5, 18]),
      omt("rail", { type: "line", "source-layer": "transportation", minzoom: 10, filter: ["==", ["get", "class"], "rail"], paint: { "line-color": "#2b3233", "line-width": 0.8, "line-dasharray": [3, 3] } }),
      omt("building", { type: "fill", "source-layer": "building", minzoom: 13.5, paint: { "fill-color": "#262d2f", "fill-outline-color": "#323a3b" } }),
      omt("building-3d", { type: "fill-extrusion", "source-layer": "building", minzoom: 14, layout: { visibility: "none" },
        paint: { "fill-extrusion-color": "#262d2e", "fill-extrusion-height": ["coalesce", ["get", "render_height"], 5], "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0], "fill-extrusion-opacity": 0.85 } }),
      omt("border-state", { type: "line", "source-layer": "boundary", minzoom: 3.5, filter: ["all", ["==", ["get", "admin_level"], 4], ["!=", ["get", "maritime"], 1]], paint: { "line-color": "#2b3233", "line-width": 0.7, "line-dasharray": [3, 2] } }),
      omt("border-country", { type: "line", "source-layer": "boundary", filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]], paint: { "line-color": "#465253", "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.5, 8, 1.4] } }),
      omt("label-road", { type: "symbol", "source-layer": "transportation_name", minzoom: 12.5, layout: { "text-field": name, "text-font": FONT, "text-size": 10.5, "symbol-placement": "line" }, paint: { "text-color": "#68716f", "text-halo-color": "#0b0d0e", "text-halo-width": 1 } }),
      omt("label-water", { type: "symbol", "source-layer": "water_name", minzoom: 1.5, filter: ["match", ["geometry-type"], ["Point", "MultiPoint"], true, false], layout: { "text-field": name, "text-font": ["Noto Sans Italic"], "text-size": ["interpolate", ["linear"], ["zoom"], 2, 10, 8, 14], "text-max-width": 7, "text-letter-spacing": 0.08 }, paint: { "text-color": "#4b5d67", "text-halo-color": "#080b0d", "text-halo-width": 1 } }),
      label("label-town", ["match", ["get", "class"], ["town", "village", "suburb"], true, false], [9, 10, 15, 14], "#7d8684", {}, { minzoom: 9 }),
      label("label-city", ["==", ["get", "class"], "city"], [4, 10.5, 12, 17], "#a9b0ae", { "symbol-sort-key": ["get", "rank"] }, { minzoom: 3.8, maxzoom: 15 }),
      label("label-state", ["==", ["get", "class"], "state"], [5, 10, 8, 13], "#59625f", { "text-letter-spacing": 0.1 }, { minzoom: 5, maxzoom: 8 }),
      label("label-country", ["==", ["get", "class"], "country"], [1, 9.5, 6, 16], "#8b9391", { "symbol-sort-key": ["get", "rank"], "text-max-width": 6 }, { maxzoom: 7.5 }),
    ],
  };
}
