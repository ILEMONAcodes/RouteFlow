import {
  apiRequest,
  type CourierDocument,
  type CourierVehicle,
} from "@/lib/api/auth";
import type { Delivery } from "@/lib/api/deliveries";
import type { Payout } from "@/lib/api/payments";

/** Real admin API client. No mock fallback: errors surface plainly. */

export interface AdminOverview {
  deliveries_today: number;
  delivered_today: number;
  failed_today: number;
  active_by_status: Record<string, number>;
  unassigned_waiting: number;
  oldest_wait_minutes: number | null;
  online_couriers: number;
  pending_couriers: number;
  pending_documents: number;
  pending_payouts: number;
  pending_payouts_kobo: number;
  cod_owed_kobo: number;
  gmv_today_kobo: number;
  revenue_today_kobo: number;
  generated_at: string;
}

export interface AdminCourier {
  id: string;
  user_id: string;
  full_name: string;
  phone: string;
  status: string;
  license_number: string;
  license_expiry: string;
  rating: number;
  total_deliveries: number;
  is_online: boolean;
  wallet_balance_kobo: number;
  owed_kobo: number;
  documents_approved: number;
  documents_required: number;
  documents_pending: number;
  missing_documents: string[];
  vehicle_plate: string | null;
  vehicle_type: string | null;
  last_location_update: string | null;
  created_at: string;
}

export interface AdminCourierDetail extends AdminCourier {
  email: string | null;
  license_class: string;
  acceptance_rate: number;
  cancellation_rate: number;
  current_lat: number | null;
  current_lng: number | null;
  vehicles: CourierVehicle[];
  documents: CourierDocument[];
}

export interface AdminDeliveryListItem {
  id: string;
  status: string;
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  courier_id: string | null;
  courier_name: string | null;
  courier_phone: string | null;
  receiver_name: string;
  receiver_phone: string;
  pickup_address: string;
  dropoff_address: string;
  vehicle_type: string;
  package_type: string;
  total_kobo: number;
  price_final_kobo: number | null;
  payment_method: string;
  payment_status: string;
  who_pays: string;
  cod_amount_kobo: number;
  requested_at: string;
  scheduled_for: string | null;
  delivered_at: string | null;
}

export interface AdminDeliveryEvent {
  id: string;
  event_type: string;
  actor_role: string;
  actor_id: string;
  metadata: Record<string, unknown> | null;
  created_at: string;
}

export interface AdminDeliveryDetail extends Delivery {
  customer_id: string;
  customer_name: string;
  customer_phone: string;
  events: AdminDeliveryEvent[];
}

export interface PriceRule {
  id: string | null;
  vehicle_type: string;
  base_kobo: number;
  per_km_kobo: number;
  per_min_kobo: number;
  service_fee_kobo: number;
  minimum_kobo: number;
  rounding_increment_kobo: number;
  is_active: boolean;
  is_default: boolean;
}

