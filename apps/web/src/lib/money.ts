export function formatKobo(kobo: number | null | undefined, options?: { showSign?: boolean; compact?: boolean }): string {
  if (kobo === null || kobo === undefined) return "₦0";
  const naira = kobo / 100;
  const sign = options?.showSign && kobo > 0 ? "+" : "";
  if (options?.compact && naira >= 1000) {
    return `${sign}₦${(naira / 1000).toFixed(1)}K`;
  }
  return `${sign}₦${naira.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

export function parseNaira(nairaString: string): number {
  const cleaned = nairaString.replace(/[₦,\s]/g, "");
  const naira = parseFloat(cleaned);
  return Math.round(naira * 100);
}

export function calculateFareBreakdown(
  baseKobo: number,
  perKmKobo: number,
  perMinKobo: number,
  bookingFeeKobo: number,
  distanceKm: number,
  durationMin: number,
  minimumKobo: number,
  roundingIncrementKobo: number
): { subtotal: number; bookingFee: number; total: number; roundedTotal: number } {
  const distanceFare = Math.round(perKmKobo * distanceKm);
  const timeFare = perMinKobo * durationMin;
  const subtotal = baseKobo + distanceFare + timeFare;
  const fare = Math.max(subtotal, minimumKobo);
  const withBookingFee = fare + bookingFeeKobo;
  const rounded = Math.round(withBookingFee / roundingIncrementKobo) * roundingIncrementKobo;
  return {
    subtotal,
    bookingFee: bookingFeeKobo,
    total: withBookingFee,
    roundedTotal: rounded,
  };
}