import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type {
  MapProvider,
  MapOptions,
  MapInstance,
  MarkerOptions,
  MarkerInstance,
  LineOptions,
  LineInstance,
  GeocodeResult,
  DirectionsResult,
} from "../map";

class MapLibreProvider implements MapProvider {
  name = "maplibre";
  private map: maplibregl.Map | null = null;
  private markers: Map<string, maplibregl.Marker> = new Map();
  private lines: Map<string, { source: string; layer: string }> = new Map();

  async init(mapElement: HTMLElement, options: MapOptions): Promise<MapInstance> {
    const { config } = await import("../config");

    const style = config.mapStyleUrl || `https://api.maptiler.com/maps/streets/style.json?key=${config.mapApiKey}`;

    this.map = new maplibregl.Map({
      container: mapElement,
      style,
      center: options.center,
      zoom: options.zoom,
      pitch: options.pitch ?? 0,
      bearing: options.bearing ?? 0,
      antialias: true,
    });

    return this.createMapInstance(this.map);
  }

  private createMapInstance(map: maplibregl.Map): MapInstance {
    return {
      getCenter: () => {
        const center = map.getCenter();
        return { lng: center.lng, lat: center.lat };
      },
      getZoom: () => map.getZoom(),
      getBounds: () => {
        const bounds = map.getBounds();
        return [
          [bounds.getWest(), bounds.getSouth()],
          [bounds.getEast(), bounds.getNorth()],
        ];
      },
      setCenter: (lng: number, lat: number) => map.setCenter([lng, lat]),
      setZoom: (zoom: number) => map.setZoom(zoom),
      jumpTo: ({ center, zoom }) => map.jumpTo({ center, zoom }),
      easeTo: ({ center, zoom, duration }) => map.easeTo({ center, zoom, duration }),
    };
  }

  async addMarker(map: MapInstance, options: MarkerOptions): Promise<MarkerInstance> {
    if (!this.map) throw new Error("Map not initialized");

    const el = options.element || this.createDefaultMarker(options.anchor === "bottom");
    const marker = new maplibregl.Marker({ element: el, anchor: options.anchor || "bottom" })
      .setLngLat([options.lng, options.lat])
      .addTo(this.map);

    if (options.popup) {
      marker.setPopup(new maplibregl.Popup().setHTML(options.popup));
    }

    this.markers.set(options.id, marker);

    return {
      setLngLat: (lng: number, lat: number) => marker.setLngLat([lng, lat]),
      remove: () => {
        marker.remove();
        this.markers.delete(options.id);
      },
      getElement: () => marker.getElement(),
    };
  }

  private createDefaultMarker(isVehicle = false): HTMLElement {
    const el = document.createElement("div");
    el.style.width = isVehicle ? "32px" : "24px";
    el.style.height = isVehicle ? "32px" : "24px";
    el.style.borderRadius = "50%";
    el.style.backgroundColor = isVehicle ? "#1D4ED8" : "#C62828";
    el.style.border = "3px solid white";
    el.style.boxShadow = "0 2px 8px rgba(0,0,0,0.3)";
    return el;
  }

  removeMarker(map: MapInstance, markerId: string): void {
    const marker = this.markers.get(markerId);
    if (marker) {
      marker.remove();
      this.markers.delete(markerId);
    }
  }

  updateMarkerPosition(map: MapInstance, markerId: string, lng: number, lat: number): void {
    const marker = this.markers.get(markerId);
    if (marker) {
      marker.setLngLat([lng, lat]);
    }
  }

  setCenter(map: MapInstance, lng: number, lat: number, zoom?: number): void {
    if (!this.map) return;
    if (zoom !== undefined) {
      this.map.jumpTo({ center: [lng, lat], zoom });
    } else {
      this.map.setCenter([lng, lat]);
    }
  }

  fitBounds(map: MapInstance, bounds: [[number, number], [number, number]], padding = 50): void {
    if (!this.map) return;
    this.map.fitBounds(
      [[bounds[0][0], bounds[0][1]], [bounds[1][0], bounds[1][1]]] as maplibregl.LngLatBoundsLike,
      { padding, duration: 500 }
    );
  }

