"use client";

import { useEffect, useRef, useState } from "react";
import type { Map as MapLibreMap, MapLayerMouseEvent, GeoJSONSource, FilterSpecification, StyleSpecification } from "maplibre-gl";
import type { HazardCell, PointFeature, TerrainLayers } from "@/types";
import { API_BASE } from "@/lib/api";
import { loadMapLibre } from "@/lib/maplibre";


type Props = { hazards: HazardCell[]; assets: PointFeature[]; boundary?: { type: string; coordinates: unknown }; terrain?: TerrainLayers | null; onSelect?: (item: { id?: string; title: string; detail: string }) => void };

const boundaryData = (boundary: Props["boundary"]): GeoJSON.GeoJSON => boundary
  ? { type: "Feature", properties: { title: "Study-area boundary" }, geometry: boundary as GeoJSON.Geometry }
  : { type: "FeatureCollection", features: [] };
const hazardData = (hazards: HazardCell[]): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: hazards.map(h => ({ type: "Feature", properties: { id: h.id, title: h.name, score: h.screening_score ?? -1, kind: h.classification }, geometry: h.geometry as unknown as GeoJSON.Geometry })) });
const assetData = (assets: PointFeature[]): GeoJSON.FeatureCollection => ({ type: "FeatureCollection", features: assets.map(a => ({ type: "Feature", properties: { title: a.name, kind: a.category ?? "Asset", classification: a.classification ?? "illustrative" }, geometry: a.geometry as unknown as GeoJSON.Geometry })) });
type Corners = [[number, number], [number, number], [number, number], [number, number]];
const terrainKey = (terrain: Props["terrain"]) => JSON.stringify([terrain?.status, terrain?.preview_corners, terrain?.previews?.elevation, terrain?.previews?.slope]);

// Fetch and response.json() can reject after cleanup, including across realms.
export function isCancelledStyleRequest(error: unknown, signal: AbortSignal): boolean {
  return signal.aborted && (error === signal.reason || (typeof error === "object" && error !== null && "name" in error && error.name === "AbortError"));
}

// MapLibre v6 setData returns a promise for the worker update. Its rejection
// must be observed even if navigation removes the map before it settles.
export function observeSourceUpdate(update: Promise<void>, isDisposed: () => boolean): void {
  void update.catch((error: unknown) => {
    if (isDisposed() && typeof error === "object" && error !== null && "name" in error && error.name === "AbortError") return;
    console.error("MapLibre source update failed", error);
  });
}

// OpenFreeMap's shield filters compare ref_length even on features without it.
// Guard those comparisons for MapLibre v6's typed expressions.
export function guardShieldFilters(style: StyleSpecification): StyleSpecification {
  const shieldIds = new Set(["highway-shield-non-us", "highway-shield-us-interstate", "road_shield_us"]);
  return { ...style, layers: style.layers.map(layer => {
    if (!shieldIds.has(layer.id) || !("filter" in layer) || !layer.filter) return layer;
    return { ...layer, filter: ["all", ["==", ["typeof", ["get", "ref_length"]], "number"], layer.filter] as FilterSpecification };
  }) };
}

