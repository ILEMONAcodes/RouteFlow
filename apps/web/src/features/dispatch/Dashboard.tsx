"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowClockwise,
  Bank,
  Check,
  Clock,
  House,
  MagnifyingGlass,
  MapPin,
  Motorcycle,
  Package,
  Phone,
  Receipt,
  ShieldCheck,
  SignOut,
  Tag,
  Wallet,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { Logo } from "@/components/Logo";
import { formatKobo } from "@/lib/money";
import {
  fetchAuthenticatedBlob,
  formatNigerianPhone,
  getMe,
  logout,
  normalizeNigerianPhone,
  refreshSession,
  requestOtp,
  verifyOtp,
  type AuthUser,
  type CourierDocument,
} from "@/lib/api/auth";
import {
  approveAdminCourier,
  cancelAdminDelivery,
  getAdminCourier,
  getAdminDelivery,
  getAdminOverview,
  listAdminCouriers,
  listAdminDeliveries,
  listAdminIncidents,
  listAdminPayments,
  listAdminPayouts,
  listAdminPriceRules,
  recordManualRemittance,
  reinstateAdminCourier,
  rejectAdminCourier,
  reviewAdminDocument,
  retryAdminRefund,
  reviewAdminPayout,
  suspendAdminCourier,
  updateAdminPriceRule,
  type AdminCourier,
  type AdminCourierDetail,
  type AdminDeliveryDetail,
  type AdminDeliveryListItem,
  type AdminOverview,
  type AdminPayment,
  type IncidentAlert,
  type PriceRule,
} from "@/lib/api/admin";
import { paymentStatusLabel, type Payout } from "@/lib/api/payments";
import { packageLabel } from "@/lib/api/deliveries";

type View = "overview" | "deliveries" | "riders" | "money" | "prices" | "incidents";

const NAV: { id: View; label: string; icon: typeof House }[] = [
  { id: "overview", label: "Overview", icon: House },
  { id: "deliveries", label: "Deliveries", icon: Package },
  { id: "riders", label: "Riders", icon: Motorcycle },
  { id: "money", label: "Money", icon: Wallet },
  { id: "prices", label: "Price rules", icon: Tag },
  { id: "incidents", label: "Incidents", icon: WarningCircle },
];

const DELIVERY_STATUSES = [
  "",
  "requested",
  "assigned",
  "picked_up",
  "in_transit",
  "delivered",
  "cancelled",
  "expired",
  "failed",
];

const DOCUMENT_LABELS: Record<string, string> = {
  operating_permit: "Operating permit",
  courier_id: "Courier ID",
  riding_license: "Riding licence",
  vehicle_insurance: "Vehicle insurance",
  vehicle_inspection: "Vehicle inspection",
  profile_photo: "Profile photo",
  vehicle_photo: "Vehicle photo",
  other: "Other document",
};

function errorText(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Something went wrong. Please try again.";
}

function statusLabel(status: string): string {
  const labels: Record<string, string> = {
    requested: "Waiting for rider",
    assigned: "Rider assigned",
    picked_up: "Picked up",
    in_transit: "On the way",
    delivered: "Delivered",
    cancelled: "Cancelled",
    expired: "Expired",
    failed: "Failed",
    pending: "Pending",
    approved: "Approved",
    rejected: "Rejected",
    suspended: "Suspended",
    paid: "Paid",
    active: "Active",
    resolved: "Resolved",
  };
  return labels[status] ?? status.replaceAll("_", " ");
}

function statusStyle(status: string): string {
  if (["delivered", "approved", "paid", "resolved"].includes(status))
    return "bg-teal-mint text-teal-deep";
  if (["failed", "rejected", "suspended", "expired"].includes(status))
    return "bg-red-50 text-danger-light";
  if (["requested", "pending", "active"].includes(status))
    return "bg-cream text-cream-text";
  if (["assigned", "picked_up", "in_transit"].includes(status))
    return "bg-teal-soft text-teal-deep";
  return "bg-teal-input text-muted-light";
}

