"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { Button, Input, Sheet, Card, CardContent } from "@/components/ui";
import { MapPin, MagnifyingGlass, Heart, Clock, X, MapPin as NavigationIcon, Car, CaretDown } from "@phosphor-icons/react";
import { getMapProvider } from "@/lib/map";
import { api } from "@/lib/api";
import { formatKobo } from "@/lib/money";
import { useAuthStore, useUIStore } from "@/lib/store";
import { config } from "@/lib/config";

const ABUJA_CENTER: [number, number] = [7.3986, 9.0579]; // [lng, lat]

const savedPlaces = [
  { id: "1", name: "Home", address: "Wuse 2, Abuja", lat: 9.0579, lng: 7.3986, type: "home" },
  { id: "2", name: "Work", address: "Maitama, Abuja", lat: 9.0722, lng: 7.4913, type: "work" },
];

const recentTrips = [
  { id: "3", name: "Banex Plaza", address: "Banex, Wuse 2", lat: 9.0500, lng: 7.4100, type: "recent" },
  { id: "4", name: "Berger Roundabout", address: "Berger, Abuja", lat: 9.0800, lng: 7.4500, type: "recent" },
  { id: "5", name: "Area 1", address: "Area 1, Garki", lat: 9.0300, lng: 7.4800, type: "recent" },
];

