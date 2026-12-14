export interface MapProvider {
  name: string;
  init(mapElement: HTMLElement, options: MapOptions): Promise<MapInstance>;
  addMarker(map: MapInstance, marker: MarkerOptions): Promise<MarkerInstance>;
  removeMarker(map: MapInstance, markerId: string): void;
  updateMarkerPosition(map: MapInstance, markerId: string, lng: number, lat: number): void;
  setCenter(map: MapInstance, lng: number, lat: number, zoom?: number): void;
  fitBounds(map: MapInstance, bounds: [[number, number], [number, number]], padding?: number): void;
  addLine(map: MapInstance, line: LineOptions): Promise<LineInstance>;
  removeLine(map: MapInstance, lineId: string): void;
  onMapClick(map: MapInstance, handler: (lng: number, lat: number) => void): () => void;
  onMapMove(map: MapInstance, handler: () => void): () => void;
  geocode(query: string): Promise<GeocodeResult[]>;
  reverseGeocode(lng: number, lat: number): Promise<GeocodeResult | null>;
  getDirections(origin: [number, number], destination: [number, number]): Promise<DirectionsResult>;
  destroy(map: MapInstance): void;
}

export interface MapOptions {
  center: [number, number];
  zoom: number;
  style?: string;
  pitch?: number;
  bearing?: number;
}

export interface MapInstance {
  getCenter(): { lng: number; lat: number };
  getZoom(): number;
  getBounds(): [[number, number], [number, number]];
  setCenter(lng: number, lat: number): void;
  setZoom(zoom: number): void;
  jumpTo(options: { center: [number, number]; zoom: number }): void;
  easeTo(options: { center: [number, number]; zoom: number; duration?: number }): void;
}

export interface MarkerOptions {
  id: string;
  lng: number;
  lat: number;
  element?: HTMLElement;
  anchor?: "center" | "top" | "bottom" | "left" | "right";
  popup?: string;
}

export interface MarkerInstance {
  setLngLat(lng: number, lat: number): void;
  remove(): void;
  getElement(): HTMLElement | null;
}

export interface LineOptions {
  id: string;
  coordinates: [number, number][];
  color?: string;
  width?: number;
  opacity?: number;
}

export interface LineInstance {
  setCoordinates(coordinates: [number, number][]): void;
  remove(): void;
}

export interface GeocodeResult {
  placeId: string;
  name: string;
  address: string;
  lng: number;
  lat: number;
  areaName?: string;
  category?: string;
}

export interface DirectionsResult {
  distance: number;
  duration: number;
  geometry: {
    type: "LineString";
    coordinates: [number, number][];
  };
}

let currentProvider: MapProvider | null = null;

export async function getMapProvider(): Promise<MapProvider> {
  if (currentProvider) return currentProvider;

  const { config } = await import("./config");

  if (config.mapProvider === "google") {
    const { googleMapsProvider: provider } = await import("./map-providers/google");
    currentProvider = provider;
  } else {
    const { mapLibreProvider: provider } = await import("./map-providers/maplibre");
    currentProvider = provider;
  }

  return currentProvider;
}

export function setMapProvider(provider: MapProvider): void {
  currentProvider = provider;
}