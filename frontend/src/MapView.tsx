import { useEffect, useRef } from "react";
import maplibregl, { GeoJSONSource, Map as MlMap, Marker } from "maplibre-gl";
import { api, CompareResult, LngLat } from "./api";
import { LTS_COLORS, MARKER_COLORS } from "./lts";

const CALGARY: LngLat = [-114.07, 51.045];
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

// OSM raster tiles are fine for development. For production, use a tile
// provider (MapTiler, Stadia, Protomaps self-hosted) — OSM's tile servers
// are not for heavy app traffic.
const STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {
    osm: {
      type: "raster",
      tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "© OpenStreetMap contributors",
      maxzoom: 19,
    },
  },
  layers: [{ id: "osm", type: "raster", source: "osm", paint: { "raster-saturation": -0.6, "raster-opacity": 0.85 } }],
};

const ltsColor: maplibregl.ExpressionSpecification = [
  "match", ["get", "lts"],
  1, LTS_COLORS[1], 2, LTS_COLORS[2], 3, LTS_COLORS[3], 4, LTS_COLORS[4],
  "#888",
];

interface Props {
  origin: LngLat | null;
  dest: LngLat | null;
  result: CompareResult | null;
  showNetwork: boolean;
  picking: boolean;
  focus: LngLat | null;
  onPick: (p: LngLat) => void;
  onDrag: (which: "origin" | "dest", p: LngLat) => void;
}

export default function MapView({ origin, dest, result, showNetwork, picking, focus, onPick, onDrag }: Props) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const markers = useRef<{ origin?: Marker; dest?: Marker }>({});
  const cb = useRef({ onPick, onDrag });
  cb.current = { onPick, onDrag };

  // ---- create map once
  useEffect(() => {
    const m = new maplibregl.Map({ container: el.current!, style: STYLE, center: CALGARY, zoom: 12 });
    map.current = m;
    m.addControl(new maplibregl.NavigationControl(), "top-right");
    m.addControl(new maplibregl.GeolocateControl({ trackUserLocation: false }), "top-right");
    m.on("load", () => {
      m.addSource("network", { type: "geojson", data: EMPTY });
      m.addLayer({
        id: "network", type: "line", source: "network",
        layout: { visibility: "none", "line-cap": "round" },
        paint: { "line-color": ltsColor, "line-width": ["interpolate", ["linear"], ["zoom"], 12, 1, 16, 3], "line-opacity": 0.7 },
      });
      m.addSource("external", { type: "geojson", data: EMPTY });
      m.addLayer({
        id: "external", type: "line", source: "external",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#5b5b66", "line-width": 4, "line-dasharray": [1.5, 1.5], "line-opacity": 0.85 },
      });
      m.addSource("ours", { type: "geojson", data: EMPTY });
      m.addLayer({
        id: "ours-casing", type: "line", source: "ours",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#ffffff", "line-width": 9 },
      });
      m.addLayer({
        id: "ours", type: "line", source: "ours",
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": ltsColor, "line-width": 5.5 },
      });
    });
    m.on("click", (e) => cb.current.onPick([e.lngLat.lng, e.lngLat.lat]));
    return () => m.remove();
  }, []);

  // ---- markers
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    for (const which of ["origin", "dest"] as const) {
      const p = which === "origin" ? origin : dest;
      let mk = markers.current[which];
      if (!p) {
        mk?.remove();
        markers.current[which] = undefined;
        continue;
      }
      if (!mk) {
        mk = new maplibregl.Marker({ color: MARKER_COLORS[which], draggable: true })
          .setLngLat(p)
          .addTo(m);
        mk.on("dragend", () => {
          const ll = mk!.getLngLat();
          cb.current.onDrag(which, [ll.lng, ll.lat]);
        });
        markers.current[which] = mk;
      } else {
        mk.setLngLat(p);
      }
    }
  }, [origin, dest]);

  // ---- map feedback for the start and end fields
  useEffect(() => {
    if (map.current) map.current.getCanvas().style.cursor = picking ? "crosshair" : "";
  }, [picking]);

  useEffect(() => {
    if (focus) map.current?.flyTo({ center: focus, zoom: 14 });
  }, [focus]);

  // ---- routes
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const apply = () => {
      (m.getSource("ours") as GeoJSONSource | undefined)?.setData(result?.ours.segments ?? EMPTY);
      const ext = result?.external.coordinates;
      (m.getSource("external") as GeoJSONSource | undefined)?.setData(
        ext ? { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: ext } } : EMPTY,
      );
      const coords = result?.ours.coordinates;
      if (coords && coords.length > 1) {
        const b = new maplibregl.LngLatBounds(coords[0], coords[0]);
        coords.forEach((c) => b.extend(c));
        ext?.forEach((c) => b.extend(c));
        m.fitBounds(b, { padding: { top: 60, bottom: 60, left: 60, right: 60 }, maxZoom: 16, duration: 600 });
      }
    };
    if (m.isStyleLoaded()) apply();
    else m.once("load", apply);
  }, [result]);

  // ---- stress network layer (loaded for the visible area)
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    let alive = true;
    const load = async () => {
      if (!showNetwork || m.getZoom() < 13) {
        (m.getSource("network") as GeoJSONSource | undefined)?.setData(EMPTY);
        return;
      }
      const b = m.getBounds();
      try {
        const fc = await api.network([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]);
        if (alive) (m.getSource("network") as GeoJSONSource | undefined)?.setData(fc);
      } catch {
        /* network layer is optional */
      }
    };
    const setup = () => {
      m.setLayoutProperty("network", "visibility", showNetwork ? "visible" : "none");
      load();
    };
    if (m.isStyleLoaded()) setup();
    else m.once("load", setup);
    m.on("moveend", load);
    return () => {
      alive = false;
      m.off("moveend", load);
    };
  }, [showNetwork]);

  return <div ref={el} className="map" />;
}
