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

export function calculatePriceBreakdown(
  baseKobo: number,
  perKmKobo: number,
  perMinKobo: number,
  serviceFeeKobo: number,
  distanceKm: number,
  durationMin: number,
  minimumKobo: number,
  roundingIncrementKobo: number
): { subtotal: number; serviceFee: number; total: number; roundedTotal: number } {
  const distancePrice = Math.round(perKmKobo * distanceKm);
  const timePrice = perMinKobo * durationMin;
  const subtotal = baseKobo + distancePrice + timePrice;
  const price = Math.max(subtotal, minimumKobo);
  const withServiceFee = price + serviceFeeKobo;
  const rounded = Math.round(withServiceFee / roundingIncrementKobo) * roundingIncrementKobo;
  return {
    subtotal,
    serviceFee: serviceFeeKobo,
    total: withServiceFee,
    roundedTotal: rounded,
  };
}