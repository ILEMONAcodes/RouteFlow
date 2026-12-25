/**
 * Prototype data for the dispatch UI (phase 1).
 * Everything here is example data so the flow can be reviewed end to end.
 * Prices here are the offline fallback for the booking flow; live prices
 * come from POST /v1/pricing/quotes when the API is running. Money is kobo.
 */

export type VehicleType = "bike" | "car" | "van";
export type WhoPays = "me" | "receiver";
export type PaymentType = "card" | "transfer" | "cod";
export type JobStatus =
  | "needs-rider"
  | "assigned"
  | "picked-up"
  | "on-the-way"
  | "delivered"
  | "delayed"
  | "failed";

export interface AreaPoint {
  name: string;
  /** Rough grid position (km-ish) used only to estimate prototype distance. */
  x: number;
  y: number;
  /** Position on the stylized map, viewBox 0 0 400 320. */
  mapX: number;
  mapY: number;
  /** Approximate centre of the area, used for live quote requests. */
  lat: number;
  lng: number;
}

export const AREAS: AreaPoint[] = [
  { name: "Gwarimpa", x: -6, y: 5, mapX: 62, mapY: 58, lat: 9.109, lng: 7.406 },
  { name: "Berger", x: -4, y: 3, mapX: 118, mapY: 96, lat: 9.064, lng: 7.434 },
  { name: "Jabi", x: -3, y: 2, mapX: 140, mapY: 128, lat: 9.068, lng: 7.424 },
  { name: "Wuse", x: 0, y: 0, mapX: 205, mapY: 165, lat: 9.07, lng: 7.465 },
  { name: "Banex", x: 1, y: 1, mapX: 228, mapY: 142, lat: 9.082, lng: 7.487 },
  { name: "Maitama", x: 2, y: 2.5, mapX: 258, mapY: 104, lat: 9.09, lng: 7.495 },
  { name: "Asokoro", x: 4, y: 0, mapX: 318, mapY: 168, lat: 9.042, lng: 7.526 },
  { name: "Garki", x: 1, y: -2, mapX: 232, mapY: 212, lat: 9.032, lng: 7.491 },
  { name: "Area 1", x: 1, y: -3.5, mapX: 238, mapY: 248, lat: 9.034, lng: 7.476 },
  { name: "Lugbe", x: -2, y: -9, mapX: 150, mapY: 292, lat: 8.977, lng: 7.373 },
];

export const LANDMARKS = [
  "Banex Plaza, Wuse 2",
  "Berger Junction",
  "Jabi Lake Mall",
  "Gwarimpa Estate gate",
  "Area 1 shopping complex",
  "Maitama, Aguiyi Ironsi Street",
  "Wuse Market",
  "Asokoro, Yakubu Gowon Crescent",
];

export function findArea(text: string): AreaPoint {
  const lower = text.toLowerCase();
  return (
    AREAS.find((a) => lower.includes(a.name.toLowerCase())) ??
    AREAS.find((a) => a.name === "Wuse")!
  );
}

/**
 * Resolve free text to a known Abuja area for a live quote, or null when the
 * text matches no known area. Longest name wins so "Banex Plaza, Wuse 2"
 * resolves to Banex, not Wuse.
 */
export function resolveArea(text: string): AreaPoint | null {
  const lower = text.trim().toLowerCase();
  if (!lower) return null;
  const matches = AREAS.filter((a) => lower.includes(a.name.toLowerCase()));
  if (matches.length === 0) return null;
  return matches.sort((a, b) => b.name.length - a.name.length)[0];
}

export function estimateDistanceKm(pickup: string, dropoff: string): number {
  const a = findArea(pickup);
  const b = findArea(dropoff);
  const straight = Math.hypot(a.x - b.x, a.y - b.y);
  return Math.min(28, Math.max(3, Math.round((straight * 1.4 + 2) * 10) / 10));
}

export const VEHICLES: {
  id: VehicleType;
  label: string;
  note: string;
  baseKobo: number;
  perKmKobo: number;
}[] = [
  { id: "bike", label: "Motorbike", note: "Fastest for small parcels", baseKobo: 120000, perKmKobo: 11000 },
  { id: "car", label: "Car", note: "Bigger or fragile items", baseKobo: 250000, perKmKobo: 22000 },
  { id: "van", label: "Van", note: "Bulk and heavy loads", baseKobo: 450000, perKmKobo: 34000 },
];