  async addLine(map: MapInstance, options: LineOptions): Promise<LineInstance> {
    if (!this.map) throw new Error("Map not initialized");

    const sourceId = `line-${options.id}`;
    const layerId = `line-layer-${options.id}`;

    this.map.addSource(sourceId, {
      type: "geojson",
      data: {
        type: "Feature",
        properties: {},
        geometry: {
          type: "LineString",
          coordinates: options.coordinates,
        },
      },
    });

    this.map.addLayer({
      id: layerId,
      type: "line",
      source: sourceId,
      layout: { "line-cap": "round", "line-join": "round" },
      paint: {
        "line-color": options.color || "#1D4ED8",
        "line-width": options.width || 4,
        "line-opacity": options.opacity || 0.8,
      },
    });

    this.lines.set(options.id, { source: sourceId, layer: layerId });

    return {
      setCoordinates: (coordinates: [number, number][]) => {
        const source = this.map?.getSource(sourceId) as maplibregl.GeoJSONSource;
        if (source) {
          source.setData({
            type: "Feature",
            properties: {},
            geometry: { type: "LineString", coordinates },
          });
        }
      },
      remove: () => {
        this.map?.removeLayer(layerId);
        this.map?.removeSource(sourceId);
        this.lines.delete(options.id);
      },
    };
  }

  removeLine(map: MapInstance, lineId: string): void {
    const line = this.lines.get(lineId);
    if (line) {
      this.map?.removeLayer(line.layer);
      this.map?.removeSource(line.source);
      this.lines.delete(lineId);
    }
  }

  onMapClick(map: MapInstance, handler: (lng: number, lat: number) => void): () => void {
    if (!this.map) return () => {};
    const callback = (e: maplibregl.MapMouseEvent) => handler(e.lngLat.lng, e.lngLat.lat);
    this.map.on("click", callback);
    return () => this.map?.off("click", callback);
  }

  onMapMove(map: MapInstance, handler: () => void): () => void {
    if (!this.map) return () => {};
    this.map.on("moveend", handler);
    return () => this.map?.off("moveend", handler);
  }

  async geocode(query: string): Promise<GeocodeResult[]> {
    const { config } = await import("../config");
    if (!config.mapApiKey) return [];

    try {
      const response = await fetch(
        `https://api.maptiler.com/geocoding/${encodeURIComponent(query)}.json?key=${config.mapApiKey}&limit=5&country=ng`
      );
      const data = await response.json();
      return data.features.map((f: any) => ({
        placeId: f.id,
        name: f.place_name,
        address: f.place_name,
        lng: f.center[0],
        lat: f.center[1],
        areaName: f.context?.find((c: any) => c.id.includes("place"))?.text,
        category: f.properties?.category,
      }));
    } catch {
      return [];
    }
  }

  async reverseGeocode(lng: number, lat: number): Promise<GeocodeResult | null> {
    const { config } = await import("../config");
    if (!config.mapApiKey) return null;

    try {
      const response = await fetch(
        `https://api.maptiler.com/geocoding/${lng},${lat}.json?key=${config.mapApiKey}&limit=1`
      );
      const data = await response.json();
      if (data.features.length === 0) return null;
      const f = data.features[0];
      return {
        placeId: f.id,
        name: f.place_name,
        address: f.place_name,
        lng: f.center[0],
        lat: f.center[1],
        areaName: f.context?.find((c: any) => c.id.includes("place"))?.text,
        category: f.properties?.category,
      };
    } catch {
      return null;
    }
  }

  async getDirections(origin: [number, number], destination: [number, number]): Promise<DirectionsResult> {
    const { config } = await import("../config");
    if (!config.mapApiKey) {
      return {
        distance: 0,
        duration: 0,
        geometry: { type: "LineString", coordinates: [origin, destination] },
      };
    }

    try {
      const response = await fetch(
        `https://api.maptiler.com/routing/v1/driving/${origin[0]},${origin[1]};${destination[0]},${destination[1]}.json?key=${config.mapApiKey}&overview=full&geometries=geojson`
      );
      const data = await response.json();
      if (data.routes.length === 0) throw new Error("No route found");
      const route = data.routes[0];
      return {
        distance: route.distance / 1000,
        duration: Math.round(route.duration / 60),
        geometry: route.geometry,
      };
    } catch {
      return {
        distance: 0,
        duration: 0,
        geometry: { type: "LineString", coordinates: [origin, destination] },
      };
    }
  }

  destroy(map: MapInstance): void {
    this.markers.forEach((marker) => marker.remove());
    this.markers.clear();
    this.lines.forEach(({ source, layer }) => {
      this.map?.removeLayer(layer);
      this.map?.removeSource(source);
    });
    this.lines.clear();
    this.map?.remove();
    this.map = null;
  }
}

export const mapLibreProvider = new MapLibreProvider();