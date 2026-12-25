import type { VehicleType } from "@/lib/mock/dispatch";

export type QuoteSpeed = "standard" | "express" | "scheduled";

export interface QuotePoint {
  lat: number;
  lng: number;
}

export interface QuoteRequestInput {
  pickup: QuotePoint;
  dropoff: QuotePoint;
  vehicle: VehicleType;
  speed: QuoteSpeed;
}

/** Mirrors POST /v1/pricing/quotes. All money is integer kobo. */
export interface QuoteResponse {
  distance_km: number;
  duration_min: number;
  vehicle_type: VehicleType;
  speed: QuoteSpeed;
  selected_price_kobo: number;
  prices: Record<VehicleType, number>;
  base_kobo: number;
  distance_kobo: number;
  time_kobo: number;
  minimum_adjustment_kobo: number;
  service_fee_kobo: number;
  rounding_adjustment_kobo: number;
}

export type QuoteErrorKind = "outside-fct" | "offline" | "rate-limited" | "server";

export class QuoteApiError extends Error {
  kind: QuoteErrorKind;
  status?: number;

  constructor(kind: QuoteErrorKind, message: string, status?: number) {
    super(message);
    this.name = "QuoteApiError";
    this.kind = kind;
    this.status = status;
  }
}

export const OUTSIDE_FCT_MESSAGE = "We only operate within Abuja (FCT).";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TIMEOUT_MS = 4000;

function serverMessage(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const record = body as Record<string, unknown>;
  if (typeof record.detail === "string") return record.detail;
  if (typeof record.message === "string") return record.message;
  const detail = record.detail;
  if (detail && typeof detail === "object") {
    const nested = detail as Record<string, unknown>;
    if (typeof nested.message === "string") return nested.message;
  }
  return null;
}

function isQuoteResponse(body: unknown): body is QuoteResponse {
  if (!body || typeof body !== "object") return false;
  const record = body as Record<string, unknown>;
  const prices = record.prices as Record<string, unknown> | undefined;
  return (
    typeof record.distance_km === "number" &&
    typeof record.duration_min === "number" &&
    typeof record.selected_price_kobo === "number" &&
    typeof record.base_kobo === "number" &&
    typeof record.distance_kobo === "number" &&
    typeof record.service_fee_kobo === "number" &&
    !!prices &&
    typeof prices.bike === "number" &&
    typeof prices.car === "number" &&
    typeof prices.van === "number"
  );
}

export async function fetchQuote(
  input: QuoteRequestInput,
  signal?: AbortSignal
): Promise<QuoteResponse> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), TIMEOUT_MS);
  const onOuterAbort = () => controller.abort();
  signal?.addEventListener("abort", onOuterAbort);

  let response: Response;
  try {
    response = await fetch(`${API_URL.replace(/\/$/, "")}/v1/pricing/quotes`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pickup_lat: input.pickup.lat,
        pickup_lng: input.pickup.lng,
        dropoff_lat: input.dropoff.lat,
        dropoff_lng: input.dropoff.lng,
        vehicle_type: input.vehicle,
        speed: input.speed,
      }),
      signal: controller.signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new QuoteApiError("offline", "Live pricing is offline right now.");
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", onOuterAbort);
  }

  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    const message = serverMessage(body) ?? "We could not get a live price. Please try again.";
    const kind: QuoteErrorKind =
      message === OUTSIDE_FCT_MESSAGE
        ? "outside-fct"
        : response.status === 429
          ? "rate-limited"
          : "server";
    throw new QuoteApiError(kind, message, response.status);
  }

  if (!isQuoteResponse(body)) {
    throw new QuoteApiError("server", "We could not get a live price. Please try again.");
  }
  return {
    ...body,
    time_kobo: body.time_kobo ?? 0,
    minimum_adjustment_kobo: body.minimum_adjustment_kobo ?? 0,
    rounding_adjustment_kobo: body.rounding_adjustment_kobo ?? 0,
  };
}