export const SERVICE_FEE_KOBO = 20000;

export interface Quote {
  distanceKm: number;
  etaMins: [number, number];
  baseKobo: number;
  distanceKobo: number;
  /** Per-minute charge; 0 with current rates. */
  timeKobo: number;
  /** Added when the minimum fare applies; 0 otherwise. */
  minimumAdjustmentKobo: number;
  serviceKobo: number;
  /** Difference from rounding the total to the nearest ₦50; can be negative. */
  roundingAdjustmentKobo: number;
  totalKobo: number;
}

/** Offline fallback quote with prototype rates, used when the API is unreachable. */
export function quoteFor(pickup: string, dropoff: string, vehicle: VehicleType): Quote {
  const v = VEHICLES.find((x) => x.id === vehicle) ?? VEHICLES[0];
  const distanceKm = estimateDistanceKm(pickup, dropoff);
  const distanceKobo = Math.round(v.perKmKobo * distanceKm);
  const raw = v.baseKobo + distanceKobo + SERVICE_FEE_KOBO;
  const totalKobo = Math.round(raw / 5000) * 5000; // nearest ₦50
  const mins = Math.round(distanceKm * 3.2 + 12);
  return {
    distanceKm,
    etaMins: [mins, mins + 9],
    baseKobo: v.baseKobo,
    distanceKobo,
    timeKobo: 0,
    minimumAdjustmentKobo: 0,
    serviceKobo: SERVICE_FEE_KOBO,
    roundingAdjustmentKobo: totalKobo - raw,
    totalKobo,
  };
}

export const ITEM_TYPES = [
  "Documents",
  "Small parcel",
  "Pharmacy items",
  "Food items / groceries",
  "Electronics / gadgets",
  "Clothes / fashion",
  "Fragile item",
  "Other",
];

export const PROHIBITED_NOTE =
  "We cannot carry cash, fuel, gas cylinders, weapons, or illegal items. If you are not sure, call us before you book.";

export const RIDER = {
  name: "Musa Abdullahi",
  initials: "MA",
  rating: 4.9,
  completedDeliveries: 1240,
  plate: "ABC-123XY",
  vehicle: "Red motorbike",
  phone: "+234 803 555 0142",
};

export const RECENT_DELIVERIES = [
  { id: "RF-1031", from: "Wuse", to: "Gwarimpa", item: "Pharmacy items", priceKobo: 280000, when: "Yesterday" },
  { id: "RF-1027", from: "Banex Plaza, Wuse 2", to: "Jabi", item: "Electronics / gadgets", priceKobo: 240000, when: "Mon" },
  { id: "RF-1019", from: "Maitama", to: "Area 1", item: "Documents", priceKobo: 260000, when: "Last week" },
];

export interface RiderRequest {
  id: string;
  category: string;
  recipient: string;
  pickup: string;
  dropoff: string;
  distanceKm: number;
  payKobo: number;
  codKobo: number;
}

export const RIDER_REQUESTS: RiderRequest[] = [
  { id: "RF-1049", category: "Electronics / gadgets", recipient: "Paul Pogba", pickup: "Banex Plaza, Wuse 2", dropoff: "Gwarimpa, 3rd Avenue gate", distanceKm: 9.4, payKobo: 210000, codKobo: 0 },
  { id: "RF-1050", category: "Food items / groceries", recipient: "Aisha Bello", pickup: "Wuse Market", dropoff: "Gwarimpa Estate gate", distanceKm: 12.9, payKobo: 235000, codKobo: 1500000 },
  { id: "RF-1051", category: "Pharmacy items", recipient: "Chidi Okafor", pickup: "Maitama, Aguiyi Ironsi Street", dropoff: "Jabi Lake Mall", distanceKm: 7.1, payKobo: 180000, codKobo: 0 },
  { id: "RF-1052", category: "Documents", recipient: "Fatima Sani", pickup: "Asokoro, Yakubu Gowon Crescent", dropoff: "Area 1 shopping complex", distanceKm: 8.6, payKobo: 195000, codKobo: 0 },
];

export interface DashboardJob {
  id: string;
  pickup: string;
  dropoff: string;
  item: string;
  receiver: string;
  status: JobStatus;
  reason?: string;
  rider?: string;
  plate?: string;
  priceKobo: number;
  codKobo: number;
  eta: string;
  vehicle: VehicleType;
}