export default function RiderHomePage() {
  const router = useRouter();
  const { userId } = useAuthStore();
  const { bottomSheetOpen, bottomSheetContent, closeBottomSheet, openBottomSheet } = useUIStore();
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<any>(null);
  const providerRef = useRef<any>(null);
  const [pickup, setPickup] = useState("");
  const [dropoff, setDropoff] = useState("");
  const [pickupCoords, setPickupCoords] = useState<[number, number] | null>(null);
  const [dropoffCoords, setDropoffCoords] = useState<[number, number] | null>(null);
  const [quotes, setQuotes] = useState<Record<string, number>>({});
  const [loadingQuotes, setLoadingQuotes] = useState(false);
  const [searchResults, setSearchResults] = useState<any[]>([]);
  const [searchInput, setSearchInput] = useState<"pickup" | "dropoff" | null>(null);
  const [selectedCategory, setSelectedCategory] = useState("economy");
  const [driverMarkers, setDriverMarkers] = useState<Map<string, any>>(new Map());

  useEffect(() => {
    initMap();
    return () => {
      providerRef.current?.destroy(mapInstanceRef.current);
    };
  }, []);

  const initMap = async () => {
    if (!mapContainerRef.current) return;
    const provider = await getMapProvider();
    providerRef.current = provider;
    const instance = await provider.init(mapContainerRef.current, {
      center: ABUJA_CENTER,
      zoom: 13,
    });
    mapInstanceRef.current = instance;

    // Load nearby drivers
    loadDrivers();

    // Set up map click for pickup/dropoff
    const cleanupClick = provider.onMapClick(instance, (lng, lat) => {
      if (searchInput === "pickup") {
        handleMapSelect("pickup", lng, lat);
      } else if (searchInput === "dropoff") {
        handleMapSelect("dropoff", lng, lat);
      }
    });

    return () => cleanupClick();
  };

  const loadDrivers = async () => {
    try {
      const response = await api.get("/drivers/nearby", {
        params: { lng: ABUJA_CENTER[0], lat: ABUJA_CENTER[1], radius_km: 5 },
      });
      // Add driver markers to map
    } catch (e) {
      console.log("Drivers endpoint not ready");
    }
  };

  const handleMapSelect = async (type: "pickup" | "dropoff", lng: number, lat: number) => {
    const provider = providerRef.current;
    if (!provider) return;

    const result = await provider.reverseGeocode(lng, lat);
    if (result) {
      if (type === "pickup") {
        setPickup(result.address);
        setPickupCoords([lng, lat]);
      } else {
        setDropoff(result.address);
        setDropoffCoords([lng, lat]);
      }
      setSearchInput(null);
      closeBottomSheet();
      fetchQuotes();
    }
  };

  const handleSearch = async (query: string, type: "pickup" | "dropoff") => {
    if (query.length < 2) {
      setSearchResults([]);
      return;
    }
    const provider = providerRef.current;
    if (!provider) return;

    const results = await provider.geocode(query);
    setSearchResults(results);
    setSearchInput(type);
    openBottomSheet("search");
  };

  const selectSearchResult = (result: any, type: "pickup" | "dropoff") => {
    if (type === "pickup") {
      setPickup(result.address);
      setPickupCoords([result.lng, result.lat]);
    } else {
      setDropoff(result.address);
      setDropoffCoords([result.lng, result.lat]);
    }
    setSearchResults([]);
    setSearchInput(null);
    closeBottomSheet();
    fetchQuotes();
  };

  const fetchQuotes = async () => {
    if (!pickupCoords || !dropoffCoords) return;
    setLoadingQuotes(true);
    try {
      const response = await api.post<{ fares: Record<string, number> }>("/pricing/quotes", {
        pickup_lat: pickupCoords[1],
        pickup_lng: pickupCoords[0],
        dropoff_lat: dropoffCoords[1],
        dropoff_lng: dropoffCoords[0],
      });
      setQuotes(response.fares);
    } catch (e) {
      console.error("Failed to fetch quotes", e);
    } finally {
      setLoadingQuotes(false);
    }
  };

  const handleRequestRide = async () => {
    if (!pickupCoords || !dropoffCoords || !pickup || !dropoff) return;
    try {
      const response = await api.post<{ id: string }>("/trips", {
        pickup_lat: pickupCoords[1],
        pickup_lng: pickupCoords[0],
        pickup_address: pickup,
        dropoff_lat: dropoffCoords[1],
        dropoff_lng: dropoffCoords[0],
        dropoff_address: dropoff,
        payment_method: "cash",
      }, { idempotencyKey: `trip-${Date.now()}` });
      router.push(`/trip/${response.id}`);
    } catch (e: any) {
      alert(e.response?.data?.message || "Failed to request ride");
    }
  };

  const categories = [
    { id: "economy", name: "Economy", icon: Car, description: "Affordable everyday rides" },
    { id: "comfort", name: "Comfort", icon: Car, description: "Newer cars, extra legroom" },
    { id: "premium", name: "Premium", icon: Car, description: "Top-rated drivers, luxury cars" },
  ];

  return (
    <div className="h-screen w-full relative overflow-hidden">
      {/* Map */}
      <div ref={mapContainerRef} className="absolute inset-0" />

      {/* Top Search Bar */}
      <div className="absolute top-4 left-4 right-4 z-20 max-w-3xl mx-auto">
        <div className="bg-surface-light dark:bg-surface-dark rounded-[16px] shadow-sheet p-3 space-y-3">
          {/* Pickup */}
          <div className="relative">
            <label htmlFor="pickup" className="sr-only">Pickup location</label>
            <div className="relative flex items-center">
              <span className="absolute left-3 w-2.5 h-2.5 rounded-full bg-text-light dark:bg-text-dark shrink-0" />
              <Input
                id="pickup"
                value={pickup}
                onChange={(e) => { setPickup(e.target.value); handleSearch(e.target.value, "pickup"); }}
                placeholder="Where to? (e.g., Banex, Berger, Area 1)"
                leftIcon={<MapPin size={20} weight="bold" className="text-muted-light dark:text-muted-dark" />}
                className="pl-10 bg-transparent border-0 focus:ring-0 h-[50px] text-base"
                autoComplete="off"
              />
              {pickup && (
                <button
                  onClick={() => { setPickup(""); setPickupCoords(null); setQuotes({}); }}
                  className="absolute right-3 text-muted-light dark:text-muted-dark"
                  aria-label="Clear pickup"
                >
                  <X size={20} weight="bold" />
                </button>
              )}
            </div>
          </div>

          <div className="h-px bg-muted-light/20 dark:bg-muted-dark/20 mx-3" />

          {/* Dropoff */}
          <div className="relative">
            <label htmlFor="dropoff" className="sr-only">Dropoff location</label>
            <div className="relative flex items-center">
              <span className="absolute left-3 w-2.5 h-2.5 bg-accent-light dark:bg-accent-dark shrink-0" />
              <Input
                id="dropoff"
                value={dropoff}
                onChange={(e) => { setDropoff(e.target.value); handleSearch(e.target.value, "dropoff"); }}
                placeholder="Enter destination"
                leftIcon={<NavigationIcon size={20} weight="bold" className="text-accent-light dark:text-accent-dark" />}
                className="pl-10 bg-transparent border-0 focus:ring-0 h-[50px] text-base"
                autoComplete="off"
              />
              {dropoff && (
                <button
                  onClick={() => { setDropoff(""); setDropoffCoords(null); setQuotes({}); }}
                  className="absolute right-3 text-muted-light dark:text-muted-dark"
                  aria-label="Clear dropoff"
                >
                  <X size={20} weight="bold" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Sheet - Search Results */}
      <Sheet
        isOpen={bottomSheetOpen && bottomSheetContent === "search" && searchResults.length > 0}
        onClose={closeBottomSheet}
        title="Search Results"
      >
        <div className="space-y-2 max-h-[60vh] overflow-y-auto">
          {searchResults.map((result, index) => (
            <button
              key={index}
              onClick={() => selectSearchResult(result, searchInput!)}
              className="w-full text-left p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition flex items-start space-x-3"
            >
              <div className="flex-shrink-0 mt-1">
                {searchInput === "pickup" ? (
                  <span className="w-2.5 h-2.5 rounded-full bg-text-light dark:bg-text-dark" />
                ) : (
                  <span className="w-2.5 h-2.5 bg-accent-light dark:bg-accent-dark" />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <p className="font-medium text-text-light dark:text-text-dark truncate">{result.name}</p>
                <p className="text-sm text-muted-light dark:text-muted-dark truncate">{result.address}</p>
                {result.areaName && (
                  <p className="text-xs text-accent-light dark:text-accent-dark">{result.areaName}</p>
                )}
              </div>
            </button>
          ))}
        </div>
      </Sheet>

      {/* Bottom Sheet - Saved/Recent Places */}
      <Sheet
        isOpen={bottomSheetOpen && bottomSheetContent === "places"}
        onClose={closeBottomSheet}
        title="Saved & Recent Places"
      >
        <div className="space-y-6">
          <div>
            <h3 className="text-sm font-semibold text-muted-light dark:text-muted-dark mb-3 flex items-center space-x-2">
              <Heart size={16} weight="bold" className="text-danger-light dark:text-danger-dark" />
              <span>Saved</span>
            </h3>
            <div className="space-y-2">
              {savedPlaces.map((place) => (
                <button
                  key={place.id}
                  onClick={() => {
                    setPickup(place.address);
                    setPickupCoords([place.lng, place.lat]);
                    closeBottomSheet();
                    fetchQuotes();
                  }}
                  className="w-full text-left p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition flex items-start space-x-3"
                >
                  <div className="flex-shrink-0 mt-1">
                    <span className="w-2.5 h-2.5 rounded-full bg-text-light dark:bg-text-dark" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-text-light dark:text-text-dark">{place.name}</p>
                    <p className="text-sm text-muted-light dark:text-muted-dark">{place.address}</p>
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div>
            <h3 className="text-sm font-semibold text-muted-light dark:text-muted-dark mb-3 flex items-center space-x-2">
              <Clock size={16} weight="bold" />
              <span>Recent</span>
            </h3>
            <div className="space-y-2">
              {recentTrips.map((place) => (
                <button
                  key={place.id}
                  onClick={() => {
                    setDropoff(place.address);
                    setDropoffCoords([place.lng, place.lat]);
                    closeBottomSheet();
                    fetchQuotes();
                  }}
                  className="w-full text-left p-3 rounded-[10px] hover:bg-raised-light dark:hover:bg-raised-dark transition flex items-start space-x-3"
                >
                  <div className="flex-shrink-0 mt-1">
                    <span className="w-2.5 h-2.5 bg-accent-light dark:bg-accent-dark" />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="font-medium text-text-light dark:text-text-dark">{place.name}</p>
                    <p className="text-sm text-muted-light dark:text-muted-dark">{place.address}</p>
                  </div>
                </button>
              ))}
            </div>
          </div>

          <Button variant="secondary" className="w-full" onClick={() => openBottomSheet("setOnMap")}>
            Set on Map
          </Button>
        </div>
      </Sheet>

      {/* Category Selector & Request Button */}
      <div className="absolute bottom-4 left-4 right-4 z-20 max-w-3xl mx-auto">
        <Card className="p-4">
          <div className="mb-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-semibold text-text-light dark:text-text-dark">Choose your ride</h3>
              {loadingQuotes && <span className="text-xs text-muted-light dark:text-muted-dark">Updating prices...</span>}
            </div>
            <div className="flex gap-2 overflow-x-auto pb-2">
              {categories.map((cat) => (
                <button
                  key={cat.id}
                  onClick={() => setSelectedCategory(cat.id)}
                  className={`flex-shrink-0 px-4 py-2 rounded-[10px] text-sm font-medium transition whitespace-nowrap ${
                    selectedCategory === cat.id
                      ? "bg-accent-light text-white"
                      : "bg-raised-light text-text-light dark:bg-raised-dark dark:text-text-dark"
                  }`}
                >
                  {cat.name}
                  {quotes[cat.id] && (
                    <span className="ml-2 font-bold">{formatKobo(quotes[cat.id])}</span>
                  )}
                </button>
              ))}
            </div>
          </div>

          <Button
            className="w-full"
            size="lg"
            onClick={handleRequestRide}
            disabled={!pickupCoords || !dropoffCoords || loadingQuotes}
          >
            Request {selectedCategory.charAt(0).toUpperCase() + selectedCategory.slice(1)}
            {quotes[selectedCategory] && <span className="ml-2">{formatKobo(quotes[selectedCategory])}</span>}
          </Button>
        </Card>
      </div>

      {/* Floating Action Buttons */}
      <div className="absolute right-4 bottom-32 z-20 flex flex-col gap-2">
        <button
          onClick={() => openBottomSheet("places")}
          className="w-12 h-12 rounded-full bg-surface-light dark:bg-surface-dark shadow-sheet flex items-center justify-center hover:bg-raised-light dark:hover:bg-raised-dark transition"
          aria-label="Saved places"
        >
          <Heart size={24} weight="bold" className="text-danger-light dark:text-danger-dark" />
        </button>
        <button
          onClick={() => {
            if (mapInstanceRef.current && providerRef.current) {
              navigator.geolocation.getCurrentPosition((pos) => {
                providerRef.current.setCenter(mapInstanceRef.current, pos.coords.longitude, pos.coords.latitude, 15);
              });
            }
          }}
          className="w-12 h-12 rounded-full bg-surface-light dark:bg-surface-dark shadow-sheet flex items-center justify-center hover:bg-raised-light dark:hover:bg-raised-dark transition"
          aria-label="Current location"
        >
          <MapPin size={24} weight="bold" className="text-accent-light dark:text-accent-dark" />
        </button>
      </div>
    </div>
  );
}