function StatusPill({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center rounded-full px-2.5 py-1 text-xs font-bold ${statusStyle(status)}`}
    >
      {statusLabel(status)}
    </span>
  );
}

function shortId(id: string): string {
  return id.slice(0, 8).toUpperCase();
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-NG", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });
}

function ageLabel(value: string): string {
  const minutes = Math.max(
    0,
    Math.floor((Date.now() - new Date(value).getTime()) / 60000)
  );
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  return `${Math.floor(hours / 24)} days ago`;
}

/** Exact naira string -> kobo, without float rounding surprises. */
function parseNairaToKobo(value: string): number | null {
  const cleaned = value.replace(/[₦,\s]/g, "");
  const match = cleaned.match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}

function koboToNairaInput(kobo: number): string {
  return (kobo / 100).toFixed(2).replace(/\.00$/, "");
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-3xl bg-white p-8 text-center shadow-card">
      <Package size={40} className="mx-auto text-teal" aria-hidden />
      <p className="mt-3 font-bold">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-sm leading-relaxed text-muted-light">
        {body}
      </p>
    </div>
  );
}

function ErrorNote({ message }: { message: string }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text"
    >
      <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
      {message}
    </p>
  );
}

/** View a private document/photo: signed URL directly, local file via
 * authenticated blob fetch. Images preview inline; PDFs open in a frame. */
function PrivateFileView({
  url,
  label,
}: {
  url: string | null;
  label: string;
}) {
  const [open, setOpen] = useState(false);
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [isPdf, setIsPdf] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    return () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [objectUrl]);

  if (!url) {
    return <span className="text-xs font-semibold text-muted-light">No file</span>;
  }

  const show = async () => {
    setError("");
    if (/^https?:\/\//.test(url)) {
      setIsPdf(url.toLowerCase().includes(".pdf"));
      setObjectUrl(url);
      setOpen(true);
      return;
    }
    setBusy(true);
    try {
      const blob = await fetchAuthenticatedBlob(url);
      setIsPdf(blob.type === "application/pdf" || url.endsWith(".pdf"));
      setObjectUrl(URL.createObjectURL(blob));
      setOpen(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        type="button"
        disabled={busy}
        onClick={() => void show()}
        className="min-h-[44px] rounded-full bg-teal-input px-4 text-sm font-bold text-teal-deep transition hover:bg-teal-mint active:scale-95 disabled:opacity-50"
      >
        {busy ? "Opening…" : "View"}
      </button>
      {error && <span className="text-xs font-semibold text-danger-light">{error}</span>}
      {open && objectUrl && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={label}
          className="fixed inset-0 z-50 flex items-center justify-center bg-teal-deep/60 p-4"
        >
          <div className="flex max-h-[92dvh] w-full max-w-3xl flex-col overflow-hidden rounded-3xl bg-white shadow-phone">
            <div className="flex items-center justify-between gap-3 border-b border-teal-input px-5 py-4">
              <p className="font-bold">{label}</p>
              <button
                type="button"
                aria-label="Close preview"
                onClick={() => setOpen(false)}
                className="flex h-11 w-11 items-center justify-center rounded-full bg-teal-input transition hover:bg-teal-mint active:scale-95"
              >
                <X size={20} weight="bold" aria-hidden />
              </button>
            </div>
            <div className="overflow-auto bg-teal-soft p-4">
              {isPdf ? (
                <iframe title={label} src={objectUrl} className="h-[70dvh] w-full rounded-2xl bg-white" />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={objectUrl} alt={label} className="mx-auto max-h-[70dvh] rounded-2xl object-contain" />
              )}
            </div>
            <div className="border-t border-teal-input px-5 py-3 text-right">
              <a
                href={objectUrl}
                target="_blank"
                rel="noreferrer"
                className="text-sm font-bold text-teal underline underline-offset-2"
              >
                Open in a new tab
              </a>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function PrivatePhoto({ url, label }: { url: string | null; label: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    if (!url) return;
    if (/^https?:\/\//.test(url)) {
      setSrc(url);
      return;
    }
    fetchAuthenticatedBlob(url)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [url]);
  if (!url) return <p className="text-sm text-muted-light">No {label.toLowerCase()} yet.</p>;
  if (failed) return <p className="text-sm font-semibold text-danger-light">That photo could not be loaded.</p>;
  if (!src) return <p className="text-sm text-muted-light">Loading photo…</p>;
  return (
    <figure>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={label} className="max-h-56 w-full rounded-2xl object-cover" />
      <figcaption className="mt-1.5 text-xs font-semibold text-muted-light">{label}</figcaption>
    </figure>
  );
}

function AdminSignIn({
  nonAdminUser,
  onSignedIn,
  onSignOut,
}: {
  nonAdminUser: AuthUser | null;
  onSignedIn: (user: AuthUser) => void;
  onSignOut: () => void;
}) {
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [resendIn, setResendIn] = useState(0);

  useEffect(() => {
    if (resendIn <= 0) return;
    const id = setTimeout(() => setResendIn((value) => value - 1), 1000);
    return () => clearTimeout(id);
  }, [resendIn]);

  const normalized = normalizeNigerianPhone(phone);

  const sendCode = async () => {
    if (!normalized) {
      setError("Enter a valid Nigerian phone number, for example 0803 555 0142.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await requestOtp(normalized, "admin");
      setCode("");
      setResendIn(60);
      setStep("code");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submitCode = async () => {
    if (!normalized || code.length !== 6) {
      setError("Enter the 6-digit code.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await verifyOtp(normalized, code, "admin");
      onSignedIn(await getMe());
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-dvh items-center justify-center bg-teal-soft px-4 py-10">
      <section className="w-full max-w-md rounded-[32px] bg-white p-7 shadow-card">
        <Logo size={44} />
        <h1 className="mt-5 text-2xl font-bold tracking-tight">
          RouteFlow admin
        </h1>
        {nonAdminUser ? (
          <>
            <p className="mt-3 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold leading-relaxed text-cream-text">
              This dashboard is for RouteFlow admin accounts. You are signed
              in as {nonAdminUser.full_name || formatNigerianPhone(nonAdminUser.phone)}{" "}
              ({nonAdminUser.role === "courier" ? "rider" : nonAdminUser.role}).
            </p>
            <button type="button" className="btn-primary mt-5" onClick={onSignOut}>
              <SignOut size={20} weight="bold" aria-hidden /> Sign out
            </button>
            <Link
              href="/"
              className="mt-3 flex min-h-[48px] items-center justify-center text-sm font-bold text-teal"
            >
              Back to the customer app
            </Link>
          </>
        ) : step === "phone" ? (
          <>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              Sign in with the phone number on your admin account. Admin
              accounts are created by the operator — there is no sign-up here.
            </p>
            <div className="mt-6">
              <label className="label" htmlFor="admin-phone">
                Admin phone number
              </label>
              <input
                id="admin-phone"
                value={phone}
                onChange={(event) => setPhone(event.target.value)}
                inputMode="tel"
                autoComplete="tel"
                placeholder="0803 555 0142"
                className="input-field tnum"
                onKeyDown={(event) => {
                  if (event.key === "Enter") void sendCode();
                }}
              />
            </div>
            {error && (
              <div className="mt-4">
                <ErrorNote message={error} />
              </div>
            )}
            <button
              type="button"
              className="btn-primary mt-5"
              disabled={busy}
              onClick={() => void sendCode()}
            >
              {busy ? "Sending…" : "Send code"}
            </button>
          </>
        ) : (
          <>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              If {formatNigerianPhone(normalized ?? phone)} belongs to a
              RouteFlow admin account, we sent it a 6-digit code. Enter it
              below. The code expires in 5 minutes.
            </p>
            <div className="mt-6">
              <label className="label" htmlFor="admin-code">
                6-digit code
              </label>
              <input
                id="admin-code"
                value={code}
                onChange={(event) =>
                  setCode(event.target.value.replace(/\D/g, "").slice(0, 6))
                }
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                className="input-field tnum text-center text-xl tracking-[0.35em]"
                onKeyDown={(event) => {
                  if (event.key === "Enter") void submitCode();
                }}
              />
            </div>
            {error && (
              <div className="mt-4">
                <ErrorNote message={error} />
              </div>
            )}
            <button
              type="button"
              className="btn-primary mt-5"
              disabled={busy || code.length !== 6}
              onClick={() => void submitCode()}
            >
              {busy ? "Checking…" : "Open dashboard"}
            </button>
            <div className="mt-3 flex items-center justify-between">
              <button
                type="button"
                className="min-h-[48px] text-sm font-bold text-teal"
                onClick={() => {
                  setStep("phone");
                  setError("");
                }}
              >
                Use a different number
              </button>
              <button
                type="button"
                className="min-h-[48px] text-sm font-bold text-teal disabled:text-muted-light"
                disabled={busy || resendIn > 0}
                onClick={() => void sendCode()}
              >
                {resendIn > 0 ? `Resend in ${resendIn}s` : "Resend code"}
              </button>
            </div>
          </>
        )}
      </section>
    </main>
  );
}

function Kpi({
  label,
  value,
  note,
  alert = false,
}: {
  label: string;
  value: string;
  note: string;
  alert?: boolean;
}) {
  return (
    <div className={`rounded-3xl p-5 ${alert ? "bg-cream" : "bg-white shadow-card"}`}>
      <p className={`text-sm font-semibold ${alert ? "text-cream-text" : "text-muted-light"}`}>
        {label}
      </p>
      <p className="tnum mt-1.5 text-[28px] font-bold leading-none">{value}</p>
      <p className="mt-2 text-xs leading-relaxed text-muted-light">{note}</p>
    </div>
  );
}

interface PriceForm {
  base: string;
  perKm: string;
  serviceFee: string;
  minimum: string;
}

function priceFormFrom(rule: PriceRule): PriceForm {
  return {
    base: koboToNairaInput(rule.base_kobo),
    perKm: koboToNairaInput(rule.per_km_kobo),
    serviceFee: koboToNairaInput(rule.service_fee_kobo),
    minimum: koboToNairaInput(rule.minimum_kobo),
  };
}

function AdminDashboard({
  user,
  onSignOut,
}: {
  user: AuthUser;
  onSignOut: () => void;
}) {
  const [view, setView] = useState<View>("overview");
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const [deliveries, setDeliveries] = useState<AdminDeliveryListItem[]>([]);
  const [deliveryStatus, setDeliveryStatus] = useState("");
  const [deliverySearch, setDeliverySearch] = useState("");
  const [deliveryDetail, setDeliveryDetail] =
    useState<AdminDeliveryDetail | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const [confirmCancel, setConfirmCancel] = useState(false);

  const [riders, setRiders] = useState<AdminCourier[]>([]);
  const [riderFilter, setRiderFilter] = useState("pending");
  const [riderSearch, setRiderSearch] = useState("");
  const [riderDetail, setRiderDetail] = useState<AdminCourierDetail | null>(null);
  const [docReasons, setDocReasons] = useState<Record<string, string>>({});
  const [riderAction, setRiderAction] = useState<{
    type: "reject" | "suspend";
    reason: string;
  } | null>(null);

  const [payouts, setPayouts] = useState<Payout[]>([]);
  const [refunds, setRefunds] = useState<AdminPayment[]>([]);
  const [payoutConfirm, setPayoutConfirm] = useState<{
    payout: Payout;
    approve: boolean;
    note: string;
  } | null>(null);
  const [remittance, setRemittance] = useState({
    rider: "",
    amount: "",
    reference: "",
    note: "",
  });

  const [priceRules, setPriceRules] = useState<PriceRule[]>([]);
  const [priceForms, setPriceForms] = useState<Record<string, PriceForm>>({});
  const [savingVehicle, setSavingVehicle] = useState<string | null>(null);

  const [incidents, setIncidents] = useState<IncidentAlert[]>([]);
  const [busy, setBusy] = useState(false);
  const viewRef = useRef(view);
  viewRef.current = view;

  const loadOverview = useCallback(async () => {
    const data = await getAdminOverview();
    setOverview(data);
    setLastUpdated(new Date());
    return data;
  }, []);

  const loadDeliveries = useCallback(async () => {
    setDeliveries(
      await listAdminDeliveries({
        status: deliveryStatus || undefined,
        search: deliverySearch.trim() || undefined,
        limit: 100,
      })
    );
  }, [deliveryStatus, deliverySearch]);

  const loadRiders = useCallback(async () => {
    setRiders(
      await listAdminCouriers({
        status: riderFilter || undefined,
        search: riderSearch.trim() || undefined,
        limit: 100,
      })
    );
  }, [riderFilter, riderSearch]);

  const loadMoney = useCallback(async () => {
    const [pendingPayouts, pendingRefunds] = await Promise.all([
      listAdminPayouts("pending"),
      listAdminPayments("refund_pending"),
    ]);
    setPayouts(pendingPayouts);
    setRefunds(pendingRefunds);
  }, []);

  const loadPrices = useCallback(async (resetForms = false) => {
    const rules = await listAdminPriceRules();
    setPriceRules(rules);
    setPriceForms((current) => {
      const next = { ...current };
      for (const rule of rules) {
        if (resetForms || !next[rule.vehicle_type]) {
          next[rule.vehicle_type] = priceFormFrom(rule);
        }
      }
      return next;
    });
  }, []);

  const loadIncidents = useCallback(async () => {
    setIncidents(await listAdminIncidents());
  }, []);

  const loadView = useCallback(
    async (target: View) => {
      if (target === "deliveries") await loadDeliveries();
      else if (target === "riders") await loadRiders();
      else if (target === "money") await loadMoney();
      else if (target === "prices") await loadPrices();
      else if (target === "incidents") await loadIncidents();
    },
    [loadDeliveries, loadRiders, loadMoney, loadPrices, loadIncidents]
  );

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    setLoadError("");
    try {
      await loadOverview();
      await loadView(viewRef.current);
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setRefreshing(false);
    }
  }, [loadOverview, loadView]);

  useEffect(() => {
    void refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Auto-refresh the overview figures only; never overwrite a form,
  // search box, or an open detail panel the admin is working in.
  useEffect(() => {
    const id = setInterval(() => {
      loadOverview().catch(() => {
        // Keep showing the last good figures; manual refresh surfaces errors.
      });
    }, 30000);
    return () => clearInterval(id);
  }, [loadOverview]);

  useEffect(() => {
    if (view === "overview") return;
    const id = setTimeout(() => {
      loadView(view).catch((error) => setLoadError(errorText(error)));
    }, view === "deliveries" || view === "riders" ? 350 : 0);
    return () => clearTimeout(id);
  }, [view, loadView]);

  const goTo = (target: View) => {
    setView(target);
    setLoadError("");
  };

  const runAction = async (action: () => Promise<string>) => {
    setBusy(true);
    setLoadError("");
    setNotice("");
    try {
      setNotice(await action());
      await loadOverview().catch(() => undefined);
    } catch (error) {
      setLoadError(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  const openDelivery = async (id: string) => {
    setLoadError("");
    setConfirmCancel(false);
    setCancelReason("");
    try {
      setDeliveryDetail(await getAdminDelivery(id));
    } catch (error) {
      setLoadError(errorText(error));
    }
  };

  const openRider = async (id: string) => {
    setLoadError("");
    setRiderAction(null);
    try {
      setRiderDetail(await getAdminCourier(id));
    } catch (error) {
      setLoadError(errorText(error));
    }
  };

  const afterRiderChange = async (detail: AdminCourierDetail, message: string) => {
    setRiderDetail(detail);
    setRiderAction(null);
    await loadRiders().catch(() => undefined);
    return message;
  };

  const attention: { label: string; detail: string; target: View; apply?: () => void }[] =
    [];
  if (overview) {
    if (overview.unassigned_waiting > 0) {
      attention.push({
        label: `${overview.unassigned_waiting} deliver${overview.unassigned_waiting === 1 ? "y" : "ies"} waiting for a rider`,
        detail:
          overview.oldest_wait_minutes !== null
            ? `Oldest has waited ${overview.oldest_wait_minutes} min.`
            : "No rider has accepted yet.",
        target: "deliveries",
        apply: () => setDeliveryStatus("requested"),
      });
    }
    if (overview.pending_couriers > 0) {
      attention.push({
        label: `${overview.pending_couriers} rider${overview.pending_couriers === 1 ? "" : "s"} waiting for approval`,
        detail: "Check their documents, then approve or reject with a reason.",
        target: "riders",
        apply: () => setRiderFilter("pending"),
      });
    }
    if (overview.pending_documents > 0) {
      attention.push({
        label: `${overview.pending_documents} document${overview.pending_documents === 1 ? "" : "s"} waiting for review`,
        detail: "Open the rider to view each file before approving.",
        target: "riders",
        apply: () => setRiderFilter(""),
      });
    }
    if (overview.pending_payouts > 0) {
      attention.push({
        label: `${overview.pending_payouts} payout${overview.pending_payouts === 1 ? "" : "s"} to send (${formatKobo(overview.pending_payouts_kobo)})`,
        detail: "Send the bank transfer first, then mark it paid here.",
        target: "money",
      });
    }
    if (overview.failed_today > 0) {
      attention.push({
        label: `${overview.failed_today} failed deliver${overview.failed_today === 1 ? "y" : "ies"} today`,
        detail: "Check the reason and follow up with the customer and rider.",
        target: "deliveries",
        apply: () => setDeliveryStatus("failed"),
      });
    }
  }

  const badges: Partial<Record<View, number>> = overview
    ? {
        deliveries: overview.unassigned_waiting,
        riders: overview.pending_couriers + overview.pending_documents,
        money: overview.pending_payouts,
      }
    : {};

  return (
    <div className="min-h-dvh bg-teal-soft text-ink lg:flex">
      <aside className="hidden w-[260px] shrink-0 flex-col bg-teal-deep p-6 text-white lg:flex">
        <Logo size={40} tone="white" />
        <p className="mt-2 text-sm text-teal-mint">
          Admin dashboard · Abuja (FCT)
        </p>
        <nav aria-label="Dashboard" className="mt-9 space-y-1.5">
          {NAV.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-current={view === id ? "page" : undefined}
              onClick={() => goTo(id)}
              className={`flex min-h-[52px] w-full items-center gap-3 rounded-2xl px-4 text-sm font-semibold transition active:scale-[0.98] ${
                view === id ? "bg-teal text-white" : "text-teal-mint hover:bg-white/10"
              }`}
            >
              <Icon size={20} weight="bold" aria-hidden />
              {label}
              {(badges[id] ?? 0) > 0 && (
                <span className="tnum ml-auto rounded-full bg-cream px-2 py-0.5 text-xs font-bold text-cream-text">
                  {badges[id]}
                </span>
              )}
            </button>
          ))}
        </nav>
        <div className="mt-auto rounded-3xl bg-white/10 p-4">
          <p className="text-sm font-bold">{user.full_name || "RouteFlow admin"}</p>
          <p className="tnum mt-0.5 text-xs text-teal-mint">
            {formatNigerianPhone(user.phone)}
          </p>
          <p className="mt-2 flex items-center gap-2 text-xs text-teal-mint">
            <span aria-hidden className="h-2.5 w-2.5 rounded-full bg-emerald-300" />
            Live data from the RouteFlow API
          </p>
          <button
            type="button"
            onClick={onSignOut}
            className="mt-3 flex min-h-[44px] items-center gap-2 text-sm font-bold text-white"
          >
            <SignOut size={18} weight="bold" aria-hidden /> Sign out
          </button>
        </div>
      </aside>

      <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
        <header className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1">
            <h1 className="text-2xl font-bold tracking-tight">
              {NAV.find((item) => item.id === view)?.label}
            </h1>
            <p className="mt-0.5 text-sm text-muted-light">
              {lastUpdated
                ? `Last updated ${lastUpdated.toLocaleTimeString("en-NG", { hour: "numeric", minute: "2-digit", second: "2-digit" })} · figures refresh every 30 seconds`
                : "Loading live figures…"}
            </p>
          </div>
          <button
            type="button"
            onClick={() => void refreshAll()}
            disabled={refreshing}
            className="flex min-h-[48px] items-center gap-2 rounded-full bg-white px-4 text-sm font-bold text-teal-deep shadow-card transition hover:bg-teal-mint active:scale-95 disabled:opacity-50"
          >
            <ArrowClockwise
              size={18}
              weight="bold"
              className={refreshing ? "animate-spin" : ""}
              aria-hidden
            />
            Refresh
          </button>
          <button
            type="button"
            onClick={onSignOut}
            className="flex min-h-[48px] items-center gap-2 rounded-full bg-teal-input px-4 text-sm font-bold text-ink transition hover:bg-teal-mint active:scale-95 lg:hidden"
          >
            <SignOut size={18} weight="bold" aria-hidden /> Sign out
          </button>
        </header>

        <nav
          aria-label="Dashboard"
          className="scrollbar-hide mt-5 flex gap-2 overflow-x-auto pb-1 lg:hidden"
        >
          {NAV.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              aria-current={view === id ? "page" : undefined}
              onClick={() => goTo(id)}
              className={`flex min-h-[48px] shrink-0 items-center gap-2 rounded-full px-4 text-sm font-bold transition active:scale-95 ${
                view === id ? "bg-teal text-white" : "bg-white text-muted-light shadow-card"
              }`}
            >
              <Icon size={18} weight="bold" aria-hidden />
              {label}
              {(badges[id] ?? 0) > 0 && (
                <span className="tnum rounded-full bg-cream px-2 py-0.5 text-xs font-bold text-cream-text">
                  {badges[id]}
                </span>
              )}
            </button>
          ))}
        </nav>

        <div className="mt-5 space-y-4">
          <ErrorNote message={loadError} />
          {notice && (
            <p
              role="status"
              className="flex items-start gap-2 rounded-2xl bg-teal-mint px-4 py-3 text-sm font-semibold text-teal-deep"
            >
              <Check size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
              {notice}
            </p>
          )}
        </div>

        {view === "overview" && (
          <section className="mt-5 animate-fade-up" aria-label="Overview">
            {!overview ? (
              <EmptyState
                title="Loading today's figures…"
                body="If this stays here, check that the API is running, then tap Refresh."
              />
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                  <Kpi
                    label="Deliveries today"
                    value={overview.deliveries_today.toLocaleString()}
                    note={`${overview.delivered_today} delivered · ${overview.failed_today} failed (Africa/Lagos day)`}
                  />
                  <Kpi
                    label="GMV today"
                    value={formatKobo(overview.gmv_today_kobo)}
                    note="Delivery totals for jobs delivered today."
                  />
                  <Kpi
                    label="Revenue today"
                    value={formatKobo(overview.revenue_today_kobo)}
                    note="Commission + service fees on deliveries completed today."
                  />
                  <Kpi
                    label="Riders online"
                    value={overview.online_couriers.toLocaleString()}
                    note="Approved riders currently online."
                  />
                  <Kpi
                    label="Waiting for a rider"
                    value={overview.unassigned_waiting.toLocaleString()}
                    note={
                      overview.oldest_wait_minutes !== null
                        ? `Oldest waiting ${overview.oldest_wait_minutes} min.`
                        : "Nothing is waiting right now."
                    }
                    alert={overview.unassigned_waiting > 0}
                  />
                  <Kpi
                    label="Riders to approve"
                    value={overview.pending_couriers.toLocaleString()}
                    note={`${overview.pending_documents} document(s) waiting for review.`}
                    alert={overview.pending_couriers > 0 || overview.pending_documents > 0}
                  />
                  <Kpi
                    label="COD owed by riders"
                    value={formatKobo(overview.cod_owed_kobo)}
                    note="Cash riders must remit to RouteFlow/shops."
                    alert={overview.cod_owed_kobo > 0}
                  />
                  <Kpi
                    label="Payouts to send"
                    value={formatKobo(overview.pending_payouts_kobo)}
                    note={`${overview.pending_payouts} payout request(s) waiting for bank transfer.`}
                    alert={overview.pending_payouts > 0}
                  />
                </div>

                <div className="mt-4 grid gap-4 xl:grid-cols-2">
                  <section className="rounded-3xl bg-white p-5 shadow-card" aria-label="Needs attention">
                    <h2 className="flex items-center gap-2 font-bold">
                      <WarningCircle size={20} weight="bold" className="text-teal" aria-hidden />
                      Needs attention
                    </h2>
                    {attention.length === 0 ? (
                      <p className="mt-3 flex items-center gap-2 text-sm font-semibold text-teal-deep">
                        <Check size={18} weight="bold" aria-hidden />
                        Nothing needs attention right now.
                      </p>
                    ) : (
                      <ul className="mt-3 space-y-2">
                        {attention.map((item) => (
                          <li key={item.label}>
                            <button
                              type="button"
                              onClick={() => {
                                item.apply?.();
                                goTo(item.target);
                              }}
                              className="min-h-[56px] w-full rounded-2xl bg-cream px-4 py-3 text-left transition hover:bg-teal-mint active:scale-[0.99]"
                            >
                              <span className="block text-sm font-bold text-cream-text">
                                {item.label}
                              </span>
                              <span className="mt-0.5 block text-xs text-muted-light">
                                {item.detail}
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>

                  <section className="rounded-3xl bg-white p-5 shadow-card" aria-label="Active deliveries by status">
                    <h2 className="flex items-center gap-2 font-bold">
                      <Clock size={20} weight="bold" className="text-teal" aria-hidden />
                      Active deliveries
                    </h2>
                    <ul className="mt-3 divide-y divide-teal-input">
                      {Object.entries(overview.active_by_status).map(([status, count]) => (
                        <li key={status}>
                          <button
                            type="button"
                            onClick={() => {
                              setDeliveryStatus(status);
                              goTo("deliveries");
                            }}
                            className="flex min-h-[52px] w-full items-center justify-between gap-3 py-2 text-left"
                          >
                            <StatusPill status={status} />
                            <span className="tnum text-lg font-bold">{count}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-xs leading-relaxed text-muted-light">
                      Tap a status to see those deliveries. There is no live
                      fleet map yet — rider position shows inside an active
                      delivery when the rider is sharing location.
                    </p>
                  </section>
                </div>
              </>
            )}
          </section>
        )}

        {view === "deliveries" && (
          <section className="mt-5 animate-fade-up" aria-label="Deliveries">
            <div className="rounded-3xl bg-white p-4 shadow-card">
              <div className="flex flex-col gap-3 xl:flex-row xl:items-center">
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
                  {DELIVERY_STATUSES.map((status) => (
                    <button
                      key={status || "all"}
                      type="button"
                      aria-pressed={deliveryStatus === status}
                      onClick={() => setDeliveryStatus(status)}
                      className={`min-h-[44px] rounded-full px-3.5 text-sm font-semibold transition active:scale-95 ${
                        deliveryStatus === status
                          ? "bg-teal text-white"
                          : "bg-teal-input text-ink hover:bg-teal-mint"
                      }`}
                    >
                      {status ? statusLabel(status) : "All"}
                    </button>
                  ))}
                </div>
                <label className="relative min-w-0 flex-1 xl:max-w-sm">
                  <span className="sr-only">Search deliveries</span>
                  <MagnifyingGlass
                    size={19}
                    weight="bold"
                    className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-muted-light"
                    aria-hidden
                  />
                  <input
                    value={deliverySearch}
                    onChange={(event) => setDeliverySearch(event.target.value)}
                    placeholder="Search ID, receiver, phone, address, rider…"
                    className="input-field pl-11"
                  />
                </label>
              </div>
            </div>

            <div className="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_440px]">
              <div className="min-w-0">
                {deliveries.length === 0 ? (
                  <EmptyState
                    title="No deliveries found"
                    body="No real deliveries match this filter yet. New customer bookings will appear here."
                  />
                ) : (
                  <div className="overflow-x-auto rounded-3xl bg-white shadow-card">
                    <table className="w-full min-w-[820px] text-left text-sm">
                      <thead>
                        <tr className="border-b border-teal-input text-xs uppercase tracking-wide text-muted-light">
                          <th className="px-4 py-3 font-bold">Delivery</th>
                          <th className="px-4 py-3 font-bold">Route</th>
                          <th className="px-4 py-3 font-bold">Customer → receiver</th>
                          <th className="px-4 py-3 font-bold">Rider</th>
                          <th className="px-4 py-3 font-bold">Total</th>
                          <th className="px-4 py-3 font-bold">Payment</th>
                          <th className="px-4 py-3 font-bold">Age</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-teal-input">
                        {deliveries.map((delivery) => (
                          <tr
                            key={delivery.id}
                            onClick={() => void openDelivery(delivery.id)}
                            className={`cursor-pointer transition hover:bg-teal-soft ${
                              deliveryDetail?.id === delivery.id ? "bg-teal-mint/60" : ""
                            }`}
                          >
                            <td className="px-4 py-3">
                              <span className="tnum block font-bold">{shortId(delivery.id)}</span>
                              <StatusPill status={delivery.status} />
                            </td>
                            <td className="max-w-[220px] px-4 py-3">
                              <span className="block truncate font-semibold">{delivery.pickup_address}</span>
                              <span className="block truncate text-muted-light">→ {delivery.dropoff_address}</span>
                            </td>
                            <td className="px-4 py-3">
                              <span className="block font-semibold">{delivery.customer_name || "Customer"}</span>
                              <span className="block text-muted-light">to {delivery.receiver_name}</span>
                            </td>
                            <td className="px-4 py-3 font-semibold">
                              {delivery.courier_name ?? "No rider yet"}
                            </td>
                            <td className="tnum px-4 py-3 font-bold">
                              {formatKobo(delivery.total_kobo)}
                              {delivery.cod_amount_kobo > 0 && (
                                <span className="block text-xs font-semibold text-muted-light">
                                  + {formatKobo(delivery.cod_amount_kobo)} goods cash
                                </span>
                              )}
                            </td>
                            <td className="px-4 py-3">
                              {paymentStatusLabel(delivery.payment_status)}
                              <span className="block text-xs capitalize text-muted-light">
                                {delivery.payment_method.replaceAll("_", " ")} · {delivery.who_pays} pays
                              </span>
                            </td>
                            <td className="px-4 py-3 text-muted-light">
                              {ageLabel(delivery.requested_at)}
                              <span className="block text-xs">{formatDateTime(delivery.requested_at)}</span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {deliveryDetail ? (
                <article
                  className="rounded-3xl bg-white p-5 shadow-card"
                  aria-label={`Delivery ${shortId(deliveryDetail.id)} details`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h2 className="tnum text-lg font-bold">
                        Delivery {shortId(deliveryDetail.id)}
                      </h2>
                      <p className="text-sm text-muted-light">
                        Requested {formatDateTime(deliveryDetail.requested_at)} ·{" "}
                        {ageLabel(deliveryDetail.requested_at)}
                      </p>
                    </div>
                    <StatusPill status={deliveryDetail.status} />
                  </div>

                  <dl className="mt-4 space-y-2.5 text-sm">
                    {[
                      ["Pickup", deliveryDetail.pickup_address],
                      ["Drop-off", deliveryDetail.dropoff_address],
                      [
                        "Customer",
                        `${deliveryDetail.customer_name || "Customer"} · ${formatNigerianPhone(deliveryDetail.customer_phone)}`,
                      ],
                      [
                        "Receiver",
                        `${deliveryDetail.receiver_name} · ${formatNigerianPhone(deliveryDetail.receiver_phone)}`,
                      ],
                      [
                        "Rider",
                        deliveryDetail.courier
                          ? `${deliveryDetail.courier.full_name} · ${formatNigerianPhone(deliveryDetail.courier.phone)}${deliveryDetail.vehicle ? ` · ${deliveryDetail.vehicle.plate_number}` : ""}`
                          : "No rider assigned yet",
                      ],
                      [
                        "Parcel",
                        `${packageLabel(deliveryDetail.package_type)} × ${deliveryDetail.quantity}${deliveryDetail.fragile ? " · fragile" : ""} · ${deliveryDetail.vehicle_type}`,
                      ],
                      ["Gate instruction", deliveryDetail.gate_instruction ?? "None"],
                      [
                        "Payment",
                        `${paymentStatusLabel(deliveryDetail.payment_status)} · ${deliveryDetail.payment_method.replaceAll("_", " ")} · ${deliveryDetail.who_pays} pays`,
                      ],
                      ["Total", formatKobo(deliveryDetail.total_kobo)],
                      [
                        "Price breakdown",
                        `Estimate ${formatKobo(deliveryDetail.price_estimate_kobo)} + service fee ${formatKobo(deliveryDetail.service_fee_kobo)}`,
                      ],
                      ...(deliveryDetail.commission_kobo !== null
                        ? [["Commission", formatKobo(deliveryDetail.commission_kobo)]]
                        : []),
                      ...(deliveryDetail.courier_earning_kobo !== null
                        ? [["Rider earning", formatKobo(deliveryDetail.courier_earning_kobo)]]
                        : []),
                      ...(deliveryDetail.cod_amount_kobo > 0
                        ? [
                            ["Goods cash (COD)", formatKobo(deliveryDetail.cod_amount_kobo)],
                            ["Cash rider handles", formatKobo(deliveryDetail.cash_to_collect_kobo)],
                          ]
                        : []),
                      ...(deliveryDetail.scheduled_for
                        ? [["Scheduled for", formatDateTime(deliveryDetail.scheduled_for)]]
                        : []),
                      ...(deliveryDetail.cancellation_reason
                        ? [["Cancellation reason", deliveryDetail.cancellation_reason]]
                        : []),
                      ...(deliveryDetail.failure_reason
                        ? [["Failure reason", deliveryDetail.failure_reason]]
                        : []),
                    ].map(([label, value]) => (
                      <div
                        key={label}
                        className="flex justify-between gap-4 border-b border-teal-input pb-2.5 last:border-0"
                      >
                        <dt className="shrink-0 font-semibold text-muted-light">{label}</dt>
                        <dd className="text-right font-semibold">{value}</dd>
                      </div>
                    ))}
                  </dl>

                  <p className="mt-4 flex gap-2 rounded-2xl bg-teal-soft p-3.5 text-sm font-semibold text-teal-deep">
                    <ShieldCheck size={20} weight="bold" className="shrink-0" aria-hidden />
                    Pickup and receiver codes are never shown to admin. Only
                    the customer who booked can see them.
                  </p>
                  {deliveryDetail.courier_location && (
                    <p className="mt-3 flex items-center gap-2 text-sm font-semibold text-muted-light">
                      <MapPin size={18} weight="bold" className="text-teal" aria-hidden />
                      Rider location shared {ageLabel(deliveryDetail.courier_location.updated_at)} (
                      {deliveryDetail.courier_location.lat.toFixed(4)},{" "}
                      {deliveryDetail.courier_location.lng.toFixed(4)})
                    </p>
                  )}

                  <div className="mt-4 grid grid-cols-2 gap-3">
                    <PrivatePhoto url={deliveryDetail.pickup_photo_url} label="Pickup photo" />
                    <PrivatePhoto url={deliveryDetail.proof_photo_url} label="Delivery proof photo" />
                  </div>

                  <h3 className="mt-5 font-bold">Timeline</h3>
                  {deliveryDetail.events.length === 0 ? (
                    <p className="mt-2 text-sm text-muted-light">No events recorded yet.</p>
                  ) : (
                    <ol className="mt-3 space-y-3">
                      {deliveryDetail.events.map((event) => (
                        <li key={event.id} className="flex gap-3 text-sm">
                          <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal text-white">
                            <Check size={13} weight="bold" aria-hidden />
                          </span>
                          <span>
                            <span className="block font-bold capitalize">
                              {event.event_type.replaceAll("_", " ")}
                            </span>
                            <span className="block text-muted-light">
                              {formatDateTime(event.created_at)} · by {event.actor_role}
                              {typeof event.metadata?.reason === "string"
                                ? ` · ${event.metadata.reason}`
                                : ""}
                            </span>
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}

                  {["requested", "assigned"].includes(deliveryDetail.status) && (
                    <div className="mt-5 rounded-3xl bg-cream p-4">
                      <h3 className="font-bold text-cream-text">Cancel this delivery</h3>
                      <p className="mt-1 text-sm leading-relaxed text-muted-light">
                        Only requested or assigned deliveries can be cancelled
                        here. If the customer already paid by card/transfer, a
                        refund is requested automatically.
                      </p>
                      <label className="label mt-3" htmlFor="admin-cancel-reason">
                        Reason (the customer may be told this)
                      </label>
                      <input
                        id="admin-cancel-reason"
                        value={cancelReason}
                        onChange={(event) => {
                          setCancelReason(event.target.value);
                          setConfirmCancel(false);
                        }}
                        placeholder="e.g. Customer asked the office to cancel"
                        className="input-field bg-white"
                      />
                      {confirmCancel ? (
                        <div className="mt-3 flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void runAction(async () => {
                                const updated = await cancelAdminDelivery(
                                  deliveryDetail.id,
                                  cancelReason.trim()
                                );
                                setDeliveryDetail(updated);
                                setConfirmCancel(false);
                                await loadDeliveries().catch(() => undefined);
                                return `Delivery ${shortId(updated.id)} cancelled.`;
                              })
                            }
                            className="min-h-[48px] rounded-full bg-danger-light px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-50"
                          >
                            {busy ? "Cancelling…" : "Yes, cancel it"}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmCancel(false)}
                            className="min-h-[48px] rounded-full bg-white px-5 text-sm font-bold transition active:scale-95"
                          >
                            Keep delivery
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={cancelReason.trim().length < 3}
                          onClick={() => setConfirmCancel(true)}
                          className="mt-3 min-h-[48px] rounded-full bg-white px-5 text-sm font-bold text-danger-light transition active:scale-95 disabled:opacity-40"
                        >
                          Cancel delivery…
                        </button>
                      )}
                    </div>
                  )}
                </article>
              ) : (
                <EmptyState
                  title="Select a delivery"
                  body="Tap a row to see the route, people, payment, photos, and timeline."
                />
              )}
            </div>
          </section>
        )}

        {view === "riders" && (
          <section className="mt-5 animate-fade-up" aria-label="Riders">
            <div className="rounded-3xl bg-white p-4 shadow-card">
              <div className="flex flex-col gap-3 xl:flex-row xl:items-center">
                <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter riders">
                  {[
                    ["pending", "Pending"],
                    ["approved", "Approved"],
                    ["rejected", "Rejected"],
                    ["suspended", "Suspended"],
                    ["online", "Online"],
                    ["", "All"],
                  ].map(([value, label]) => (
                    <button
                      key={value || "all"}
                      type="button"
                      aria-pressed={riderFilter === value}
                      onClick={() => setRiderFilter(value)}
                      className={`min-h-[44px] rounded-full px-3.5 text-sm font-semibold transition active:scale-95 ${
                        riderFilter === value
                          ? "bg-teal text-white"
                          : "bg-teal-input text-ink hover:bg-teal-mint"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <label className="relative min-w-0 flex-1 xl:max-w-sm">
                  <span className="sr-only">Search riders</span>
                  <MagnifyingGlass
                    size={19}
                    weight="bold"
                    className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-muted-light"
                    aria-hidden
                  />
                  <input
                    value={riderSearch}
                    onChange={(event) => setRiderSearch(event.target.value)}
                    placeholder="Search name, phone, licence, plate…"
                    className="input-field pl-11"
                  />
                </label>
              </div>
            </div>

            <div className="mt-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_480px]">
              <div className="min-w-0">
                {riders.length === 0 ? (
                  <EmptyState
                    title="No riders found"
                    body="No real rider accounts match this filter yet. Riders appear here after phone sign-in and rider onboarding."
                  />
                ) : (
                  <ul className="space-y-3">
                    {riders.map((rider) => (
                      <li key={rider.id}>
                        <button
                          type="button"
                          onClick={() => void openRider(rider.id)}
                          className={`w-full rounded-3xl p-4 text-left shadow-card transition active:scale-[0.99] ${
                            riderDetail?.id === rider.id
                              ? "bg-teal-mint ring-2 ring-teal"
                              : "bg-white hover:bg-teal-soft"
                          }`}
                        >
                          <span className="flex flex-wrap items-center gap-3">
                            <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal font-bold text-white">
                              {(rider.full_name || "R")
                                .split(" ")
                                .map((part) => part[0])
                                .slice(0, 2)
                                .join("")
                                .toUpperCase()}
                            </span>
                            <span className="min-w-0 flex-1">
                              <span className="block truncate font-bold">
                                {rider.full_name || "Rider (no name yet)"}
                              </span>
                              <span className="tnum block text-sm text-muted-light">
                                {formatNigerianPhone(rider.phone)}
                                {rider.vehicle_plate ? ` · ${rider.vehicle_plate}` : ""}
                                {rider.vehicle_type ? ` · ${rider.vehicle_type}` : ""}
                              </span>
                              <span className="mt-0.5 block text-xs font-semibold text-muted-light">
                                Documents {rider.documents_approved}/{rider.documents_required} approved
                                {rider.documents_pending > 0
                                  ? ` · ${rider.documents_pending} waiting`
                                  : ""}
                                {rider.owed_kobo > 0
                                  ? ` · owes ${formatKobo(rider.owed_kobo)}`
                                  : ""}
                                {rider.is_online ? " · online now" : ""}
                              </span>
                            </span>
                            <StatusPill status={rider.status} />
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {riderDetail ? (
                <article
                  className="rounded-3xl bg-white p-5 shadow-card"
                  aria-label={`Rider ${riderDetail.full_name} details`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="truncate text-lg font-bold">
                        {riderDetail.full_name || "Rider (no name yet)"}
                      </h2>
                      <p className="tnum flex items-center gap-1.5 text-sm text-muted-light">
                        <Phone size={15} weight="bold" aria-hidden />
                        {formatNigerianPhone(riderDetail.phone)}
                      </p>
                    </div>
                    <StatusPill status={riderDetail.status} />
                  </div>

                  <dl className="mt-4 space-y-2.5 text-sm">
                    {[
                      [
                        "Vehicle",
                        riderDetail.vehicles[0]
                          ? `${riderDetail.vehicles[0].color} ${riderDetail.vehicles[0].make} ${riderDetail.vehicles[0].model} (${riderDetail.vehicles[0].year}) · ${riderDetail.vehicles[0].plate_number} · ${riderDetail.vehicles[0].vehicle_type}`
                          : "No vehicle recorded",
                      ],
                      [
                        "Licence",
                        `${riderDetail.license_number} · class ${riderDetail.license_class} · expires ${riderDetail.license_expiry}`,
                      ],
                      [
                        "Online",
                        riderDetail.is_online
                          ? "Online now"
                          : `Offline${riderDetail.last_location_update ? ` · last location ${formatDateTime(riderDetail.last_location_update)}` : ""}`,
                      ],
                      ["Completed deliveries", String(riderDetail.total_deliveries)],
                      ["Rating", riderDetail.rating.toFixed(2)],
                      [
                        "Wallet",
                        riderDetail.owed_kobo > 0
                          ? `Owes ${formatKobo(riderDetail.owed_kobo)}`
                          : `Balance ${formatKobo(riderDetail.wallet_balance_kobo)}`,
                      ],
                      ["Rider ID", riderDetail.user_id],
                    ].map(([label, value]) => (
                      <div
                        key={label}
                        className="flex justify-between gap-4 border-b border-teal-input pb-2.5 last:border-0"
                      >
                        <dt className="shrink-0 font-semibold text-muted-light">{label}</dt>
                        <dd className="break-all text-right font-semibold">{value}</dd>
                      </div>
                    ))}
                  </dl>

                  {riderDetail.missing_documents.length > 0 ? (
                    <div className="mt-4 rounded-2xl bg-cream p-4">
                      <p className="text-sm font-bold text-cream-text">
                        Still needed before approval
                      </p>
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm font-semibold text-cream-text">
                        {riderDetail.missing_documents.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ) : (
                    <p className="mt-4 flex items-center gap-2 rounded-2xl bg-teal-mint p-4 text-sm font-bold text-teal-deep">
                      <Check size={18} weight="bold" aria-hidden />
                      All required documents are approved and in date.
                    </p>
                  )}

                  <h3 className="mt-5 font-bold">Documents</h3>
                  {riderDetail.documents.length === 0 ? (
                    <p className="mt-2 rounded-2xl bg-teal-input p-4 text-sm text-muted-light">
                      This rider has not sent any documents yet. They upload
                      them from the rider Profile tab in the app.
                    </p>
                  ) : (
                    <ul className="mt-3 space-y-3">
                      {riderDetail.documents.map((doc: CourierDocument) => {
                        const expired =
                          doc.expiry_date !== null &&
                          doc.expiry_date < new Date().toISOString().slice(0, 10);
                        return (
                          <li
                            key={doc.id}
                            className="rounded-3xl border border-teal-input p-4"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <div>
                                <p className="text-sm font-bold">
                                  {DOCUMENT_LABELS[doc.document_type] ?? doc.document_type}
                                </p>
                                <p className="tnum mt-0.5 text-xs text-muted-light">
                                  {doc.expiry_date
                                    ? `Expires ${doc.expiry_date}${expired ? " (expired)" : ""}`
                                    : "No expiry date"}
                                  {doc.reviewed_at
                                    ? ` · reviewed ${formatDateTime(doc.reviewed_at)}`
                                    : ""}
                                </p>
                              </div>
                              <StatusPill status={expired ? "expired" : doc.status} />
                            </div>
                            {doc.rejection_reason && (
                              <p className="mt-2 rounded-2xl bg-red-50 px-3 py-2 text-sm font-semibold text-danger-light">
                                Rejected: {doc.rejection_reason}
                              </p>
                            )}
                            <div className="mt-3 flex flex-wrap items-center gap-2">
                              <PrivateFileView
                                url={doc.file_url}
                                label={DOCUMENT_LABELS[doc.document_type] ?? "Document"}
                              />
                              <button
                                type="button"
                                disabled={busy || expired || doc.status === "approved"}
                                onClick={() =>
                                  void runAction(async () => {
                                    await reviewAdminDocument(doc.id, "approve");
                                    return afterRiderChange(
                                      await getAdminCourier(riderDetail.id),
                                      `${DOCUMENT_LABELS[doc.document_type] ?? "Document"} approved for ${riderDetail.full_name}.`
                                    );
                                  })
                                }
                                className="min-h-[44px] rounded-full bg-teal px-4 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                              >
                                Approve
                              </button>
                            </div>
                            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                              <label className="sr-only" htmlFor={`reject-${doc.id}`}>
                                Rejection reason for {DOCUMENT_LABELS[doc.document_type]}
                              </label>
                              <input
                                id={`reject-${doc.id}`}
                                value={docReasons[doc.id] ?? ""}
                                onChange={(event) =>
                                  setDocReasons((current) => ({
                                    ...current,
                                    [doc.id]: event.target.value,
                                  }))
                                }
                                placeholder="Reason if rejecting, e.g. photo is blurry"
                                className="input-field min-h-[48px] flex-1 text-sm"
                              />
                              <button
                                type="button"
                                disabled={busy || !(docReasons[doc.id] ?? "").trim()}
                                onClick={() =>
                                  void runAction(async () => {
                                    await reviewAdminDocument(
                                      doc.id,
                                      "reject",
                                      (docReasons[doc.id] ?? "").trim()
                                    );
                                    return afterRiderChange(
                                      await getAdminCourier(riderDetail.id),
                                      `${DOCUMENT_LABELS[doc.document_type] ?? "Document"} rejected. The rider sees the reason in the app.`
                                    );
                                  })
                                }
                                className="min-h-[48px] shrink-0 rounded-full bg-red-50 px-4 text-sm font-bold text-danger-light transition active:scale-95 disabled:opacity-40"
                              >
                                Reject
                              </button>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}

                  <h3 className="mt-5 font-bold">Rider account</h3>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {riderDetail.status !== "approved" &&
                      riderDetail.status !== "suspended" && (
                        <button
                          type="button"
                          disabled={busy || riderDetail.missing_documents.length > 0}
                          title={
                            riderDetail.missing_documents.length > 0
                              ? `Still needed: ${riderDetail.missing_documents.join("; ")}`
                              : undefined
                          }
                          onClick={() =>
                            void runAction(async () =>
                              afterRiderChange(
                                await approveAdminCourier(riderDetail.id),
                                `${riderDetail.full_name} is approved and can go online.`
                              )
                            )
                          }
                          className="min-h-[48px] rounded-full bg-teal px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                        >
                          Approve rider
                        </button>
                      )}
                    {riderDetail.status === "suspended" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void runAction(async () => {
                            const detail = await reinstateAdminCourier(riderDetail.id);
                            return afterRiderChange(
                              detail,
                              detail.status === "approved"
                                ? `${detail.full_name} is reinstated and approved.`
                                : `${detail.full_name} is reinstated but back to pending: ${detail.missing_documents.join("; ")}.`
                            );
                          })
                        }
                        className="min-h-[48px] rounded-full bg-teal px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                      >
                        Reinstate rider
                      </button>
                    )}
                    {riderDetail.status === "approved" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setRiderAction({ type: "suspend", reason: "" })}
                        className="min-h-[48px] rounded-full bg-cream px-5 text-sm font-bold text-cream-text transition active:scale-95 disabled:opacity-40"
                      >
                        Suspend…
                      </button>
                    )}
                    {riderDetail.status !== "rejected" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => setRiderAction({ type: "reject", reason: "" })}
                        className="min-h-[48px] rounded-full bg-red-50 px-5 text-sm font-bold text-danger-light transition active:scale-95 disabled:opacity-40"
                      >
                        Reject rider…
                      </button>
                    )}
                    {riderDetail.owed_kobo > 0 && (
                      <button
                        type="button"
                        onClick={() => {
                          setRemittance((current) => ({
                            ...current,
                            rider: riderDetail.phone,
                          }));
                          goTo("money");
                        }}
                        className="min-h-[48px] rounded-full bg-teal-input px-5 text-sm font-bold text-teal-deep transition active:scale-95"
                      >
                        Record cash remittance
                      </button>
                    )}
                  </div>
                  {riderDetail.missing_documents.length > 0 &&
                    riderDetail.status !== "approved" &&
                    riderDetail.status !== "suspended" && (
                      <p className="mt-2 text-xs leading-relaxed text-muted-light">
                        Approve rider stays off until every item above is
                        fixed. The API checks again on save.
                      </p>
                    )}

                  {riderAction && (
                    <div className="mt-4 rounded-3xl bg-cream p-4">
                      <p className="font-bold text-cream-text">
                        {riderAction.type === "suspend"
                          ? `Suspend ${riderDetail.full_name}?`
                          : `Reject ${riderDetail.full_name}?`}
                      </p>
                      <p className="mt-1 text-sm leading-relaxed text-muted-light">
                        They will be taken offline immediately and cannot go
                        online. Give a plain reason for the audit record.
                      </p>
                      <label className="label mt-3" htmlFor="rider-action-reason">
                        Reason
                      </label>
                      <input
                        id="rider-action-reason"
                        value={riderAction.reason}
                        onChange={(event) =>
                          setRiderAction({ ...riderAction, reason: event.target.value })
                        }
                        placeholder={
                          riderAction.type === "suspend"
                            ? "e.g. Customer complaint under review"
                            : "e.g. Operating permit could not be verified"
                        }
                        className="input-field bg-white"
                      />
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={busy || !riderAction.reason.trim()}
                          onClick={() =>
                            void runAction(async () => {
                              const detail =
                                riderAction.type === "suspend"
                                  ? await suspendAdminCourier(
                                      riderDetail.id,
                                      riderAction.reason.trim()
                                    )
                                  : await rejectAdminCourier(
                                      riderDetail.id,
                                      riderAction.reason.trim()
                                    );
                              return afterRiderChange(
                                detail,
                                riderAction.type === "suspend"
                                  ? `${detail.full_name} is suspended and offline.`
                                  : `${detail.full_name} was rejected and taken offline.`
                              );
                            })
                          }
                          className="min-h-[48px] rounded-full bg-danger-light px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                        >
                          {busy
                            ? "Saving…"
                            : riderAction.type === "suspend"
                              ? "Yes, suspend"
                              : "Yes, reject"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setRiderAction(null)}
                          className="min-h-[48px] rounded-full bg-white px-5 text-sm font-bold transition active:scale-95"
                        >
                          Keep rider as is
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              ) : (
                <EmptyState
                  title="Select a rider"
                  body="Tap a rider to view documents, wallet owed, and approval actions."
                />
              )}
            </div>
          </section>
        )}

        {view === "money" && (
          <section className="mt-5 animate-fade-up" aria-label="Money">
            <div className="grid gap-3 sm:grid-cols-3">
              <Kpi
                label="COD owed by riders"
                value={formatKobo(overview?.cod_owed_kobo ?? 0)}
                note="Negative wallet balances across all riders."
                alert={(overview?.cod_owed_kobo ?? 0) > 0}
              />
              <Kpi
                label="Payouts waiting"
                value={formatKobo(overview?.pending_payouts_kobo ?? 0)}
                note={`${overview?.pending_payouts ?? 0} request(s) held from rider wallets.`}
                alert={(overview?.pending_payouts ?? 0) > 0}
              />
              <Kpi
                label="Revenue today"
                value={formatKobo(overview?.revenue_today_kobo ?? 0)}
                note="Commission + service fees on completed deliveries."
              />
            </div>

            <div className="mt-4 grid items-start gap-4 xl:grid-cols-2">
              <section className="rounded-3xl bg-white p-5 shadow-card" aria-label="Pending payouts">
                <h2 className="flex items-center gap-2 font-bold">
                  <Bank size={20} weight="bold" className="text-teal" aria-hidden />
                  Payouts to send
                </h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-light">
                  The amount is already held from the rider wallet. Send the
                  bank transfer yourself first — “Mark paid” only records
                  that ops has sent it. Rejecting returns the hold to the
                  rider wallet.
                </p>
                {payouts.length === 0 ? (
                  <p className="mt-4 flex items-center gap-2 rounded-2xl bg-teal-soft p-4 text-sm font-semibold text-teal-deep">
                    <Check size={18} weight="bold" aria-hidden />
                    No payout requests are waiting.
                  </p>
                ) : (
                  <ul className="mt-4 space-y-3">
                    {payouts.map((payout) => (
                      <li key={payout.id} className="rounded-3xl border border-teal-input p-4">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <p className="font-bold">
                              {payout.courier_name || "Rider"}
                              {payout.courier_phone
                                ? ` · ${formatNigerianPhone(payout.courier_phone)}`
                                : ""}
                            </p>
                            <p className="mt-0.5 text-sm text-muted-light">
                              {payout.bank_name} ·{" "}
                              <span className="tnum">{payout.account_number}</span> ·{" "}
                              {payout.account_name}
                            </p>
                            <p className="mt-0.5 text-xs text-muted-light">
                              Requested {formatDateTime(payout.created_at)} · ref{" "}
                              <span className="tnum">{payout.reference}</span>
                            </p>
                          </div>
                          <p className="tnum text-lg font-bold">
                            {formatKobo(payout.amount_kobo)}
                          </p>
                        </div>
                        {payoutConfirm?.payout.id === payout.id ? (
                          <div className="mt-3 rounded-2xl bg-cream p-4">
                            <p className="text-sm font-bold text-cream-text">
                              {payoutConfirm.approve
                                ? `Have you already sent ${formatKobo(payout.amount_kobo)} to ${payout.account_name} (${payout.bank_name} ${payout.account_number})?`
                                : `Reject this payout and return ${formatKobo(payout.amount_kobo)} to the rider wallet?`}
                            </p>
                            <label className="label mt-3" htmlFor={`payout-note-${payout.id}`}>
                              Note (optional)
                            </label>
                            <input
                              id={`payout-note-${payout.id}`}
                              value={payoutConfirm.note}
                              onChange={(event) =>
                                setPayoutConfirm({
                                  ...payoutConfirm,
                                  note: event.target.value,
                                })
                              }
                              placeholder={
                                payoutConfirm.approve
                                  ? "e.g. Transfer sent, bank ref 12345"
                                  : "e.g. Account name does not match"
                              }
                              className="input-field bg-white"
                            />
                            <div className="mt-3 flex flex-wrap gap-2">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  void runAction(async () => {
                                    const reviewed = await reviewAdminPayout(
                                      payout.id,
                                      payoutConfirm.approve,
                                      payoutConfirm.note.trim() || undefined
                                    );
                                    setPayoutConfirm(null);
                                    await loadMoney();
                                    return payoutConfirm.approve
                                      ? `Payout of ${formatKobo(reviewed.amount_kobo)} marked paid for ${reviewed.courier_name || "the rider"}.`
                                      : `Payout rejected; ${formatKobo(reviewed.amount_kobo)} returned to the rider wallet.`;
                                  })
                                }
                                className={`min-h-[48px] rounded-full px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40 ${
                                  payoutConfirm.approve ? "bg-teal" : "bg-danger-light"
                                }`}
                              >
                                {busy
                                  ? "Saving…"
                                  : payoutConfirm.approve
                                    ? "Yes, transfer sent — mark paid"
                                    : "Yes, reject payout"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setPayoutConfirm(null)}
                                className="min-h-[48px] rounded-full bg-white px-5 text-sm font-bold transition active:scale-95"
                              >
                                Not yet
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                setPayoutConfirm({ payout, approve: true, note: "" })
                              }
                              className="min-h-[48px] rounded-full bg-teal px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                            >
                              Mark paid…
                            </button>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                setPayoutConfirm({ payout, approve: false, note: "" })
                              }
                              className="min-h-[48px] rounded-full bg-red-50 px-5 text-sm font-bold text-danger-light transition active:scale-95 disabled:opacity-40"
                            >
                              Reject…
                            </button>
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-3xl bg-white p-5 shadow-card" aria-label="Refunds waiting">
                <h2 className="flex items-center gap-2 font-bold">
                  <Receipt size={20} weight="bold" className="text-teal" aria-hidden />
                  Refunds waiting ({refunds.length})
                </h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-light">
                  Card/transfer payments for cancelled deliveries where the
                  refund has not finished. Retry asks Paystack again; it is
                  safe to tap more than once.
                </p>
                {refunds.length === 0 ? (
                  <p className="mt-4 rounded-2xl bg-teal-tint px-4 py-3 text-sm font-semibold text-teal-deep">
                    No refunds are waiting.
                  </p>
                ) : (
                  <ul className="mt-4 space-y-3">
                    {refunds.map((payment) => (
                      <li key={payment.id} className="rounded-3xl border border-teal-input p-4">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <p className="font-bold">
                              {payment.customer_name || "Customer"}
                              {payment.customer_phone
                                ? ` · ${formatNigerianPhone(payment.customer_phone)}`
                                : ""}
                            </p>
                            <p className="mt-0.5 text-xs text-muted-light">
                              {formatDateTime(payment.created_at)} · ref{" "}
                              <span className="tnum">{payment.reference}</span>
                            </p>
                            {payment.failure_reason ? (
                              <p className="mt-1 text-sm text-muted-light">
                                {payment.failure_reason}
                              </p>
                            ) : null}
                          </div>
                          <p className="tnum text-lg font-bold">
                            {formatKobo(payment.amount_kobo)}
                          </p>
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void runAction(async () => {
                              const retried = await retryAdminRefund(payment.id);
                              await loadMoney();
                              return retried.status === "refunded"
                                ? `Refund of ${formatKobo(retried.amount_kobo)} is done.`
                                : `Paystack accepted the refund of ${formatKobo(retried.amount_kobo)}; it will finish shortly.`;
                            })
                          }
                          className="mt-3 min-h-[48px] rounded-full bg-teal px-5 text-sm font-bold text-white transition active:scale-95 disabled:opacity-40"
                        >
                          {busy ? "Retrying…" : "Retry refund"}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="rounded-3xl bg-white p-5 shadow-card" aria-label="Manual cash remittance">
                <h2 className="flex items-center gap-2 font-bold">
                  <Receipt size={20} weight="bold" className="text-teal" aria-hidden />
                  Record cash remittance
                </h2>
                <p className="mt-1 text-sm leading-relaxed text-muted-light">
                  For cash a rider handed to the office. Use the receipt
                  reference once only — recording the same reference again
                  will not double-count.
                </p>
                <form
                  className="mt-4 space-y-3"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const amountKobo = parseNairaToKobo(remittance.amount);
                    const rider = remittance.rider.trim();
                    if (!rider) {
                      setLoadError("Enter the rider phone number or rider ID.");
                      return;
                    }
                    if (amountKobo === null || amountKobo <= 0) {
                      setLoadError("Enter the cash amount in naira, for example 5000 or 5000.50.");
                      return;
                    }
                    if (remittance.reference.trim().length < 3) {
                      setLoadError("Enter the office receipt reference.");
                      return;
                    }
                    const isUuid =
                      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
                        rider
                      );
                    void runAction(async () => {
                      const result = await recordManualRemittance({
                        courierId: isUuid ? rider : undefined,
                        courierPhone: isUuid ? undefined : rider,
                        amountKobo,
                        reference: remittance.reference.trim(),
                        note: remittance.note.trim() || undefined,
                      });
                      setRemittance({ rider: "", amount: "", reference: "", note: "" });
                      return `Recorded ${formatKobo(result.amount_kobo)} cash remittance. Rider now owes ${formatKobo(result.owed_kobo)}.`;
                    });
                  }}
                >
                  <div>
                    <label className="label" htmlFor="remit-rider">
                      Rider phone number or rider ID
                    </label>
                    <input
                      id="remit-rider"
                      value={remittance.rider}
                      onChange={(event) =>
                        setRemittance({ ...remittance, rider: event.target.value })
                      }
                      placeholder="0803 555 0102"
                      className="input-field"
                    />
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <label className="label" htmlFor="remit-amount">
                        Cash received (₦)
                      </label>
                      <input
                        id="remit-amount"
                        value={remittance.amount}
                        onChange={(event) =>
                          setRemittance({ ...remittance, amount: event.target.value })
                        }
                        inputMode="decimal"
                        placeholder="5000"
                        className="input-field tnum"
                      />
                    </div>
                    <div>
                      <label className="label" htmlFor="remit-reference">
                        Receipt reference
                      </label>
                      <input
                        id="remit-reference"
                        value={remittance.reference}
                        onChange={(event) =>
                          setRemittance({ ...remittance, reference: event.target.value })
                        }
                        placeholder="OFFICE-001"
                        className="input-field"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="label" htmlFor="remit-note">
                      Note (optional)
                    </label>
                    <input
                      id="remit-note"
                      value={remittance.note}
                      onChange={(event) =>
                        setRemittance({ ...remittance, note: event.target.value })
                      }
                      placeholder="Cash received at Wuse office"
                      className="input-field"
                    />
                  </div>
                  <button type="submit" disabled={busy} className="btn-primary">
                    {busy ? "Recording…" : "Record remittance"}
                  </button>
                </form>
              </section>
            </div>
          </section>
        )}

        {view === "prices" && (
          <section className="mt-5 animate-fade-up" aria-label="Price rules">
            <div className="rounded-3xl bg-cream p-5">
              <p className="font-bold text-cream-text">
                These rates decide every customer quote.
              </p>
              <p className="mt-1 text-sm leading-relaxed text-muted-light">
                A “Placeholder example” badge means RouteFlow is still using
                the prototype rates for that vehicle — they are not final
                business rates. Saving here creates the real rule and new
                quotes use it immediately. Amounts are in naira; the API
                stores kobo.
              </p>
            </div>
            {priceRules.length === 0 ? (
              <div className="mt-4">
                <EmptyState
                  title="Loading price rules…"
                  body="If this stays here, check that the API is running, then tap Refresh."
                />
              </div>
            ) : (
              <div className="mt-4 grid items-start gap-4 xl:grid-cols-3">
                {priceRules.map((rule) => {
                  const form = priceForms[rule.vehicle_type] ?? priceFormFrom(rule);
                  const setField = (field: keyof PriceForm, value: string) =>
                    setPriceForms((current) => ({
                      ...current,
                      [rule.vehicle_type]: { ...form, [field]: value },
                    }));
                  const fields: {
                    key: keyof PriceForm;
                    label: string;
                    hint: string;
                  }[] = [
                    { key: "base", label: "Base price (₦)", hint: "Charged for every delivery." },
                    { key: "perKm", label: "Per kilometre (₦)", hint: "Multiplied by estimated road distance." },
                    { key: "serviceFee", label: "Service fee (₦)", hint: "Platform fee added to the total." },
                    { key: "minimum", label: "Minimum subtotal (₦)", hint: "Before the service fee is added." },
                  ];
                  return (
                    <form
                      key={rule.vehicle_type}
                      className="rounded-3xl bg-white p-5 shadow-card"
                      onSubmit={(event) => {
                        event.preventDefault();
                        const parsed = {
                          base_kobo: parseNairaToKobo(form.base),
                          per_km_kobo: parseNairaToKobo(form.perKm),
                          service_fee_kobo: parseNairaToKobo(form.serviceFee),
                          minimum_kobo: parseNairaToKobo(form.minimum),
                        };
                        if (Object.values(parsed).some((value) => value === null)) {
                          setLoadError(
                            `Check the ${rule.vehicle_type} amounts. Use naira like 1500 or 1500.50.`
                          );
                          return;
                        }
                        setSavingVehicle(rule.vehicle_type);
                        void runAction(async () => {
                          const saved = await updateAdminPriceRule(rule.vehicle_type, {
                            base_kobo: parsed.base_kobo as number,
                            per_km_kobo: parsed.per_km_kobo as number,
                            // Not shown in this form; keep current values.
                            per_min_kobo: rule.per_min_kobo,
                            service_fee_kobo: parsed.service_fee_kobo as number,
                            minimum_kobo: parsed.minimum_kobo as number,
                            rounding_increment_kobo: rule.rounding_increment_kobo,
                            is_active: true,
                          });
                          await loadPrices(true);
                          return `${saved.vehicle_type} prices saved: base ${formatKobo(saved.base_kobo)}, ${formatKobo(saved.per_km_kobo)}/km, service fee ${formatKobo(saved.service_fee_kobo)}, minimum ${formatKobo(saved.minimum_kobo)}. New quotes use these rates.`;
                        }).finally(() => setSavingVehicle(null));
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <h2 className="flex items-center gap-2 text-lg font-bold capitalize">
                          <Motorcycle size={22} weight="bold" className="text-teal" aria-hidden />
                          {rule.vehicle_type}
                        </h2>
                        {rule.is_default ? (
                          <span className="rounded-full bg-cream px-2.5 py-1 text-xs font-bold text-cream-text">
                            Placeholder example
                          </span>
                        ) : (
                          <span className="rounded-full bg-teal-mint px-2.5 py-1 text-xs font-bold text-teal-deep">
                            Owner-set rate
                          </span>
                        )}
                      </div>
                      <div className="mt-4 space-y-3">
                        {fields.map((field) => (
                          <div key={field.key}>
                            <label
                              className="label"
                              htmlFor={`price-${rule.vehicle_type}-${field.key}`}
                            >
                              {field.label}
                            </label>
                            <input
                              id={`price-${rule.vehicle_type}-${field.key}`}
                              value={form[field.key]}
                              onChange={(event) => setField(field.key, event.target.value)}
                              inputMode="decimal"
                              className="input-field tnum"
                            />
                            <p className="helper">{field.hint}</p>
                          </div>
                        ))}
                      </div>
                      <p className="mt-3 text-xs leading-relaxed text-muted-light">
                        Per-minute charge {formatKobo(rule.per_min_kobo)} and
                        rounding to {formatKobo(rule.rounding_increment_kobo)}{" "}
                        stay as they are — they are not edited here.
                      </p>
                      <button
                        type="submit"
                        disabled={busy || savingVehicle === rule.vehicle_type}
                        className="btn-primary mt-4"
                      >
                        {savingVehicle === rule.vehicle_type
                          ? "Saving…"
                          : `Save ${rule.vehicle_type} prices`}
                      </button>
                    </form>
                  );
                })}
              </div>
            )}
          </section>
        )}

        {view === "incidents" && (
          <section className="mt-5 animate-fade-up" aria-label="Incidents">
            {incidents.length === 0 ? (
              <EmptyState
                title="No incidents reported"
                body="Safety alerts from customers and riders will appear here with their location and delivery. Nothing has been reported yet."
              />
            ) : (
              <ul className="space-y-3">
                {incidents.map((incident) => (
                  <li key={incident.id} className="rounded-3xl bg-white p-5 shadow-card">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-bold">
                          {incident.user_name || "RouteFlow user"} ({incident.user_role})
                          {incident.user_phone
                            ? ` · ${formatNigerianPhone(incident.user_phone)}`
                            : ""}
                        </p>
                        <p className="mt-0.5 text-sm text-muted-light">
                          {formatDateTime(incident.created_at)} · {ageLabel(incident.created_at)}
                          {incident.delivery_id
                            ? ` · delivery ${shortId(incident.delivery_id)}`
                            : ""}
                        </p>
                      </div>
                      <StatusPill status={incident.status} />
                    </div>
                    <p className="mt-3 flex items-start gap-2 text-sm font-semibold">
                      <MapPin size={18} weight="bold" className="mt-0.5 shrink-0 text-teal" aria-hidden />
                      {incident.address ||
                        `${incident.lat.toFixed(5)}, ${incident.lng.toFixed(5)}`}
                    </p>
                    {incident.notes && (
                      <p className="mt-2 rounded-2xl bg-cream p-3.5 text-sm font-semibold text-cream-text">
                        {incident.notes}
                      </p>
                    )}
                    {incident.delivery_id && (
                      <button
                        type="button"
                        onClick={() => {
                          goTo("deliveries");
                          void openDelivery(incident.delivery_id as string);
                        }}
                        className="mt-3 min-h-[48px] rounded-full bg-teal-input px-5 text-sm font-bold text-teal-deep transition hover:bg-teal-mint active:scale-95"
                      >
                        Open delivery
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        <footer className="py-8 text-center text-xs text-muted-light">
          RouteFlow admin · Abuja (FCT) ·{" "}
          <Link href="/" className="font-bold text-teal underline underline-offset-2">
            Customer app
          </Link>
        </footer>
      </main>
    </div>
  );
}

export default function Dashboard() {
  const [state, setState] = useState<
    | { kind: "loading" }
    | { kind: "guest" }
    | { kind: "non-admin"; user: AuthUser }
    | { kind: "admin"; user: AuthUser }
  >({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const tokens = await refreshSession();
        if (!tokens) {
          if (!cancelled) setState({ kind: "guest" });
          return;
        }
        const me = await getMe();
        if (cancelled) return;
        setState(
          me.role === "admin"
            ? { kind: "admin", user: me }
            : { kind: "non-admin", user: me }
        );
      } catch {
        // API unreachable or no session: show sign-in, never mock ops data.
        if (!cancelled) setState({ kind: "guest" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const signOut = async () => {
    await logout();
    setState({ kind: "guest" });
  };

  if (state.kind === "loading") {
    return (
      <main className="flex min-h-dvh items-center justify-center bg-teal-soft px-4">
        <div className="text-center">
          <Logo size={48} />
          <p className="mt-4 text-sm font-semibold text-muted-light">
            Checking your admin session…
          </p>
        </div>
      </main>
    );
  }
  if (state.kind === "admin") {
    return <AdminDashboard user={state.user} onSignOut={() => void signOut()} />;
  }
  return (
    <AdminSignIn
      nonAdminUser={state.kind === "non-admin" ? state.user : null}
      onSignedIn={(user) =>
        setState(
          user.role === "admin"
            ? { kind: "admin", user }
            : { kind: "non-admin", user }
        )
      }
      onSignOut={() => void signOut()}
    />
  );
}