export const DASHBOARD_JOBS: DashboardJob[] = [
  { id: "RF-1042", pickup: "Wuse", dropoff: "Gwarimpa", item: "Pharmacy items", receiver: "Aisha Bello", status: "on-the-way", rider: "Musa Abdullahi", plate: "ABC-123XY", priceKobo: 280000, codKobo: 1500000, eta: "18-27 min", vehicle: "bike" },
  { id: "RF-1043", pickup: "Maitama", dropoff: "Jabi", item: "Documents", receiver: "Chidi Okafor", status: "needs-rider", reason: "No rider yet · waiting 12 min", priceKobo: 240000, codKobo: 0, eta: "Waiting", vehicle: "bike" },
  { id: "RF-1044", pickup: "Banex", dropoff: "Area 1", item: "Electronics / gadgets", receiver: "Paul Pogba", status: "delayed", reason: "Rider delayed · Berger traffic", rider: "Ibrahim Yusuf", plate: "KJA-884QT", priceKobo: 260000, codKobo: 0, eta: "31-40 min", vehicle: "bike" },
  { id: "RF-1045", pickup: "Asokoro", dropoff: "Garki", item: "Small parcel", receiver: "Fatima Sani", status: "picked-up", rider: "Blessing Eze", plate: "ABJ-207LM", priceKobo: 230000, codKobo: 800000, eta: "14-21 min", vehicle: "car" },
  { id: "RF-1046", pickup: "Jabi", dropoff: "Lugbe", item: "Food items / groceries", receiver: "Tunde Adeyemi", status: "failed", reason: "Receiver unreachable · 3 calls", rider: "Segun Bakare", plate: "ABC-551DE", priceKobo: 390000, codKobo: 2200000, eta: "Action needed", vehicle: "van" },
  { id: "RF-1047", pickup: "Wuse", dropoff: "Maitama", item: "Clothes / fashion", receiver: "Ngozi Obi", status: "delivered", rider: "Musa Abdullahi", plate: "ABC-123XY", priceKobo: 210000, codKobo: 0, eta: "Delivered 2:41 pm", vehicle: "bike" },
  { id: "RF-1048", pickup: "Garki", dropoff: "Wuse", item: "Documents", receiver: "Halima Garba", status: "assigned", rider: "Ibrahim Yusuf", plate: "KJA-884QT", priceKobo: 200000, codKobo: 0, eta: "Pickup in 6-9 min", vehicle: "bike" },
];

export const DASHBOARD_RIDERS = [
  { name: "Musa Abdullahi", plate: "ABC-123XY", status: "On delivery", rating: 4.9, jobsToday: 11, earningsKobo: 2310000 },
  { name: "Ibrahim Yusuf", plate: "KJA-884QT", status: "On delivery", rating: 4.8, jobsToday: 9, earningsKobo: 1890000 },
  { name: "Blessing Eze", plate: "ABJ-207LM", status: "On delivery", rating: 5.0, jobsToday: 8, earningsKobo: 2040000 },
  { name: "Segun Bakare", plate: "ABC-551DE", status: "Needs help", rating: 4.7, jobsToday: 7, earningsKobo: 1420000 },
  { name: "Yusuf Danladi", plate: "RBC-309AA", status: "Online · Wuse", rating: 4.9, jobsToday: 6, earningsKobo: 1180000 },
  { name: "Grace Okoro", plate: "KJA-672BN", status: "Offline", rating: 4.8, jobsToday: 5, earningsKobo: 960000 },
];

export const WALLET_LEDGER = [
  { id: "RF-1047", label: "Delivery fee · Wuse to Maitama", amountKobo: 210000, when: "Today 2:41 pm" },
  { id: "RF-1041", label: "Cash on delivery collected", amountKobo: 1500000, when: "Today 1:18 pm" },
  { id: "RF-1038", label: "Delivery fee · Banex to Jabi", amountKobo: 240000, when: "Today 12:02 pm" },
  { id: "RF-1031", label: "Delivery fee · Wuse to Gwarimpa", amountKobo: 280000, when: "Yesterday" },
];

export const STATUS_LABEL: Record<JobStatus, string> = {
  "needs-rider": "Needs rider",
  assigned: "Rider assigned",
  "picked-up": "Picked up",
  "on-the-way": "On the way",
  delivered: "Delivered",
  delayed: "Delayed",
  failed: "Needs help",
};
