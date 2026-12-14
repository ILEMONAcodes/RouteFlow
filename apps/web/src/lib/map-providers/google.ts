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

class GoogleMapsProvider implements MapProvider {
  name = "google";
  private map: google.maps.Map | null = null;
  private markers: Map<string, google.maps.Marker> = new Map();
  private polylines: Map<string, google.maps.Polyline> = new Map();

  async init(mapElement: HTMLElement, options: MapOptions): Promise<MapInstance> {
    const { config } = await import("../config");

    await this.loadGoogleMapsScript(config.mapApiKey);

    this.map = new google.maps.Map(mapElement, {
      center: { lat: options.center[1], lng: options.center[0] },
      zoom: options.zoom,
      mapTypeId: google.maps.MapTypeId.ROADMAP,
      styles: [],
      disableDefaultUI: true,
      gestureHandling: "greedy",
    });

    return this.createMapInstance(this.map);
  }

  private loadGoogleMapsScript(apiKey: string): Promise<void> {
    if (typeof window !== "undefined" && (window as any).google?.maps) return Promise.resolve();

    return new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = `https://maps.googleapis.com/maps/api/js?key=${apiKey}&libraries=places,geometry`;
      script.async = true;
      script.defer = true;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error("Failed to load Google Maps"));
      document.head.appendChild(script);
    });
  }

  private createMapInstance(map: google.maps.Map): MapInstance {
    return {
      getCenter: () => {
        const center = map.getCenter()!;
        return { lng: center.lng(), lat: center.lat() };
      },
      getZoom: () => map.getZoom() || 0,
      getBounds: () => {
        const bounds = map.getBounds()!;
        return [
          [bounds.getSouthWest().lng(), bounds.getSouthWest().lat()],
          [bounds.getNorthEast().lng(), bounds.getNorthEast().lat()],
        ];
      },
      setCenter: (lng: number, lat: number) => map.setCenter({ lat, lng }),
      setZoom: (zoom: number) => map.setZoom(zoom),
      jumpTo: ({ center, zoom }) => {
        map.setCenter({ lat: center[1], lng: center[0] });
        map.setZoom(zoom);
      },
      easeTo: ({ center, zoom }) => {
        map.panTo({ lat: center[1], lng: center[0] });
        map.setZoom(zoom);
      },
    };
  }

  async addMarker(map: MapInstance, options: MarkerOptions): Promise<MarkerInstance> {
    if (!this.map) throw new Error("Map not initialized");

    const marker = new google.maps.Marker({
      position: { lat: options.lat, lng: options.lng },
      map: this.map,
      title: options.popup,
      icon: options.element
        ? { url: "", scaledSize: new google.maps.Size(24, 24) }
        : undefined,
    });

    if (options.popup) {
      const infoWindow = new google.maps.InfoWindow({ content: options.popup });
      marker.addListener("click", () => infoWindow.open(this.map!, marker));
    }

    this.markers.set(options.id, marker);

    return {
      setLngLat: (lng: number, lat: number) => marker.setPosition({ lat, lng }),
      remove: () => {
        marker.setMap(null);
        this.markers.delete(options.id);
      },
      getElement: () => null,
    };
  }

  removeMarker(map: MapInstance, markerId: string): void {
    const marker = this.markers.get(markerId);
    if (marker) {
      marker.setMap(null);
      this.markers.delete(markerId);
    }
  }

  updateMarkerPosition(map: MapInstance, markerId: string, lng: number, lat: number): void {
    const marker = this.markers.get(markerId);
    if (marker) {
      marker.setPosition({ lat, lng });
    }
  }

  setCenter(map: MapInstance, lng: number, lat: number, zoom?: number): void {
    if (!this.map) return;
    this.map.setCenter({ lat, lng });
    if (zoom !== undefined) this.map.setZoom(zoom);
  }

  fitBounds(map: MapInstance, bounds: [[number, number], [number, number]], padding = 50): void {
    if (!this.map) return;
    const googleBounds = new google.maps.LatLngBounds(
      { lat: bounds[0][1], lng: bounds[0][0] },
      { lat: bounds[1][1], lng: bounds[1][0] }
    );
    this.map.fitBounds(googleBounds, padding);
  }

  async addLine(map: MapInstance, options: LineOptions): Promise<LineInstance> {
    if (!this.map) throw new Error("Map not initialized");

    const path = options.coordinates.map(([lng, lat]) => ({ lat, lng }));
    const polyline = new google.maps.Polyline({
      path,
      geodesic: true,
      strokeColor: options.color || "#1D4ED8",
      strokeOpacity: options.opacity || 0.8,
      strokeWeight: options.width || 4,
      map: this.map,
    });

    this.polylines.set(options.id, polyline);

    return {
      setCoordinates: (coordinates: [number, number][]) => {
        const path = coordinates.map(([lng, lat]) => ({ lat, lng }));
        polyline.setPath(path);
      },
      remove: () => {
        polyline.setMap(null);
        this.polylines.delete(options.id);
      },
    };
  }

  removeLine(map: MapInstance, lineId: string): void {
    const polyline = this.polylines.get(lineId);
    if (polyline) {
      polyline.setMap(null);
      this.polylines.delete(lineId);
    }
  }

  onMapClick(map: MapInstance, handler: (lng: number, lat: number) => void): () => void {
    if (!this.map) return () => {};
    const listener = this.map.addListener("click", (e: google.maps.MapMouseEvent) => {
      if (e.latLng) handler(e.latLng.lng(), e.latLng.lat());
    });
    return () => google.maps.event.removeListener(listener);
  }

  onMapMove(map: MapInstance, handler: () => void): () => void {
    if (!this.map) return () => {};
    const listener = this.map.addListener("idle", handler);
    return () => google.maps.event.removeListener(listener);
  }

  async geocode(query: string): Promise<GeocodeResult[]> {
    const { config } = await import("../config");
    if (!config.mapApiKey) return [];

    const geocoder = new google.maps.Geocoder();
    return new Promise((resolve) => {
      geocoder.geocode({ address: query, componentRestrictions: { country: "NG" } }, (results, status) => {
        if (status !== "OK" || !results) {
          resolve([]);
          return;
        }
        resolve(
          results.slice(0, 5).map((r) => ({
            placeId: r.place_id,
            name: r.formatted_address,
            address: r.formatted_address,
            lng: r.geometry.location.lng(),
            lat: r.geometry.location.lat(),
            areaName: r.address_components?.find((c) => c.types.includes("locality"))?.long_name,
          }))
        );
      });
    });
  }

  async reverseGeocode(lng: number, lat: number): Promise<GeocodeResult | null> {
    const geocoder = new google.maps.Geocoder();
    return new Promise((resolve) => {
      geocoder.geocode({ location: { lat, lng } }, (results, status) => {
        if (status !== "OK" || !results || results.length === 0) {
          resolve(null);
          return;
        }
        const r = results[0];
        resolve({
          placeId: r.place_id,
          name: r.formatted_address,
          address: r.formatted_address,
          lng: r.geometry.location.lng(),
          lat: r.geometry.location.lat(),
          areaName: r.address_components?.find((c) => c.types.includes("locality"))?.long_name,
        });
      });
    });
  }

  async getDirections(origin: [number, number], destination: [number, number]): Promise<DirectionsResult> {
    const directionsService = new google.maps.DirectionsService();
    return new Promise((resolve) => {
      directionsService.route(
        {
          origin: { lat: origin[1], lng: origin[0] },
          destination: { lat: destination[1], lng: destination[0] },
          travelMode: google.maps.TravelMode.DRIVING,
        },
        (result, status) => {
          if (status !== "OK" || !result) {
            resolve({
              distance: 0,
              duration: 0,
              geometry: { type: "LineString", coordinates: [origin, destination] },
            });
            return;
          }
          const route = result.routes[0];
          const leg = route.legs[0];
          const path = route.overview_path.map((p) => [p.lng(), p.lat()] as [number, number]);
          resolve({
            distance: leg.distance?.value ? leg.distance.value / 1000 : 0,
            duration: leg.duration?.value ? Math.round(leg.duration.value / 60) : 0,
            geometry: { type: "LineString", coordinates: path },
          });
        }
      );
    });
  }

  destroy(map: MapInstance): void {
    this.markers.forEach((marker) => marker.setMap(null));
    this.markers.clear();
    this.polylines.forEach((polyline) => polyline.setMap(null));
    this.polylines.clear();
    this.map = null;
  }
}

export const googleMapsProvider = new GoogleMapsProvider();