export function SentinelMap({ hazards, assets, boundary, terrain, onSelect }: Props) {
  const node = useRef<HTMLDivElement>(null); const map = useRef<MapLibreMap | null>(null);
  const [mapState, setMapState] = useState<"loading" | "ready" | "fallback">("loading");
  const [layers, setLayers] = useState<Record<string, boolean>>({ boundary: true, hazards: true, roads: true, bridges: true, rivers: true, services: true, buildings: false, elevation: false, slope: false });
  const layerState = useRef(layers);
  const selectRef = useRef(onSelect);
  const dataRef = useRef({ hazards, assets, boundary, terrain });
  const installedTerrain = useRef<string | null>(null);
  useEffect(() => { selectRef.current = onSelect; }, [onSelect]);
  useEffect(() => {
    dataRef.current = { hazards, assets, boundary, terrain };
    const current = map.current;
    if (!current?.getSource("hazards")) return;
    const observe = (update: Promise<void>) => observeSourceUpdate(update, () => map.current !== current);
    observe((current.getSource("study-area") as GeoJSONSource).setData(boundaryData(boundary)));
    observe((current.getSource("hazards") as GeoJSONSource).setData(hazardData(hazards)));
    observe((current.getSource("assets") as GeoJSONSource).setData(assetData(assets)));
    if (installedTerrain.current !== terrainKey(terrain)) {
      for (const name of ["elevation", "slope"] as const) {
        const id = `terrain-${name}`;
        if (current.getLayer(id)) current.removeLayer(id);
        if (current.getSource(id)) current.removeSource(id);
        if (terrain?.status === "available" && terrain.preview_corners && terrain.previews?.[name]) {
          current.addSource(id, { type: "image", url: `${API_BASE}/terrain/preview/${name}`, coordinates: terrain.preview_corners as Corners });
          current.addLayer({ id, type: "raster", source: id, layout: { visibility: layerState.current[name] ? "visible" : "none" }, paint: { "raster-opacity": 0.8 } });
        }
      }
      installedTerrain.current = terrainKey(terrain);
    }
  }, [hazards, assets, boundary, terrain]);
  // Keep the map mounted while screening and terrain data change.
  useEffect(() => {
    let alive = true;
    const controller = new AbortController();
    let instance: MapLibreMap | null = null;
    const removeListeners: Array<() => void> = [];
    const setup = async () => {
      try {
        const [maplibregl, response] = await Promise.all([
          loadMapLibre(),
          fetch("https://tiles.openfreemap.org/styles/liberty", { signal: controller.signal }),
        ]);
        if (!response.ok) throw new Error(`Map style request failed (${response.status})`);
        const style = guardShieldFilters(await response.json() as StyleSpecification);
        if (!node.current || !alive) return;
        // Webpack emits the matching worker asset and supplies its public URL.
        maplibregl.setWorkerUrl(new URL("maplibre-gl/dist/maplibre-gl-worker.mjs", import.meta.url).toString());
        let loaded = false;
        const current = new maplibregl.Map({ container: node.current, style, center: [77.185, 32.25], zoom: 10.7, attributionControl: { compact: true } });
        instance = current;
        map.current = current;
        current.addControl(new maplibregl.NavigationControl(), "top-right");
        const onLoad = () => {
          if (!alive) return;
          const instance = current;
          const { hazards, assets, boundary, terrain } = dataRef.current;
          loaded = true;
          {
            instance.addSource("study-area", { type: "geojson", data: boundaryData(boundary) });
            instance.addLayer({ id: "study-area-fill", type: "fill", source: "study-area", paint: { "fill-color": "#8dd7ad", "fill-opacity": 0.08 } });
            instance.addLayer({ id: "study-area-line", type: "line", source: "study-area", paint: { "line-color": "#8dd7ad", "line-width": 2, "line-dasharray": [3, 2] } });
          }
          if (terrain?.status === "available" && terrain.preview_corners) {
            for (const name of ["elevation", "slope"] as const) {
              if (!terrain.previews?.[name]) continue;
              instance.addSource(`terrain-${name}`, { type: "image", url: `${API_BASE}/terrain/preview/${name}`, coordinates: terrain.preview_corners as [[number,number],[number,number],[number,number],[number,number]] });
              instance.addLayer({ id: `terrain-${name}`, type: "raster", source: `terrain-${name}`, layout: { visibility: layerState.current[name] ? "visible" : "none" }, paint: { "raster-opacity": 0.8 } });
            }
          }
          installedTerrain.current = terrainKey(terrain);
          instance.addSource("hazards", { type: "geojson", data: hazardData(hazards) });
          instance.addLayer({ id: "hazards-layer", type: "circle", source: "hazards", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 10, "circle-color": ["interpolate", ["linear"], ["get", "score"], 0, "#8dd7ad", 55, "#f4c66b", 100, "#e98a7c"], "circle-stroke-width": 2, "circle-stroke-color": ["case", ["==", ["get", "kind"], "illustrative"], "#c8a3e5", "#f5f5ea"] } });
          instance.addLayer({ id: "hazards-fill", type: "fill", source: "hazards", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": ["interpolate", ["linear"], ["get", "score"], -1, "#88939b", 0, "#8dd7ad", 55, "#f4c66b", 100, "#e98a7c"], "fill-opacity": 0.35, "fill-outline-color": "#f5f5ea" } });
          instance.addSource("assets", { type: "geojson", data: assetData(assets) });
          instance.addLayer({ id: "assets-points", type: "circle", source: "assets", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 5, "circle-color": "#75b8ff", "circle-stroke-width": 1.5, "circle-stroke-color": "#071512" } });
          instance.addLayer({ id: "assets-lines", type: "line", source: "assets", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#75b8ff", "line-width": 2.5, "line-opacity": 0.9 } });
          instance.addLayer({ id: "assets-areas", type: "fill", source: "assets", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": "#75b8ff", "fill-opacity": 0.18, "fill-outline-color": "#75b8ff" } });
          for (const id of ["assets-points", "assets-lines", "assets-areas"]) instance.setLayoutProperty(id, "visibility", "none");
          const groups: Record<string, string[]> = { roads: ["road"], bridges: ["bridge"], rivers: ["river"], services: ["healthcare", "school", "settlement"], buildings: ["building"] };
          for (const [group, categories] of Object.entries(groups)) {
            const filter: FilterSpecification = ["in", ["get", "kind"], ["literal", categories]];
            const visibility = layerState.current[group] ? "visible" : "none";
            const color = group === "rivers" ? "#4ad9df" : group === "bridges" ? "#f5aa54" : "#75b8ff";
            const classifiedColor = ["case", ["==", ["get", "classification"], "real provider data"], color, "#c8a3e5"] as ["case", ["==", ["get", "classification"], string], string, string];
            const base = ["all", filter] as const;
            instance.addLayer({ id: `${group}-point`, type: "circle", source: "assets", filter: [...base, ["==", ["geometry-type"], "Point"]], layout: { visibility }, paint: { "circle-radius": 5, "circle-color": classifiedColor, "circle-stroke-width": 1, "circle-stroke-color": "#071512" } });
            instance.addLayer({ id: `${group}-line`, type: "line", source: "assets", filter: [...base, ["==", ["geometry-type"], "LineString"]], layout: { visibility }, paint: { "line-color": classifiedColor, "line-width": 2.5, "line-opacity": 0.9 } });
            instance.addLayer({ id: `${group}-area`, type: "fill", source: "assets", filter: [...base, ["==", ["geometry-type"], "Polygon"]], layout: { visibility }, paint: { "fill-color": classifiedColor, "fill-opacity": 0.25 } });
          }
          const selectHazard = (event: MapLayerMouseEvent) => { const f = event.features?.[0]; if (f) selectRef.current?.({ id: String(f.properties?.id), title: String(f.properties?.title), detail: `${f.properties?.kind}: experimental score ${f.properties?.score}/100.` }); };
          instance.on("click", "hazards-layer", selectHazard);
          removeListeners.push(() => instance.off("click", "hazards-layer", selectHazard));
          instance.on("click", "hazards-fill", selectHazard);
          removeListeners.push(() => instance.off("click", "hazards-fill", selectHazard));
          const selectAsset = (event: MapLayerMouseEvent) => { const f = event.features?.[0]; if (f) selectRef.current?.({ title: String(f.properties?.title), detail: `${f.properties?.kind} feature · ${f.properties?.classification}. OSM coverage may be incomplete.` }); };
          for (const group of ["roads", "bridges", "rivers", "services", "buildings"]) for (const type of ["point", "line", "area"]) {
            const id = `${group}-${type}`;
            instance.on("click", id, selectAsset);
            removeListeners.push(() => instance.off("click", id, selectAsset));
          }
          setMapState("ready");
        };
        const onError = (event: { error: unknown }) => {
          if (!alive) return;
          console.error("MapLibre resource error", event.error);
          if (!loaded) setMapState("fallback");
        };
        current.on("load", onLoad);
        current.on("error", onError);
        removeListeners.push(() => { current.off("load", onLoad); current.off("error", onError); });
      } catch (error) {
        if (isCancelledStyleRequest(error, controller.signal)) return;
        console.error("Map initialization failed", error);
        if (alive) setMapState("fallback");
      }
    };
    void setup(); return () => {
      if (!alive) return;
      alive = false;
      controller.abort();
      for (const remove of removeListeners) remove();
      if (map.current === instance) map.current = null;
      instance?.remove();
      installedTerrain.current = null;
    };
  }, []);
  function toggle(type: string) {
    const next = !layers[type];
    const updated = { ...layers, [type]: next }; setLayers(updated); layerState.current = updated;
    const ids = type === "hazards" ? ["hazards-layer", "hazards-fill"] : type === "boundary" ? ["study-area-fill", "study-area-line"] : ["elevation", "slope"].includes(type) ? [`terrain-${type}`] : ["point", "line", "area"].map(t => `${type}-${t}`);
    for (const id of ids) if (map.current?.getLayer(id)) map.current.setLayoutProperty(id, "visibility", next ? "visible" : "none");
  }
  const controls = [["boundary", "Boundary"], ["hazards", "Hazard screening"], ["roads", "Roads"], ["bridges", "Bridges"], ["rivers", "Rivers"], ["services", "Essential services"], ["buildings", "Buildings"]];
  if (terrain?.status === "available" && terrain.preview_corners) controls.push(["elevation", "Elevation"], ["slope", "Slope"]);
  return <div className="map"><div ref={node} style={{ height: "100%", display: mapState === "fallback" ? "none" : "block" }} />{mapState === "fallback" && <div className="map-fallback"><strong>Interactive base map is unavailable</strong><span className="small">Overlay data is still available below. Check internet access or the public tile service.</span></div>}<div className="map-controls">{controls.map(([key, label]) => <button key={key} aria-pressed={layers[key]} className={layers[key] ? "on" : ""} onClick={() => toggle(key)}>{label}</button>)}</div><div className="map-attribution">○ screening · blue infrastructure · orange bridges · cyan waterways · purple illustrative · © OpenFreeMap / <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a>{layers.elevation || layers.slope ? " · Copernicus DEM © European Union / ESA" : ""}{layers.elevation ? " · Elevation uses blue to red, low to high (m)" : ""}{layers.slope ? " · Slope uses green to red, 0–60°" : ""}</div></div>;
}

