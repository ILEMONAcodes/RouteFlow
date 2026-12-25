import { apiRequest, AuthApiError } from "@/lib/api/auth";

/**
 * Payments + wallet client.
 *
 * Money is integer kobo from the server; the UI never re-derives totals,
 * commission, or balances. Card/transfer checkout happens on Paystack's
 * hosted page — RouteFlow never sees card details.
 */

export type PaymentStatus =
  | "unpaid"
  | "processing"
  | "paid"
  | "refund_pending"
  | "refunded"
  | "failed"
  | "cod_due"
  | "cod_settled";

export interface PaymentInitializeResult {
  authorization_url: string;
  reference: string;
  access_code: string;
  amount_kobo: number;
  status: string;
}

export interface PaymentVerifyResult {
  id: string;
  delivery_id: string | null;
  purpose: "delivery" | "remittance";
  status: string;
  payment_status: PaymentStatus;
  amount_kobo: number;
  commission_kobo: number;
  net_to_courier_kobo: number;
  reference: string;
  paid_at: string | null;
}

export interface WalletEntry {
  id: string;
  entry_type: string;
  label: string;
  amount_kobo: number;
  balance_after_kobo: number;
  reference: string;
  description: string;
  delivery_id: string | null;
  created_at: string;
}

export interface WalletPayment {
  id: string;
  delivery_id: string | null;
  purpose: string;
  method: string;
  status: string;
  payment_status: PaymentStatus;
  amount_kobo: number;
  reference: string;
  created_at: string;
}

export interface Wallet {
  balance_kobo: number;
  owed_kobo: number;
  withdrawable_kobo: number;
  debt_limit_kobo: number;
  can_work: boolean;
  entries: WalletEntry[];
  payments: WalletPayment[];
}

export interface Payout {
  id: string;
  courier_id: string;
  courier_name?: string | null;
  courier_phone?: string | null;
  amount_kobo: number;
  bank_name: string;
  account_number: string;
  account_name: string;
  status: "pending" | "paid" | "rejected" | string;
  reference: string;
  admin_note: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface CourierEarnings {
  today_kobo: number;
  this_week_kobo: number;
  this_month_kobo: number;
  pending_payout_kobo: number;
  debt_kobo: number;
}

export class PaymentApiError extends Error {
  status?: number;
  kind: "offline" | "server" | "unauthorized" | "not-ready";

  constructor(
    kind: PaymentApiError["kind"],
    message: string,
    status?: number
  ) {
    super(message);
    this.name = "PaymentApiError";
    this.kind = kind;
    this.status = status;
  }
}

async function paymentRequest<T>(
  path: string,
  options: Parameters<typeof apiRequest>[1] = {}
): Promise<T> {
  try {
    return await apiRequest<T>(path, options);
  } catch (error) {
    if (error instanceof AuthApiError) {
      throw new PaymentApiError(
        error.status === 503
          ? "not-ready"
          : error.kind === "offline"
            ? "offline"
            : error.kind === "unauthorized"
              ? "unauthorized"
              : "server",
        error.message,
        error.status
      );
    }
    throw new PaymentApiError(
      "offline",
      "We could not reach RouteFlow. Check your network and try again."
    );
  }
}

function newIdempotencyKey(prefix: string): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * Start Paystack checkout for a card/transfer delivery. Replaying while
 * an attempt is processing returns the same checkout from the server.
 */
export function initializeDeliveryPayment(input: {
  deliveryId: string;
  email?: string;
}): Promise<PaymentInitializeResult> {
  return paymentRequest<PaymentInitializeResult>("/v1/payments/initialize", {
    method: "POST",
    body: {
      delivery_id: input.deliveryId,
      ...(input.email ? { email: input.email } : {}),
    },
    headers: { "Idempotency-Key": newIdempotencyKey("payment") },
    timeoutMs: 30000,
  });
}

/** Start Paystack checkout to remit COD cash owed. Omit amount for all. */
export function initializeRemittance(input: {
  amountKobo?: number;
  email?: string;
}): Promise<PaymentInitializeResult> {
  return paymentRequest<PaymentInitializeResult>(
    "/v1/payments/remittance/initialize",
    {
      method: "POST",
      body: {
        ...(input.amountKobo ? { amount_kobo: input.amountKobo } : {}),
        ...(input.email ? { email: input.email } : {}),
      },
      headers: { "Idempotency-Key": newIdempotencyKey("remittance") },
      timeoutMs: 30000,
    }
  );
}

/** Server-side confirmation after returning from Paystack checkout. */
export function verifyPayment(reference: string): Promise<PaymentVerifyResult> {
  return paymentRequest<PaymentVerifyResult>(
    `/v1/payments/verify/${encodeURIComponent(reference)}`,
    { timeoutMs: 30000 }
  );
}

export function getWallet(limit = 50): Promise<Wallet> {
  return paymentRequest<Wallet>(`/v1/payments/wallet?limit=${limit}`);
}

export function getCourierEarnings(): Promise<CourierEarnings> {
  return paymentRequest<CourierEarnings>("/v1/couriers/earnings");
}

export function requestPayout(input: {
  amountKobo: number;
  bankName: string;
  accountNumber: string;
  accountName: string;
}): Promise<Payout> {
  return paymentRequest<Payout>("/v1/payments/payouts", {
    method: "POST",
    body: {
      amount_kobo: input.amountKobo,
      bank_name: input.bankName,
      account_number: input.accountNumber,
      account_name: input.accountName,
    },
    headers: { "Idempotency-Key": newIdempotencyKey("payout") },
  });
}

export function listMyPayouts(): Promise<Payout[]> {
  return paymentRequest<Payout[]>("/v1/payments/payouts");
}

/** Plain label for a delivery payment state. */
export function paymentStatusLabel(status: PaymentStatus | string): string {
  switch (status) {
    case "paid":
      return "Paid";
    case "processing":
      return "Payment processing";
    case "unpaid":
      return "Not paid yet";
    case "failed":
      return "Payment not completed";
    case "refund_pending":
      return "Refund is being processed";
    case "refunded":
      return "Refunded";
    case "cod_due":
      return "Cash on delivery";
    case "cod_settled":
      return "Cash collected";
    default:
      return status.replaceAll("_", " ");
  }
}
