import type { VehicleType } from "@/lib/mock/dispatch";

export type AuthRole = "customer" | "courier";
/** Admin sign-in is existing-admin only; never self-registration. */
export type SignInRole = AuthRole | "admin";

export interface AuthUser {
  id: string;
  phone: string;
  email: string | null;
  full_name: string;
  role: SignInRole;
  is_verified: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user_id: string;
  role: string;
  is_new_user: boolean;
}

export interface CourierVehicle {
  id: string;
  plate_number: string;
  make: string;
  model: string;
  year: number;
  color: string;
  vehicle_type: VehicleType;
  is_active: boolean;
}

export interface CourierDocument {
  id: string;
  courier_id: string;
  document_type: string;
  status: "pending" | "approved" | "rejected" | "expired" | string;
  /** Signed S3 URL or authenticated /v1/files path; never a raw path. */
  file_url: string | null;
  expiry_date: string | null;
  rejection_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface CourierProfile {
  id: string;
  user_id: string;
  status: "pending" | "approved" | "rejected" | "suspended" | string;
  license_number: string;
  license_expiry: string;
  license_class: string;
  rating: number;
  total_deliveries: number;
  acceptance_rate: number;
  cancellation_rate: number;
  is_online: boolean;
  current_lat: number | null;
  current_lng: number | null;
  last_location_update: string | null;
  vehicles: CourierVehicle[];
  documents: CourierDocument[];
}

export interface CourierOnboardingInput {
  full_name: string;
  license_number: string;
  license_expiry: string;
  license_class: string;
  vehicle: {
    plate_number: string;
    make: string;
    model: string;
    year: number;
    color: string;
    vehicle_type: VehicleType;
  };
}

export type AuthErrorKind = "offline" | "server" | "unauthorized";

export class AuthApiError extends Error {
  kind: AuthErrorKind;
  status?: number;

  constructor(kind: AuthErrorKind, message: string, status?: number) {
    super(message);
    this.name = "AuthApiError";
    this.kind = kind;
    this.status = status;
  }
}

// Bare API origin, no /v1 suffix: every call site appends /v1/... paths.
// `||` (not `??`) so a blank value baked at build time — e.g. left empty
// in a hosting dashboard — falls back instead of calling relative URLs.
export const API_BASE_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const API_URL = API_BASE_URL;

// Access token lives in memory only. The refresh token is an httpOnly
// cookie the browser sends automatically; nothing auth-related is stored
// in localStorage.
let accessToken: string | null = null;

export function hasAccessToken(): boolean {
  return accessToken !== null;
}

/** Current in-memory access token, for the WebSocket auth message. */
export function getAccessToken(): string | null {
  return accessToken;
}

/** Access token, silently refreshing from the cookie when needed. */
export async function ensureAccessToken(): Promise<string | null> {
  if (accessToken) return accessToken;
  const refreshed = await refreshSession().catch(() => null);
  return refreshed ? accessToken : null;
}

function clearAccessToken(): void {
  accessToken = null;
}

const OFFLINE_MESSAGE =
  "We could not reach RouteFlow. Check your network and try again.";

function serverMessage(body: unknown): string | null {
  if (!body || typeof body !== "object") return null;
  const record = body as Record<string, unknown>;
  if (typeof record.detail === "string") return record.detail;
  if (typeof record.message === "string") return record.message;
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const first = record.detail[0] as Record<string, unknown>;
    if (typeof first?.msg === "string") {
      return first.msg.replace(/^Value error,\s*/, "");
    }
  }
  return null;
}

export interface ApiRequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  timeoutMs?: number;
  /** Retry once after a silent refresh when the access token expired. */
  retryOn401?: boolean;
}

/**
 * Shared authenticated request helper for API clients (auth, deliveries).
 * Attaches the in-memory access token, sends the refresh cookie, and
 * retries once after a silent refresh when the access token expired.
 */
export async function apiRequest<T>(path: string, options: ApiRequestOptions = {}): Promise<T> {
  const { method = "GET", body, headers, timeoutMs = 8000, retryOn401 = true } = options;
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  const isFormData = typeof FormData !== "undefined" && body instanceof FormData;
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      credentials: "include",
      headers: {
        // FormData sets its own multipart Content-Type with boundary.
        ...(body !== undefined && !isFormData
          ? { "Content-Type": "application/json" }
          : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...headers,
      },
      body: body === undefined ? undefined : isFormData ? body : JSON.stringify(body),
      signal: controller.signal,
    });
  } catch {
    throw new AuthApiError("offline", OFFLINE_MESSAGE);
  } finally {
    clearTimeout(timeout);
  }

  if (response.status === 401 && retryOn401 && accessToken) {
    const refreshed = await refreshSession().catch(() => null);
    if (refreshed) {
      return apiRequest<T>(path, { ...options, retryOn401: false });
    }
  }

  const parsed: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      serverMessage(parsed) ?? "Something went wrong. Please try again.";
    throw new AuthApiError(
      response.status === 401 ? "unauthorized" : "server",
      message,
      response.status
    );
  }
  return parsed as T;
}

