"use client";

import { useEffect, useState } from "react";
import {
  VEHICLES,
  quoteFor,
  resolveArea,
  type Quote,
  type VehicleType,
} from "@/lib/mock/dispatch";
import {
  OUTSIDE_FCT_MESSAGE,
  QuoteApiError,
  fetchQuote,
  type QuoteResponse,
  type QuoteSpeed,
} from "./quotes";

export type QuoteStatus =
  | "example"
  | "updating"
  | "live"
  | "offline"
  | "rate-limited"
  | "unknown-area"
  | "outside-fct";

export interface LiveQuote {
  quote: Quote;
  vehiclePrices: Record<VehicleType, number>;
  source: "live" | "example";
  status: QuoteStatus;
  isUpdating: boolean;
  isOutsideFct: boolean;
  /** Plain note to show near the price when it is not a live price. */
  note: string | null;
}

interface UseLiveQuoteInput {
  pickup: string;
  dropoff: string;
  vehicle: VehicleType;
  speed: QuoteSpeed;
  enabled?: boolean;
}

function localQuote(pickup: string, dropoff: string, vehicle: VehicleType): Quote {
  return quoteFor(pickup || "Wuse", dropoff || "Gwarimpa", vehicle);
}

function localVehiclePrices(
  pickup: string,
  dropoff: string
): Record<VehicleType, number> {
  return Object.fromEntries(
    VEHICLES.map((v) => [v.id, localQuote(pickup, dropoff, v.id).totalKobo])
  ) as Record<VehicleType, number>;
}

function toQuote(response: QuoteResponse): Quote {
  return {
    distanceKm: response.distance_km,
    etaMins: [response.duration_min, response.duration_min + 9],
    baseKobo: response.base_kobo,
    distanceKobo: response.distance_kobo,
    timeKobo: response.time_kobo,
    minimumAdjustmentKobo: response.minimum_adjustment_kobo,
    serviceKobo: response.service_fee_kobo,
    roundingAdjustmentKobo: response.rounding_adjustment_kobo,
    totalKobo: response.selected_price_kobo,
  };
}

/**
 * Live quote from the API, debounced, with the prototype quote as the
 * instant placeholder and offline fallback. The previous quote stays on
 * screen while a new one loads so prices do not flicker.
 */
export function useLiveQuote({
  pickup,
  dropoff,
  vehicle,
  speed,
  enabled = true,
}: UseLiveQuoteInput): LiveQuote {
  const [quote, setQuote] = useState<Quote>(() => localQuote(pickup, dropoff, vehicle));
  const [vehiclePrices, setVehiclePrices] = useState<Record<VehicleType, number>>(() =>
    localVehiclePrices(pickup, dropoff)
  );
  const [source, setSource] = useState<"live" | "example">("example");
  const [status, setStatus] = useState<QuoteStatus>("example");
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled) return;

    const pickupArea = resolveArea(pickup);
    const dropoffArea = resolveArea(dropoff);

    if (!pickup.trim() || !dropoff.trim()) {
      setQuote(localQuote(pickup, dropoff, vehicle));
      setVehiclePrices(localVehiclePrices(pickup, dropoff));
      setSource("example");
      setStatus("example");
      setNote(null);
      return;
    }

    if (!pickupArea || !dropoffArea) {
      setQuote(localQuote(pickup, dropoff, vehicle));
      setVehiclePrices(localVehiclePrices(pickup, dropoff));
      setSource("example");
      setStatus("unknown-area");
      setNote("Example price — add a known Abuja area or landmark for a live price.");
      return;
    }

    setStatus("updating");
    const controller = new AbortController();
    const timer = setTimeout(() => {
      fetchQuote(
        { pickup: pickupArea, dropoff: dropoffArea, vehicle, speed },
        controller.signal
      )
        .then((response) => {
          setQuote(toQuote(response));
          setVehiclePrices(response.prices);
          setSource("live");
          setStatus("live");
          setNote(null);
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          if (error instanceof QuoteApiError && error.kind === "outside-fct") {
            setStatus("outside-fct");
            setNote(OUTSIDE_FCT_MESSAGE);
            return;
          }
          if (error instanceof QuoteApiError && error.kind === "rate-limited") {
            // Show the server's plain wait message instead of pretending
            // pricing is offline; the example price stays labelled.
            setQuote(localQuote(pickup, dropoff, vehicle));
            setVehiclePrices(localVehiclePrices(pickup, dropoff));
            setSource("example");
            setStatus("rate-limited");
            setNote(`Example price — ${error.message}`);
            return;
          }
          setQuote(localQuote(pickup, dropoff, vehicle));
          setVehiclePrices(localVehiclePrices(pickup, dropoff));
          setSource("example");
          setStatus("offline");
          setNote("Example price — live pricing is offline right now.");
        });
    }, 400);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [pickup, dropoff, vehicle, speed, enabled]);

  return {
    quote,
    vehiclePrices,
    source,
    status,
    isUpdating: status === "updating",
    isOutsideFct: status === "outside-fct",
    note,
  };
}