export interface IncidentAlert {
  id: string;
  delivery_id: string | null;
  user_id: string;
  user_name: string;
  user_phone: string | null;
  user_role: string;
  status: string;
  lat: number;
  lng: number;
  address: string | null;
  notes: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface ManualRemittanceResult {
  courier_id: string;
  amount_kobo: number;
  reference: string;
  balance_kobo: number;
  owed_kobo: number;
}

function query(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function getAdminOverview(): Promise<AdminOverview> {
  return apiRequest<AdminOverview>("/v1/admin/overview");
}

export function listAdminCouriers(options: {
  status?: string;
  search?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<AdminCourier[]> {
  return apiRequest<AdminCourier[]>(`/v1/admin/couriers${query(options)}`);
}

export function getAdminCourier(id: string): Promise<AdminCourierDetail> {
  return apiRequest<AdminCourierDetail>(`/v1/admin/couriers/${id}`);
}

export function approveAdminCourier(id: string): Promise<AdminCourierDetail> {
  return apiRequest<AdminCourierDetail>(`/v1/admin/couriers/${id}/approve`, {
    method: "POST",
    body: {},
  });
}

export function rejectAdminCourier(
  id: string,
  reason: string
): Promise<AdminCourierDetail> {
  return apiRequest<AdminCourierDetail>(`/v1/admin/couriers/${id}/reject`, {
    method: "POST",
    body: { reason },
  });
}

export function suspendAdminCourier(
  id: string,
  reason: string
): Promise<AdminCourierDetail> {
  return apiRequest<AdminCourierDetail>(`/v1/admin/couriers/${id}/suspend`, {
    method: "POST",
    body: { reason },
  });
}

export function reinstateAdminCourier(
  id: string
): Promise<AdminCourierDetail> {
  return apiRequest<AdminCourierDetail>(
    `/v1/admin/couriers/${id}/reinstate`,
    { method: "POST", body: {} }
  );
}

export function reviewAdminDocument(
  documentId: string,
  action: "approve" | "reject",
  rejectionReason?: string
): Promise<CourierDocument> {
  return apiRequest<CourierDocument>(
    `/v1/admin/couriers/documents/${documentId}`,
    {
      method: "PUT",
      body: {
        action,
        ...(action === "reject"
          ? { rejection_reason: rejectionReason ?? "" }
          : {}),
      },
    }
  );
}

export function listAdminDeliveries(options: {
  status?: string;
  search?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<AdminDeliveryListItem[]> {
  return apiRequest<AdminDeliveryListItem[]>(
    `/v1/admin/deliveries${query(options)}`
  );
}

export function getAdminDelivery(id: string): Promise<AdminDeliveryDetail> {
  return apiRequest<AdminDeliveryDetail>(`/v1/admin/deliveries/${id}`);
}

export function cancelAdminDelivery(
  id: string,
  reason: string
): Promise<AdminDeliveryDetail> {
  return apiRequest<AdminDeliveryDetail>(`/v1/admin/deliveries/${id}/cancel`, {
    method: "POST",
    body: { reason },
  });
}

export function listAdminPayouts(status?: string): Promise<Payout[]> {
  return apiRequest<Payout[]>(`/v1/admin/payouts${query({ status })}`);
}

export function reviewAdminPayout(
  id: string,
  approve: boolean,
  note?: string
): Promise<Payout> {
  return apiRequest<Payout>(
    `/v1/admin/payouts/${id}/${approve ? "approve" : "reject"}`,
    { method: "POST", body: { note: note || null } }
  );
}

export function recordManualRemittance(input: {
  courierId?: string;
  courierPhone?: string;
  amountKobo: number;
  reference: string;
  note?: string;
}): Promise<ManualRemittanceResult> {
  return apiRequest<ManualRemittanceResult>("/v1/admin/remittances", {
    method: "POST",
    body: {
      ...(input.courierId ? { courier_id: input.courierId } : {}),
      ...(input.courierPhone ? { courier_phone: input.courierPhone } : {}),
      amount_kobo: input.amountKobo,
      reference: input.reference,
      note: input.note || null,
    },
  });
}

export function listAdminIncidents(status?: string): Promise<IncidentAlert[]> {
  return apiRequest<IncidentAlert[]>(`/v1/admin/incidents${query({ status })}`);
}

export function listAdminPriceRules(): Promise<PriceRule[]> {
  return apiRequest<PriceRule[]>("/v1/admin/price-rules");
}

export function updateAdminPriceRule(
  vehicleType: string,
  values: {
    base_kobo: number;
    per_km_kobo: number;
    per_min_kobo: number;
    service_fee_kobo: number;
    minimum_kobo: number;
    rounding_increment_kobo: number;
    is_active: boolean;
  }
): Promise<PriceRule> {
  return apiRequest<PriceRule>(`/v1/admin/price-rules/${vehicleType}`, {
    method: "PUT",
    body: values,
  });
}


export interface AdminPayment {
  id: string;
  delivery_id: string | null;
  user_id: string | null;
  customer_name: string | null;
  customer_phone: string | null;
  purpose: string;
  provider: string;
  method: string | null;
  status: string;
  amount_kobo: number;
  reference: string;
  refund_reference: string | null;
  failure_reason: string | null;
  created_at: string;
  paid_at: string | null;
  refunded_at: string | null;
}

export function listAdminPayments(status?: string): Promise<AdminPayment[]> {
  return apiRequest<AdminPayment[]>(`/v1/admin/payments${query({ status })}`);
}

export function retryAdminRefund(id: string): Promise<AdminPayment> {
  return apiRequest<AdminPayment>(`/v1/admin/payments/${id}/retry-refund`, {
    method: "POST",
    body: {},
  });
}