/**
 * Fetch a private file (local-storage photo or rider document) with
 * auth. S3 files arrive as presigned https URLs and do not need this.
 */
export async function fetchAuthenticatedBlob(path: string): Promise<Blob> {
  const attempt = async (): Promise<Response> =>
    fetch(`${API_URL}${path}`, {
      credentials: "include",
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
    });
  let response: Response;
  try {
    response = await attempt();
    if (response.status === 401 && accessToken) {
      const refreshed = await refreshSession().catch(() => null);
      if (refreshed) response = await attempt();
    }
  } catch {
    throw new AuthApiError("offline", OFFLINE_MESSAGE);
  }
  if (!response.ok) {
    throw new AuthApiError(
      response.status === 401 ? "unauthorized" : "server",
      "That file could not be loaded.",
      response.status
    );
  }
  return response.blob();
}

export async function requestOtp(phone: string, role: SignInRole): Promise<void> {
  // SMS sending can be slow; give it longer than a normal request.
  await apiRequest("/v1/auth/otp/request", {
    method: "POST",
    body: { phone, role },
    timeoutMs: 20000,
    retryOn401: false,
  });
}

export async function verifyOtp(
  phone: string,
  code: string,
  role: SignInRole
): Promise<TokenResponse> {
  const tokens = await apiRequest<TokenResponse>("/v1/auth/otp/verify", {
    method: "POST",
    body: { phone, code, role },
    retryOn401: false,
  });
  accessToken = tokens.access_token;
  return tokens;
}

/** Restore a session from the refresh cookie. Null means signed out. */
export async function refreshSession(): Promise<TokenResponse | null> {
  try {
    const tokens = await apiRequest<TokenResponse>("/v1/auth/refresh", {
      method: "POST",
      retryOn401: false,
    });
    accessToken = tokens.access_token;
    return tokens;
  } catch (error) {
    clearAccessToken();
    if (error instanceof AuthApiError && error.kind === "unauthorized") {
      return null;
    }
    throw error;
  }
}

export async function logout(): Promise<void> {
  try {
    await apiRequest("/v1/auth/logout", { method: "POST", retryOn401: false });
  } catch {
    // Signing out locally must work even when the API is unreachable.
  } finally {
    clearAccessToken();
  }
}

export function getMe(): Promise<AuthUser> {
  return apiRequest<AuthUser>("/v1/auth/me");
}

export function updateCustomerProfile(
  fullName: string,
  email?: string
): Promise<AuthUser> {
  return apiRequest<AuthUser>("/v1/customers/me", {
    method: "PUT",
    body: { full_name: fullName, ...(email ? { email } : {}) },
  });
}

/** Null when the rider has not completed onboarding yet. */
export async function getCourierProfile(): Promise<CourierProfile | null> {
  try {
    return await apiRequest<CourierProfile>("/v1/couriers/me");
  } catch (error) {
    if (error instanceof AuthApiError && error.status === 404) return null;
    throw error;
  }
}

export function onboardCourier(
  input: CourierOnboardingInput
): Promise<CourierProfile> {
  return apiRequest<CourierProfile>("/v1/couriers/onboard", {
    method: "POST",
    body: input,
  });
}

export function setCourierAvailability(
  isOnline: boolean,
  position?: { lat: number; lng: number }
): Promise<CourierProfile> {
  return apiRequest<CourierProfile>("/v1/couriers/availability", {
    method: "PUT",
    body: {
      is_online: isOnline,
      ...(position ? { lat: position.lat, lng: position.lng } : {}),
    },
  });
}

/** Mirror of the backend rule; returns +234... or null when invalid. */
export function normalizeNigerianPhone(raw: string): string | null {
  const cleaned = raw.replace(/[\s\-()]/g, "");
  const national = "[789][01]\\d{8}";
  const match =
    cleaned.match(new RegExp(`^\\+234(${national})$`)) ??
    cleaned.match(new RegExp(`^234(${national})$`)) ??
    cleaned.match(new RegExp(`^0(${national})$`));
  return match ? `+234${match[1]}` : null;
}

/** +2348035550142 -> 0803 555 0142 for display. */
export function formatNigerianPhone(phone: string): string {
  const match = phone.match(/^\+234(\d{3})(\d{3})(\d{4})$/);
  return match ? `0${match[1]} ${match[2]} ${match[3]}` : phone;
}

export function listCourierDocuments(): Promise<CourierDocument[]> {
  return apiRequest<CourierDocument[]>("/v1/couriers/me/documents");
}

/** Upload/replace one rider document (multipart; server validates). */
export function uploadCourierDocument(
  documentType: string,
  expiryDate: string | null,
  file: Blob,
  filename: string
): Promise<CourierDocument> {
  const form = new FormData();
  form.append("document_type", documentType);
  if (expiryDate) form.append("expiry_date", expiryDate);
  form.append("file", file, filename);
  return apiRequest<CourierDocument>("/v1/couriers/documents", {
    method: "POST",
    body: form,
    timeoutMs: 60000,
  });
}
