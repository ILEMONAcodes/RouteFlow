import { apiRequest, AuthApiError } from "@/lib/api/auth";
import type { PaymentStatus } from "@/lib/api/payments";
import type { VehicleType } from "@/lib/mock/dispatch";

export type DeliveryStatus =
  | "requested"
  | "assigned"
  | "picked_up"
  | "in_transit"
  | "delivered"
  | "cancelled"
  | "expired"
  | "failed";

export interface DeliveryCourier {
  id: string;
  full_name: string;
  phone: string;
  rating: number;
  total_deliveries: number;
}

export interface CourierLocation {
  lat: number;
  lng: number;
  heading: number | null;
  accuracy: number | null;
  updated_at: string;
}

export interface DeliveryVehicle {
  plate_number: string;
  make: string;
  model: string;
  color: string;
  vehicle_type: string;
}

export interface Delivery {
  id: string;
  status: DeliveryStatus;
  vehicle_type: VehicleType;
  speed: "standard" | "express" | "scheduled";
  scheduled_for: string | null;
  package_type: string;
  quantity: number;
  fragile: boolean;
  receiver_name: string;
  receiver_phone: string;
  gate_instruction: string | null;
  pickup_photo_url: string | null;
  proof_photo_url: string | null;
  who_pays: "sender" | "receiver";
  payment_method: string;
  pickup_lat: number;
  pickup_lng: number;
  pickup_address: string;
  dropoff_lat: number;
  dropoff_lng: number;
  dropoff_address: string;
  distance_km: number | null;
  duration_min: number | null;
  price_estimate_kobo: number;
  /** Server-computed total. The UI never re-derives money. */
  total_kobo: number;
  price_final_kobo: number | null;
  commission_kobo: number | null;
  service_fee_kobo: number;
  /** Goods cash to collect for the sender/shop (COD only). */
  cod_amount_kobo: number;
  /** Fee total + goods cash the rider handles on COD. */
  cash_to_collect_kobo: number;
  payment_status: PaymentStatus;
  /** Total minus commission; only sent to courier/admin viewers. */
  courier_earning_kobo: number | null;
  /** Only present for the customer who booked. Riders never receive codes. */
  pickup_code: string | null;
  receiver_code: string | null;
  requested_at: string;
  assigned_at: string | null;
  arrived_pickup_at: string | null;
  picked_up_at: string | null;
  in_transit_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  failed_at: string | null;
  expires_at: string | null;
  cancellation_reason: string | null;
  failure_reason: string | null;
  courier: DeliveryCourier | null;
  vehicle: DeliveryVehicle | null;
  /** Fresh rider position while active; null when none is known. */
  courier_location: CourierLocation | null;
}

export type DeliveryPhotoKind = "parcel" | "pickup" | "proof";

/** True when a photo URL is one of our uploaded keys of this kind. */
export function hasPhotoKind(url: string | null, kind: DeliveryPhotoKind): boolean {
  return Boolean(url && url.includes(`/deliveries/`) && url.includes(`/${kind}/`));
}

/** What a rider sees before accepting: no receiver phone, gate, or codes. */
export interface AvailableDelivery {
  id: string;
  pickup_address: string;
  dropoff_address: string;
  package_type: string;
  quantity: number;
  fragile: boolean;
  vehicle_type: VehicleType;
  speed: string;
  scheduled_for: string | null;
  distance_km: number | null;
  duration_min: number | null;
  total_kobo: number;
  cod_amount_kobo: number;
  cash_to_collect_kobo: number;
  payment_status: PaymentStatus;
  who_pays: "sender" | "receiver";
  payment_method: string;
  receiver_first_name: string;
  requested_at: string;
  expires_at: string | null;
}

export interface CreateDeliveryInput {
  pickup_lat: number;
  pickup_lng: number;
  pickup_address: string;
  dropoff_lat: number;
  dropoff_lng: number;
  dropoff_address: string;
  vehicle_type: VehicleType;
  speed: "standard" | "scheduled";
  scheduled_for?: string;
  package_type: "document" | "small_parcel" | "pharmacy" | "box" | "other";
  quantity: number;
  fragile: boolean;
  receiver_name: string;
  receiver_phone: string;
  gate_instruction?: string;
  who_pays: "sender" | "receiver";
  payment_method: "card" | "transfer" | "cash_on_delivery";
  cod_amount_kobo?: number;
}

export type DeliveryErrorKind = "offline" | "server" | "unauthorized" | "conflict";

export class DeliveryApiError extends Error {
  kind: DeliveryErrorKind;
  status?: number;

  constructor(kind: DeliveryErrorKind, message: string, status?: number) {
    super(message);
    this.name = "DeliveryApiError";
    this.kind = kind;
    this.status = status;
  }
}

async function deliveryRequest<T>(
  path: string,
  options: Parameters<typeof apiRequest>[1] = {}
): Promise<T> {
  try {
    return await apiRequest<T>(path, options);
  } catch (error) {
    if (error instanceof AuthApiError) {
      throw new DeliveryApiError(
        error.status === 409 ? "conflict" : error.kind,
        error.message,
        error.status
      );
    }
    throw new DeliveryApiError(
      "offline",
      "We could not reach RouteFlow. Check your network and try again."
    );
  }
}

/**
 * Create a delivery. The caller generates one idempotency key per booking
 * attempt and reuses it on retries, so a lost response cannot double-book.
 */
export function createDelivery(
  input: CreateDeliveryInput,
  idempotencyKey: string
): Promise<Delivery> {
  return deliveryRequest<Delivery>("/v1/deliveries", {
    method: "POST",
    body: input,
    headers: { "Idempotency-Key": idempotencyKey },
    timeoutMs: 15000,
  });
}

export function getDelivery(id: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}`);
}

/** The signed-in customer/rider's active delivery, or null when none. */
export function getMyActiveDelivery(): Promise<Delivery | null> {
  return deliveryRequest<Delivery | null>("/v1/deliveries/mine/active");
}

export function listAvailableDeliveries(): Promise<AvailableDelivery[]> {
  return deliveryRequest<AvailableDelivery[]>("/v1/deliveries/available");
}

export function acceptDelivery(id: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/accept`, { method: "POST" });
}

export function arriveAtPickup(id: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/arrive`, { method: "POST" });
}

export function pickupDelivery(id: string, code: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/pickup`, {
    method: "POST",
    body: { code },
  });
}

export function startTransit(id: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/in-transit`, { method: "POST" });
}

export function completeDelivery(id: string, receiverCode: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/complete`, {
    method: "POST",
    body: { receiver_code: receiverCode },
  });
}

export function cancelDelivery(id: string, reason: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/cancel`, {
    method: "POST",
    body: { reason },
  });
}

export function failDelivery(id: string, reason: string): Promise<Delivery> {
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/fail`, {
    method: "POST",
    body: { reason },
  });
}

/** Map the booking form's item labels to the API package_type + fragile. */
export function packageForItem(item: string): {
  package_type: CreateDeliveryInput["package_type"];
  fragile: boolean;
} {
  switch (item) {
    case "Documents":
      return { package_type: "document", fragile: false };
    case "Pharmacy items":
      return { package_type: "pharmacy", fragile: false };
    case "Fragile item":
      return { package_type: "small_parcel", fragile: true };
    case "Electronics / gadgets":
      return { package_type: "box", fragile: true };
    case "Food items / groceries":
    case "Clothes / fashion":
    case "Small parcel":
      return { package_type: "small_parcel", fragile: false };
    default:
      return { package_type: "other", fragile: false };
  }
}

const PACKAGE_LABELS: Record<string, string> = {
  document: "Documents",
  small_parcel: "Small parcel",
  pharmacy: "Pharmacy items",
  box: "Box / electronics",
  other: "Parcel",
};

export function packageLabel(packageType: string): string {
  return PACKAGE_LABELS[packageType] ?? "Parcel";
}

/**
 * Downscale a camera photo before upload: weak networks and the 5 MB
 * server limit both matter. Falls back to the original file when the
 * browser cannot decode/resize it (the server still validates type
 * and size and rejects plainly).
 */
export async function preparePhotoForUpload(file: File): Promise<Blob> {
  const MAX_DIMENSION = 1600;
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX_DIMENSION / Math.max(bitmap.width, bitmap.height));
    if (scale === 1 && file.size <= 1024 * 1024) return file;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const context = canvas.getContext("2d");
    if (!context) return file;
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close();
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.82)
    );
    return blob ?? file;
  } catch {
    return file;
  }
}

/** Upload a parcel (customer), pickup, or proof (rider) photo. */
export async function uploadDeliveryPhoto(
  id: string,
  kind: DeliveryPhotoKind,
  file: File
): Promise<Delivery> {
  const prepared = await preparePhotoForUpload(file);
  const form = new FormData();
  form.append("kind", kind);
  form.append(
    "file",
    prepared,
    prepared.type === "image/png"
      ? "photo.png"
      : prepared.type === "image/webp"
        ? "photo.webp"
        : "photo.jpg"
  );
  return deliveryRequest<Delivery>(`/v1/deliveries/${id}/photos`, {
    method: "POST",
    body: form,
    timeoutMs: 60000,
  });
}

export interface LocationSendResult {
  accepted: boolean;
  throttled: boolean;
  delivery_id: string | null;
}

/** REST fallback for rider location when the WebSocket is down. */
export function sendCourierLocation(position: {
  lat: number;
  lng: number;
  heading?: number | null;
  accuracy?: number | null;
}): Promise<LocationSendResult> {
  return deliveryRequest<LocationSendResult>("/v1/couriers/location", {
    method: "POST",
    body: {
      lat: position.lat,
      lng: position.lng,
      ...(position.heading != null ? { heading: position.heading } : {}),
      ...(position.accuracy != null ? { accuracy: position.accuracy } : {}),
    },
    timeoutMs: 8000,
  });
}
