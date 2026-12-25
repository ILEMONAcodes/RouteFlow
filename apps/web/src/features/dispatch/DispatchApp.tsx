"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import {
  ArrowLeft,
  Bank,
  Bell,
  CalendarBlank,
  Camera,
  Car,
  ChatCircle,
  Check,
  Clock,
  CreditCard,
  Gear,
  House,
  Lightning,
  MapPin,
  Minus,
  Money,
  Motorcycle,
  NavigationArrow,
  Package,
  Phone,
  Plus,
  Receipt,
  ShareNetwork,
  ShieldCheck,
  Star,
  Truck,
  User,
  Wallet,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import { Logo, LogoMark } from "@/components/Logo";
import { AbujaMap } from "@/components/AbujaMap";
import { formatKobo } from "@/lib/money";
import { useLiveQuote } from "@/lib/api/useLiveQuote";
import AuthFlow from "@/features/dispatch/AuthFlow";
import RiderDocuments from "@/features/dispatch/RiderDocuments";
import {
  fetchAuthenticatedBlob,
  formatNigerianPhone,
  getCourierProfile,
  getMe,
  logout,
  refreshSession,
  setCourierAvailability,
  type AuthRole,
  type AuthUser,
  type CourierProfile,
} from "@/lib/api/auth";
import {
  acceptDelivery,
  arriveAtPickup,
  cancelDelivery,
  completeDelivery,
  createDelivery,
  failDelivery,
  getDelivery,
  getMyActiveDelivery,
  hasPhotoKind,
  listAvailableDeliveries,
  packageForItem,
  packageLabel,
  pickupDelivery,
  startTransit,
  uploadDeliveryPhoto,
  DeliveryApiError,
  type AvailableDelivery,
  type Delivery,
} from "@/lib/api/deliveries";
import { useDeliveryLive, useRiderLocationSender } from "@/lib/api/live";
import {
  getCourierEarnings,
  getWallet,
  initializeDeliveryPayment,
  initializeRemittance,
  listMyPayouts,
  paymentStatusLabel,
  requestPayout,
  type CourierEarnings,
  type Payout,
  type Wallet as WalletData,
} from "@/lib/api/payments";
import {
  ITEM_TYPES,
  LANDMARKS,
  PROHIBITED_NOTE,
  RECENT_DELIVERIES,
  RIDER,
  RIDER_REQUESTS,
  VEHICLES,
  resolveArea,
  type PaymentType,
  type RiderRequest,
  type VehicleType,
  type WhoPays,
} from "@/lib/mock/dispatch";

type Stage =
  | "onboarding"
  | "home"
  | "booking"
  | "details"
  | "summary"
  | "finding"
  | "assigned"
  | "tracking"
  | "delivered"
  | "ended";
type Tab = "home" | "deliveries" | "wallet" | "account";
type RiderTab = "requests" | "earnings" | "bookings" | "profile";

const ONBOARDING = [
  {
    title: "Send a parcel across Abuja in a few taps",
    body: "Book a rider, see the price first, and follow your parcel until it arrives.",
  },
  {
    title: "Know the price before you book",
    body: "No hidden charges. Pay by card, transfer, or cash — or let the receiver pay cash when it arrives.",
  },
  {
    title: "Proof it arrived safely",
    body: "The rider takes pickup and delivery photos, the receiver confirms with a code, and you get a receipt for every delivery.",
  },
];

function useCountUp(value: number, duration = 650) {
  const [display, setDisplay] = useState(value);
  const fromRef = useRef(value);
  useEffect(() => {
    const from = fromRef.current;
    if (from === value) return;
    const start = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplay(Math.round(from + (value - from) * eased));
      if (t < 1) raf = requestAnimationFrame(tick);
      else fromRef.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, duration]);
  return display;
}

function Price({ kobo, className = "" }: { kobo: number; className?: string }) {
  const shown = useCountUp(kobo);
  return <span className={`tnum ${className}`}>{formatKobo(shown)}</span>;
}

function StepProgress({ step }: { step: 1 | 2 | 3 }) {
  return (
    <div aria-label={`Step ${step} of 3`}>
      <div className="mb-2 flex items-center justify-between text-xs font-semibold text-muted-light">
        <span>Step {step} of 3</span>
        <span>{step === 1 ? "Route and vehicle" : step === 2 ? "Parcel details" : "Check and book"}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-teal-mint">
        <div
          className="h-full rounded-full bg-teal transition-all duration-500 ease-out"
          style={{ width: `${(step / 3) * 100}%` }}
        />
      </div>
    </div>
  );
}

function BackHeader({
  title,
  onBack,
  step,
}: {
  title: string;
  onBack: () => void;
  step?: 1 | 2 | 3;
}) {
  return (
    <div className="px-5 pb-3 pt-5">
      <div className="mb-4 flex items-center gap-3">
        <button
          type="button"
          onClick={onBack}
          aria-label="Go back"
          className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal-input text-ink transition hover:bg-teal-mint active:scale-95"
        >
          <ArrowLeft size={22} weight="bold" />
        </button>
        <h1 className="text-xl font-bold tracking-tight">{title}</h1>
      </div>
      {step && <StepProgress step={step} />}
    </div>
  );
}

const TRACK_STEPS = ["Rider accepted", "Picked up", "On the way", "Delivered"];

function Timeline({ progress }: { progress: number }) {
  const active = progress >= 1 ? 3 : progress >= 0.45 ? 2 : progress >= 0.18 ? 1 : 0;
  return (
    <ol className="space-y-0" aria-label="Delivery progress">
      {TRACK_STEPS.map((label, i) => {
        const done = i < active || progress >= 1;
        const current = i === active && progress < 1;
        return (
          <li key={label} className="relative flex gap-3 pb-5 last:pb-0">
            {i < TRACK_STEPS.length - 1 && (
              <span
                aria-hidden
                className={`absolute left-[13px] top-7 h-[calc(100%-24px)] w-0.5 rounded ${
                  done ? "bg-teal" : "bg-teal-mint"
                }`}
              />
            )}
            <span
              className={`z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 transition-all duration-500 ${
                done
                  ? "border-teal bg-teal text-white"
                  : current
                    ? "border-teal bg-white text-teal"
                    : "border-teal-mint bg-white text-muted-light"
              }`}
            >
              {done ? <Check size={15} weight="bold" /> : <span className="h-2 w-2 rounded-full bg-current" />}
            </span>
            <span className={`pt-0.5 text-sm ${done || current ? "font-semibold text-ink" : "text-muted-light"}`}>
              {label}
              {current && <span className="ml-2 rounded-full bg-teal-mint px-2 py-0.5 text-xs font-bold text-teal-deep">Now</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function stageForDelivery(delivery: Delivery): Stage {
  switch (delivery.status) {
    case "requested":
      return "finding";
    case "assigned":
      return "assigned";
    case "picked_up":
    case "in_transit":
      return "tracking";
    case "delivered":
      return "delivered";
    default:
      return "ended";
  }
}

function progressForDelivery(delivery: Delivery | null): number {
  switch (delivery?.status) {
    case "assigned":
      return 0.05;
    case "picked_up":
      return 0.35;
    case "in_transit":
      return 0.65;
    case "delivered":
      return 1;
    default:
      return 0;
  }
}

function initialsOf(name: string): string {
  return name
    .split(" ")
    .map((part) => part[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase() || "RF";
}

/**
 * Convert the schedule chips (Today/Tomorrow/Saturday + a time label) to an
 * ISO datetime. Times are Africa/Lagos wall time (UTC+1, no daylight
 * saving). Returns null when the chosen slot is already in the past.
 */
function scheduledForIso(day: string, timeLabel: string): string | null {
  const match = timeLabel.match(/^(\d{1,2}):(\d{2})\s*(am|pm)$/i);
  if (!match) return null;
  let hour = Number(match[1]) % 12;
  if (match[3].toLowerCase() === "pm") hour += 12;
  const minute = Number(match[2]);

  // Current date in Lagos, regardless of the device timezone.
  const lagosNow = new Date(Date.now() + 60 * 60 * 1000);
  const base = new Date(
    Date.UTC(lagosNow.getUTCFullYear(), lagosNow.getUTCMonth(), lagosNow.getUTCDate())
  );
  let addDays = 0;
  if (day === "Tomorrow") addDays = 1;
  if (day === "Saturday") {
    addDays = (6 - base.getUTCDay() + 7) % 7;
  }
  const lagosWall = Date.UTC(
    base.getUTCFullYear(),
    base.getUTCMonth(),
    base.getUTCDate() + addDays,
    hour,
    minute
  );
  const utcMs = lagosWall - 60 * 60 * 1000;
  if (utcMs <= Date.now()) {
    // A Saturday slot earlier today means next Saturday; Today/Tomorrow
    // slots in the past are a user error the caller reports.
    if (day === "Saturday") return new Date(utcMs + 7 * 24 * 60 * 60 * 1000).toISOString();
    return null;
  }
  return new Date(utcMs).toISOString();
}

function formatLagosDateTime(iso: string): string {
  return new Intl.DateTimeFormat("en-NG", {
    timeZone: "Africa/Lagos",
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(iso));
}


/**
 * A real delivery photo. S3 photos arrive as short-lived signed https
 * URLs; local-storage photos are fetched with auth and shown as blobs.
 * Missing/failed photos say so plainly instead of showing a fake image.
 */
function DeliveryPhoto({
  url,
  label,
  emptyText,
}: {
  url: string | null;
  label: string;
  emptyText: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
    if (!url) {
      setSrc(null);
      return;
    }
    if (url.startsWith("http")) {
      setSrc(url);
      return;
    }
    let cancelled = false;
    let objectUrl: string | null = null;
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

  return (
    <div className="overflow-hidden rounded-3xl bg-teal-input text-center">
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={label} className="h-[104px] w-full object-cover" />
      ) : (
        <div className="flex min-h-[104px] flex-col items-center justify-center gap-2 p-4">
          <Package size={30} className="text-teal" aria-hidden />
          <span className="text-xs font-bold">{label}</span>
          <span className="text-xs text-muted-light">
            {failed ? "Photo could not be loaded" : emptyText}
          </span>
        </div>
      )}
      {src && <p className="px-3 py-2 text-xs font-bold">{label}</p>}
    </div>
  );
}

export default function DispatchApp() {
  const [mode, setMode] = useState<"customer" | "rider">("customer");
  const [stage, setStage] = useState<Stage>("onboarding");
  const [tab, setTab] = useState<Tab>("home");
  const [slide, setSlide] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const [offline, setOffline] = useState(false);

  const [scheduled, setScheduled] = useState(false);
  const [scheduleDay, setScheduleDay] = useState("Today");
  const [scheduleTime, setScheduleTime] = useState("2:00 pm");
  const [pickup, setPickup] = useState("Wuse Market");
  const [dropoff, setDropoff] = useState("");
  const [vehicle, setVehicle] = useState<VehicleType>("bike");
  const [routeError, setRouteError] = useState("");

  const [item, setItem] = useState("Pharmacy items");
  const [quantity, setQuantity] = useState(1);
  const [whoPays, setWhoPays] = useState<WhoPays>("me");
  const [payment, setPayment] = useState<PaymentType>("card");
  // Goods cash the rider collects for the sender/shop (COD only), typed
  // in naira. Kept separate from the delivery fee everywhere.
  const [codAmount, setCodAmount] = useState("");
  const [paymentEmail, setPaymentEmail] = useState("");
  const [paying, setPaying] = useState(false);
  const [paymentError, setPaymentError] = useState("");
  const [receiver, setReceiver] = useState("");
  const [receiverPhone, setReceiverPhone] = useState("");
  const [gate, setGate] = useState("");
  const [photoName, setPhotoName] = useState("");
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string | null>(null);
  const [parcelPhotoNote, setParcelPhotoNote] = useState("");
  const [parcelPhotoBusy, setParcelPhotoBusy] = useState(false);
  const [parcelPhotoFailed, setParcelPhotoFailed] = useState(false);
  const [riderLocation, setRiderLocation] = useState<{
    lat: number;
    lng: number;
  } | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const [rating, setRating] = useState(0);

  const [activeDelivery, setActiveDelivery] = useState<Delivery | null>(null);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");
  const [pollError, setPollError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const idempotencyKeyRef = useRef<string | null>(null);

  const [user, setUser] = useState<AuthUser | null>(null);
  const [courierProfile, setCourierProfile] = useState<CourierProfile | null>(null);
  const [authOpen, setAuthOpen] = useState<{ role: AuthRole; returnTo: Stage | "rider" } | null>(null);

  // If the signed-in customer already has a delivery running, put them
  // straight back on its tracking screen.
  const resumeActiveDelivery = async (): Promise<boolean> => {
    try {
      const active = await getMyActiveDelivery();
      if (!active) return false;
      setActiveDelivery(active);
      setPickup(active.pickup_address);
      setDropoff(active.dropoff_address);
      setReceiver(active.receiver_name);
      setStage(stageForDelivery(active));
      return true;
    } catch {
      return false;
    }
  };

  // Restore the session from the httpOnly refresh cookie. Signed-out and
  // API-offline both land in guest browsing; nothing blocks on this.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const tokens = await refreshSession();
        if (!tokens || cancelled) return;
        const me = await getMe();
        if (cancelled) return;
        setUser(me);
        if (me.role === "courier") {
          setCourierProfile(await getCourierProfile().catch(() => null));
          if (!cancelled) setMode("rider");
        } else if (me.role === "customer") {
          await resumeActiveDelivery();
        }
      } catch {
        // Guest browsing still works when the API is unreachable.
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openAuth = (role: AuthRole, returnTo: Stage | "rider") =>
    setAuthOpen({ role, returnTo });

  const handleAuthComplete = (signedIn: AuthUser, profile: CourierProfile | null) => {
    setUser(signedIn);
    setCourierProfile(profile);
    const returnTo = authOpen?.returnTo ?? "home";
    setAuthOpen(null);
    if (signedIn.role === "courier") {
      setMode("rider");
      setToast(
        profile?.status === "approved"
          ? "Welcome back. You can go online when you are ready."
          : "You are signed in. Your rider account is waiting for approval."
      );
      return;
    }
    setMode("customer");
    void resumeActiveDelivery().then((resumed) => {
      if (resumed) {
        setToast("Welcome back. Here is your delivery in progress.");
        return;
      }
      if (returnTo === "summary") {
        setStage("summary");
        setToast("You are signed in. Check the details and request your rider.");
      } else {
        setStage("home");
        setTab("home");
        setToast(`Welcome${signedIn.full_name ? `, ${signedIn.full_name}` : ""}.`);
      }
    });
  };

  const handleSignOut = async () => {
    await logout();
    setActiveDelivery(null);
    setPhotoFile(null);
    setPhotoName("");
    setParcelPhotoNote("");
    setRiderLocation(null);
    idempotencyKeyRef.current = null;
    setUser(null);
    setCourierProfile(null);
    setMode("customer");
    setStage("onboarding");
    setTab("home");
    setToast("You have signed out.");
  };

  const liveQuote = useLiveQuote({
    pickup,
    dropoff,
    vehicle,
    speed: scheduled ? "scheduled" : "standard",
    enabled: mode === "customer" && ["booking", "details", "summary"].includes(stage),
  });
  const quote = liveQuote.quote;

  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    setOffline(!navigator.onLine);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);

  useEffect(() => {
    if (!photoFile) {
      setPhotoPreview(null);
      return;
    }
    const url = URL.createObjectURL(photoFile);
    setPhotoPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photoFile]);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 3400);
    return () => clearTimeout(id);
  }, [toast]);

  const activeDeliveryId = activeDelivery?.id;
  const activeDeliveryStatus = activeDelivery?.status;

  // Seed the map marker from the polling fallback position whenever a
  // fresh delivery payload carries one.
  const courierLocationUpdatedAt = activeDelivery?.courier_location?.updated_at;
  useEffect(() => {
    const location = activeDelivery?.courier_location;
    if (location) setRiderLocation({ lat: location.lat, lng: location.lng });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeDeliveryId, courierLocationUpdatedAt]);

  const refreshActiveDelivery = async () => {
    if (!activeDeliveryId) return;
    try {
      const fresh = await getDelivery(activeDeliveryId);
      setPollError("");
      setActiveDelivery(fresh);
      setStage(stageForDelivery(fresh));
    } catch {
      setPollError("Connection problem. We are still trying to update your delivery.");
    }
  };

  // Live status + rider location over WebSocket. Events are hints: on
  // status change or reconnect we refetch the delivery (server truth),
  // and the safety poll below keeps running at a relaxed rate.
  const live = useDeliveryLive({
    deliveryId: activeDeliveryId ?? null,
    enabled:
      mode === "customer" &&
      Boolean(user) &&
      Boolean(activeDeliveryId) &&
      ["finding", "assigned", "tracking"].includes(stage) &&
      !["delivered", "cancelled", "expired", "failed"].includes(
        activeDeliveryStatus ?? ""
      ),
    onStatus: () => void refreshActiveDelivery(),
    onLocation: (event) => setRiderLocation({ lat: event.lat, lng: event.lng }),
    onReconnect: () => void refreshActiveDelivery(),
  });
  const liveConnected = live.state === "connected";

  // Safety poll: every 5 seconds when the socket is down, relaxed to
  // 20 seconds while live events are flowing. Repeated failures back
  // off and say so plainly.
  useEffect(() => {
    if (!activeDeliveryId || mode !== "customer") return;
    if (!["finding", "assigned", "tracking"].includes(stage)) return;
    if (
      !activeDeliveryStatus ||
      ["delivered", "cancelled", "expired", "failed"].includes(activeDeliveryStatus)
    )
      return;
    const interval = liveConnected ? 20000 : 5000;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let errors = 0;
    const poll = async () => {
      try {
        const fresh = await getDelivery(activeDeliveryId);
        if (cancelled) return;
        errors = 0;
        setPollError("");
        setActiveDelivery(fresh);
        setStage(stageForDelivery(fresh));
        if (["requested", "assigned", "picked_up", "in_transit"].includes(fresh.status)) {
          timer = setTimeout(poll, interval);
        }
      } catch {
        if (cancelled) return;
        errors += 1;
        setPollError("Connection problem. We are still trying to update your delivery.");
        timer = setTimeout(poll, Math.min(30000, interval * 2 ** errors));
      }
    };
    timer = setTimeout(poll, interval);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [activeDeliveryId, activeDeliveryStatus, stage, mode, liveConnected]);

  // Parcel photo uploads after the booking lands, so a photo failure
  // never blocks or undoes a real delivery.
  const uploadParcelPhoto = async (deliveryId: string, file: File) => {
    setParcelPhotoBusy(true);
    setParcelPhotoFailed(false);
    setParcelPhotoNote("Uploading your parcel photo…");
    try {
      const updated = await uploadDeliveryPhoto(deliveryId, "parcel", file);
      setActiveDelivery((current) =>
        current?.id === deliveryId ? updated : current
      );
      setParcelPhotoNote("Parcel photo saved. The rider can see it at pickup.");
    } catch (error) {
      setParcelPhotoFailed(true);
      setParcelPhotoNote(
        error instanceof Error
          ? `Parcel photo did not upload: ${error.message}`
          : "Parcel photo did not upload. Your booking is still live."
      );
    } finally {
      setParcelPhotoBusy(false);
    }
  };

  const startBooking = (isScheduled: boolean) => {
    setScheduled(isScheduled);
    setRouteError("");
    setCreateError("");
    idempotencyKeyRef.current = null;
    setStage("booking");
  };

  const submitRoute = () => {
    if (!pickup.trim()) return setRouteError("Tell us where we should pick it up.");
    if (!dropoff.trim()) return setRouteError("Tell us where it is going. A landmark is fine, for example Banex or Berger.");
    if (pickup.trim().toLowerCase() === dropoff.trim().toLowerCase())
      return setRouteError("Pickup and delivery places look the same. Please check them.");
    if (liveQuote.isOutsideFct)
      return setRouteError("We only operate within Abuja (FCT).");
    setRouteError("");
    setStage("details");
  };

  const submitDetails = () => {
    const next: Record<string, string> = {};
    if (!item) next.item = "Choose what you are sending.";
    if (receiver.trim().length < 2) next.receiver = "Add the name of the person receiving it.";
    if (receiverPhone.replace(/\D/g, "").length < 10)
      next.phone = "Add a valid phone number, for example 0803 555 0142.";
    if (payment === "cod" && codAmount.trim()) {
      const goods = Number(codAmount.replace(/[,\s]/g, ""));
      if (!Number.isFinite(goods) || goods < 0 || goods > 2_000_000)
        next.cod = "Cash to collect must be between ₦0 and ₦2,000,000.";
    }
    setErrors(next);
    if (Object.keys(next).length === 0) setStage("summary");
  };

  const codAmountKobo = () => {
    if (payment !== "cod" || !codAmount.trim()) return 0;
    const goods = Number(codAmount.replace(/[,\s]/g, ""));
    return Number.isFinite(goods) && goods > 0 ? Math.round(goods * 100) : 0;
  };

  // Send the customer to Paystack checkout for an existing unpaid
  // card/transfer delivery. On failure the delivery stays unpaid and
  // the finding screen shows Pay now / Cancel — never a fake payment.
  const payForDelivery = async (delivery: Delivery): Promise<boolean> => {
    setPaying(true);
    setPaymentError("");
    try {
      const email = paymentEmail.trim() || user?.email || undefined;
      const checkout = await initializeDeliveryPayment({
        deliveryId: delivery.id,
        email,
      });
      window.location.href = checkout.authorization_url;
      return true;
    } catch (error) {
      setPaymentError(
        error instanceof Error
          ? error.message
          : "We could not start payment. Try again, or cancel and book with cash on delivery."
      );
      setPaying(false);
      return false;
    }
  };

  const requestRider = async () => {
    if (!user) {
      // Booking details stay in state; sign-in returns to this summary.
      openAuth("customer", "summary");
      return;
    }
    if (user.role !== "customer") {
      setToast("You are signed in as a rider. Sign out first to book as a customer.");
      return;
    }
    if (creating || paying) return;
    if (payment !== "cod" && !user.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(paymentEmail.trim())) {
      setCreateError("Add your email for the Paystack receipt, then tap Pay again.");
      return;
    }

    const pickupArea = resolveArea(pickup);
    const dropoffArea = resolveArea(dropoff);
    if (!pickupArea || !dropoffArea) {
      setCreateError(
        "We could not place one of those addresses yet. Use a known Abuja area or landmark, for example Wuse Market or Banex Plaza, Wuse 2."
      );
      return;
    }
    let scheduledFor: string | undefined;
    if (scheduled) {
      const iso = scheduledForIso(scheduleDay, scheduleTime);
      if (!iso) {
        setCreateError("That pickup time has already passed. Choose a later time.");
        return;
      }
      scheduledFor = iso;
    }

    // One key per booking attempt, reused on retry so a lost response
    // cannot create two deliveries.
    if (!idempotencyKeyRef.current) {
      idempotencyKeyRef.current =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `booking-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    }

    setCreating(true);
    setCreateError("");
    try {
      const pkg = packageForItem(item);
      const delivery = await createDelivery(
        {
          pickup_lat: pickupArea.lat,
          pickup_lng: pickupArea.lng,
          pickup_address: pickup.trim(),
          dropoff_lat: dropoffArea.lat,
          dropoff_lng: dropoffArea.lng,
          dropoff_address: dropoff.trim(),
          vehicle_type: vehicle,
          speed: scheduled ? "scheduled" : "standard",
          ...(scheduledFor ? { scheduled_for: scheduledFor } : {}),
          package_type: pkg.package_type,
          quantity,
          fragile: pkg.fragile,
          receiver_name: receiver.trim(),
          receiver_phone: receiverPhone.trim(),
          ...(gate.trim() ? { gate_instruction: gate.trim() } : {}),
          who_pays: whoPays === "me" ? "sender" : "receiver",
          payment_method: payment === "cod" ? "cash_on_delivery" : payment,
          cod_amount_kobo: codAmountKobo(),
        },
        idempotencyKeyRef.current
      );
      setActiveDelivery(delivery);
      setRating(0);
      setPollError("");
      setPaymentError("");
      setRiderLocation(null);
      setStage(stageForDelivery(delivery));
      if (delivery.payment_method === "card" || delivery.payment_method === "transfer") {
        // Upload the parcel photo before leaving for Paystack; a photo
        // failure never blocks payment or the booking.
        if (photoFile) await uploadParcelPhoto(delivery.id, photoFile);
        await payForDelivery(delivery);
      } else if (photoFile) {
        void uploadParcelPhoto(delivery.id, photoFile);
      }
    } catch (error) {
      // Already-active means an earlier attempt did land; resume it
      // instead of showing a dead end.
      if (error instanceof DeliveryApiError && error.kind === "conflict") {
        const resumed = await resumeActiveDelivery();
        if (resumed) {
          setToast("You already have a delivery in progress. Here it is.");
          return;
        }
      }
      setCreateError(
        error instanceof Error
          ? error.message
          : "We could not book your rider. Check your network and try again."
      );
    } finally {
      setCreating(false);
    }
  };

  const cancelActiveDelivery = async () => {
    if (!activeDelivery || cancelling) return;
    setCancelling(true);
    try {
      const updated = await cancelDelivery(activeDelivery.id, "Customer cancelled in the app");
      setActiveDelivery(updated);
      idempotencyKeyRef.current = null;
      setStage(stageForDelivery(updated));
      setToast(
        updated.payment_status === "refund_pending"
          ? "Delivery cancelled. Your refund is being processed."
          : updated.payment_status === "refunded"
            ? "Delivery cancelled and refunded."
            : "Delivery cancelled. You have not been charged in the app."
      );
    } catch (error) {
      setToast(
        error instanceof Error
          ? error.message
          : "We could not cancel just now. Try again in a moment."
      );
    } finally {
      setCancelling(false);
    }
  };

  const vehicleIcon = (id: VehicleType, size = 34) =>
    id === "bike" ? (
      <Motorcycle size={size} weight="regular" aria-hidden />
    ) : id === "car" ? (
      <Car size={size} weight="regular" aria-hidden />
    ) : (
      <Truck size={size} weight="regular" aria-hidden />
    );

  const etaMins = activeDelivery?.duration_min ?? quote.etaMins[1];

  return (
    <div className="min-h-dvh bg-teal-soft lg:flex lg:items-center lg:justify-center lg:gap-14 lg:p-8">
      {/* Desktop side panel */}
      <aside className="hidden max-w-md lg:block">
        <Logo size={52} />
        <h1 className="mt-8 text-4xl font-bold leading-tight tracking-tight text-ink">
          Dispatch for Abuja shops and customers.
        </h1>
        <p className="mt-4 text-base leading-relaxed text-muted-light">
          Book a rider in a few taps, see the price first, and follow your parcel
          from pickup to the receiver code. Sign-in, prices, and deliveries
          connect to the API when it is running; only the desktop
          dashboard is still example data.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => setMode("customer")}
            className={`min-h-[48px] rounded-full px-5 text-sm font-semibold transition active:scale-[0.97] ${
              mode === "customer" ? "bg-teal text-white" : "bg-white text-teal-deep hover:bg-teal-mint"
            }`}
          >
            Customer app
          </button>
          <button
            type="button"
            onClick={() => setMode("rider")}
            className={`min-h-[48px] rounded-full px-5 text-sm font-semibold transition active:scale-[0.97] ${
              mode === "rider" ? "bg-teal text-white" : "bg-white text-teal-deep hover:bg-teal-mint"
            }`}
          >
            Rider app
          </button>
          <Link
            href="/dashboard"
            className="flex min-h-[48px] items-center rounded-full bg-ink px-5 text-sm font-semibold text-white transition hover:bg-teal-deep active:scale-[0.97]"
          >
            Open desktop dashboard
          </Link>
        </div>
        <ul className="mt-10 space-y-3 text-sm text-muted-light">
          {[
            "Instant and scheduled delivery, bike, car, or van",
            "Pickup and receiver codes on every delivery",
            "Card, transfer, or cash on delivery",
          ].map((line) => (
            <li key={line} className="flex items-start gap-2.5">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-teal text-white">
                <Check size={12} weight="bold" />
              </span>
              {line}
            </li>
          ))}
        </ul>
      </aside>

      {/* Phone frame */}
      <div className="relative mx-auto flex h-dvh w-full max-w-[430px] flex-col overflow-hidden bg-white lg:mx-0 lg:h-[min(932px,94dvh)] lg:rounded-[40px] lg:border lg:border-teal-mint lg:shadow-phone">
        {offline && (
          <div role="status" className="z-40 flex items-center gap-2 bg-cream px-5 py-3 text-sm font-semibold text-cream-text">
            <WarningCircle size={20} weight="bold" aria-hidden />
            You are offline. We will keep your details and retry when network returns.
          </div>
        )}

        {authOpen ? (
          <AuthFlow
            initialRole={authOpen.role}
            onClose={() => setAuthOpen(null)}
            onComplete={handleAuthComplete}
          />
        ) : mode === "rider" ? (
          <RiderMode
            onExit={() => setMode("customer")}
            showToast={setToast}
            vehicleIcon={vehicleIcon}
            user={user}
            courierProfile={courierProfile}
            onSignIn={() => openAuth("courier", "rider")}
            onSignOut={handleSignOut}
            onProfileChange={setCourierProfile}
          />
        ) : stage === "onboarding" ? (
          <section className="relative flex flex-1 flex-col overflow-hidden bg-teal-deep">
            <Image
              src="/images/abuja-hero.webp"
              alt="A RouteFlow rider handing a parcel to a customer in Abuja, with Aso Rock in the background"
              fill
              priority
              sizes="(max-width: 430px) 100vw, 430px"
              className="object-cover object-center"
            />
            <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/25 to-black/10" />
            <div className="relative z-10 flex items-center justify-between px-6 pt-7">
              <Logo size={42} tone="white" />
              <button
                type="button"
                onClick={() => setMode("rider")}
                className="min-h-[44px] rounded-full bg-white/15 px-4 text-sm font-semibold text-white backdrop-blur transition hover:bg-white/25 active:scale-95"
              >
                I am a rider
              </button>
            </div>
            <div className="relative z-10 mt-auto px-6 pb-8 text-white">
              <div key={slide} className="animate-fade-up">
                <h1 className="text-[32px] font-bold leading-[1.12] tracking-tight">
                  {ONBOARDING[slide].title}
                </h1>
                <p className="mt-3 max-w-[320px] text-base leading-relaxed text-white/85">
                  {ONBOARDING[slide].body}
                </p>
              </div>
              <div className="mt-6 flex items-center gap-2" role="tablist" aria-label="Onboarding slides">
                {ONBOARDING.map((_, i) => (
                  <button
                    key={i}
                    type="button"
                    role="tab"
                    aria-selected={slide === i}
                    aria-label={`Slide ${i + 1}`}
                    onClick={() => setSlide(i)}
                    className={`h-2 rounded-full transition-all duration-300 ${
                      slide === i ? "w-8 bg-white" : "w-2 bg-white/45 hover:bg-white/70"
                    }`}
                  />
                ))}
              </div>
              <button
                type="button"
                onClick={() => {
                  setStage("home");
                  setTab("home");
                }}
                className="btn-primary mt-6 shadow-card"
              >
                Get started
              </button>
              <p className="mt-4 text-center text-sm text-white/85">
                Have an account already?{" "}
                <button
                  type="button"
                  className="min-h-[44px] font-bold text-white underline underline-offset-4"
                  onClick={() => (user ? setStage("home") : openAuth("customer", "home"))}
                >
                  Sign in
                </button>
              </p>
            </div>
          </section>
        ) : stage === "home" ? (
          <>
            <main className="scrollbar-hide flex-1 overflow-y-auto px-5 pb-6 pt-6">
              {tab === "home" && (
                <div className="animate-fade-up">
                  <header className="flex items-start justify-between gap-3">
                    <div>
                      <Logo size={34} />
                      <p className="mt-5 text-sm text-muted-light">{user ? "Welcome back," : "Welcome,"}</p>
                      <h1 className="text-xl font-bold tracking-tight">
                        {user ? user.full_name || "RouteFlow customer" : "Guest"}
                      </h1>
                      <p className="mt-1 flex items-center gap-1 text-sm text-muted-light">
                        <MapPin size={16} weight="fill" className="text-teal" aria-hidden />
                        Wuse, Abuja
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        aria-label="Notifications"
                        onClick={() =>
                          setToast(
                            activeDelivery
                              ? "Your delivery status updates on the tracking screen every few seconds."
                              : "No new updates. Book a delivery and updates will show here."
                          )
                        }
                        className="relative flex h-12 w-12 items-center justify-center rounded-full bg-teal-input transition hover:bg-teal-mint active:scale-95"
                      >
                        <Bell size={22} aria-hidden />
                        {activeDelivery && (
                          <span aria-hidden className="absolute right-3 top-3 h-2.5 w-2.5 rounded-full bg-danger-light ring-2 ring-white" />
                        )}
                      </button>
                      <span aria-hidden className="flex h-12 w-12 items-center justify-center rounded-full bg-teal-mint text-sm font-bold text-teal-deep">
                        {user?.full_name
                          ? user.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase()
                          : "G"}
                      </span>
                    </div>
                  </header>

                  <div className="mt-5 grid grid-cols-2 gap-2 rounded-full bg-teal-input p-1.5" role="group" aria-label="Choose app mode">
                    {(["customer", "rider"] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        aria-pressed={mode === m}
                        onClick={() => setMode(m)}
                        className={`min-h-[44px] rounded-full text-sm font-semibold capitalize transition active:scale-[0.98] ${
                          mode === m ? "bg-teal text-white shadow-card" : "text-teal-deep hover:bg-teal-mint"
                        }`}
                      >
                        {m === "customer" ? "Send a parcel" : "I am a rider"}
                      </button>
                    ))}
                  </div>

                  {activeDelivery && (
                    <button
                      type="button"
                      onClick={() => setStage(stageForDelivery(activeDelivery))}
                      className="mt-5 w-full rounded-3xl bg-cream p-5 text-left shadow-card transition hover:brightness-[0.99] active:scale-[0.99]"
                    >
                      <span className="flex items-center justify-between gap-3">
                        <span className="text-sm font-bold text-cream-text">1 delivery in progress</span>
                        <span className="rounded-full bg-white px-2.5 py-1 text-xs font-bold text-cream-text">
                          {activeDelivery.status === "requested"
                            ? "Finding rider"
                            : activeDelivery.status === "assigned"
                              ? "Rider assigned"
                              : activeDelivery.status === "picked_up"
                                ? "Picked up"
                                : "On the way"}
                        </span>
                      </span>
                      <span className="mt-2 block text-base font-bold text-ink">
                        {packageLabel(activeDelivery.package_type)} · {formatKobo(activeDelivery.total_kobo)}
                      </span>
                      <span className="mt-1 block text-sm text-muted-light">
                        {activeDelivery.pickup_address} to {activeDelivery.dropoff_address}
                      </span>
                      <span className="mt-3 flex items-center gap-1.5 text-sm font-bold text-teal">
                        <Clock size={18} weight="bold" aria-hidden />
                        Tap to track your delivery
                      </span>
                    </button>
                  )}

                  <h2 className="mt-7 text-lg font-bold">What would you like to do?</h2>
                  <button
                    type="button"
                    onClick={() => startBooking(false)}
                    className="group mt-3 w-full overflow-hidden rounded-3xl bg-teal-mint p-5 text-left transition hover:bg-[#c9e4e4] active:scale-[0.99]"
                  >
                    <span className="flex items-start justify-between">
                      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-teal text-white">
                        <Lightning size={26} weight="fill" aria-hidden />
                      </span>
                      <Motorcycle size={64} className="text-teal/25 transition-transform duration-300 group-hover:translate-x-1" aria-hidden />
                    </span>
                    <span className="mt-3 block text-lg font-bold text-teal-deep">Instant Delivery</span>
                    <span className="mt-1 block text-sm leading-relaxed text-teal-deep/80">
                      Rider comes now and takes only your parcel, straight to the receiver.
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => startBooking(true)}
                    className="group mt-3 w-full rounded-3xl border-2 border-teal-input bg-white p-5 text-left transition hover:border-teal-mint active:scale-[0.99]"
                  >
                    <span className="flex items-start justify-between">
                      <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-teal-input text-teal">
                        <CalendarBlank size={26} weight="bold" aria-hidden />
                      </span>
                      <Clock size={56} className="text-teal/15 transition-transform duration-300 group-hover:rotate-6" aria-hidden />
                    </span>
                    <span className="mt-3 block text-lg font-bold">Schedule Delivery</span>
                    <span className="mt-1 block text-sm leading-relaxed text-muted-light">
                      Choose a day and time. We will send a rider then.
                    </span>
                  </button>

                  <div className="mt-7 flex items-center justify-between">
                    <h2 className="text-lg font-bold">Recent deliveries <span className="text-sm font-semibold text-muted-light">(examples)</span></h2>
                    <button type="button" onClick={() => setTab("deliveries")} className="min-h-[44px] text-sm font-bold text-teal">
                      See all
                    </button>
                  </div>
                  <ul className="mt-2 divide-y divide-teal-input">
                    {RECENT_DELIVERIES.map((d) => (
                      <li key={d.id} className="flex items-center gap-3 py-4">
                        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-teal-soft text-teal">
                          <Package size={22} aria-hidden />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-bold">
                            {d.from} to {d.to}
                          </span>
                          <span className="block text-xs text-muted-light">
                            {d.item} · {d.when} · {formatKobo(d.priceKobo)}
                          </span>
                        </span>
                        <button
                          type="button"
                          className="chip shrink-0"
                          onClick={() => {
                            setPickup(d.from);
                            setDropoff(d.to);
                            setItem(d.item);
                            startBooking(false);
                          }}
                        >
                          Send again
                        </button>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-2 flex items-center gap-2 rounded-2xl bg-teal-soft p-4 text-sm text-teal-deep">
                    <ShieldCheck size={22} weight="bold" className="shrink-0 text-teal" aria-hidden />
                    We only operate within Abuja (FCT) for now, so riders can reach you fast.
                  </p>
                </div>
              )}

              {tab === "deliveries" && (
                <div className="animate-fade-up">
                  <h1 className="text-xl font-bold">Your deliveries</h1>
                  <p className="mt-1 text-sm text-muted-light">Track current deliveries and repeat past ones.</p>
                  {activeDelivery ? (
                    <button
                      type="button"
                      onClick={() => setStage(stageForDelivery(activeDelivery))}
                      className="mt-5 w-full rounded-3xl bg-cream p-5 text-left"
                    >
                      <span className="text-sm font-bold text-cream-text">
                        In progress · {activeDelivery.status.replace("_", " ")}
                      </span>
                      <span className="mt-1 block font-bold">
                        {activeDelivery.pickup_address} to {activeDelivery.dropoff_address}
                      </span>
                      <span className="text-sm text-muted-light">
                        {packageLabel(activeDelivery.package_type)} · {formatKobo(activeDelivery.total_kobo)} · Tap to track
                      </span>
                    </button>
                  ) : (
                    <div className="mt-5 rounded-3xl bg-teal-input p-5">
                      <p className="font-bold">No delivery in progress</p>
                      <p className="mt-1 text-sm text-muted-light">
                        When you book a rider, your live delivery will show here.
                      </p>
                    </div>
                  )}
                  <p className="helper mt-5">Example past deliveries:</p>
                  <ul className="mt-4 space-y-3">
                    {RECENT_DELIVERIES.map((d) => (
                      <li key={d.id} className="flex items-center gap-3 rounded-3xl bg-teal-input p-4">
                        <Package size={24} className="shrink-0 text-teal" aria-hidden />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-bold">{d.from} to {d.to}</span>
                          <span className="block text-xs text-muted-light">{d.id} · Delivered · {d.when}</span>
                        </span>
                        <span className="tnum text-sm font-bold">{formatKobo(d.priceKobo)}</span>
                      </li>
                    ))}
                  </ul>
                  <button type="button" className="btn-primary mt-6" onClick={() => startBooking(false)}>
                    Send a new parcel
                  </button>
                </div>
              )}

              {tab === "wallet" && (
                <div className="animate-fade-up">
                  <h1 className="text-xl font-bold">Wallet</h1>
                  <p className="mb-5 mt-1 text-sm text-muted-light">
                    Your payments and any money RouteFlow owes you.
                  </p>
                  <WalletPanel
                    user={user}
                    variant="customer"
                    onSignIn={() => openAuth("customer", "home")}
                  />
                </div>
              )}

              {tab === "account" && (
                <div className="animate-fade-up">
                  <h1 className="text-xl font-bold">Account</h1>
                  {user ? (
                    <div className="mt-5 flex items-center gap-4 rounded-3xl bg-teal-soft p-5">
                      <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-teal text-base font-bold text-white">
                        {user.full_name
                          ? user.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase()
                          : "RF"}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate font-bold">{user.full_name || "RouteFlow customer"}</span>
                        <span className="tnum block text-sm text-muted-light">
                          {formatNigerianPhone(user.phone)} · {user.role === "courier" ? "Rider" : "Customer"}
                        </span>
                        {user.email && <span className="block truncate text-sm text-muted-light">{user.email}</span>}
                      </span>
                    </div>
                  ) : (
                    <div className="mt-5 rounded-3xl bg-teal-soft p-5">
                      <p className="font-bold">You are browsing as a guest</p>
                      <p className="mt-1 text-sm leading-relaxed text-muted-light">
                        Sign in with your phone number to book a rider and keep your delivery history.
                      </p>
                      <button type="button" className="btn-primary mt-4" onClick={() => openAuth("customer", "home")}>
                        Sign in with phone number
                      </button>
                    </div>
                  )}
                  <ul className="mt-5 space-y-2">
                    {[
                      { icon: MapPin, label: "Saved places", note: "Shop, home, and frequent receivers" },
                      { icon: CreditCard, label: "Payment methods", note: "Card, transfer, and cash on delivery" },
                      { icon: Bell, label: "Notifications", note: "Delivery updates by app, SMS, and WhatsApp" },
                      { icon: Gear, label: "Settings", note: "Language, privacy, and account" },
                    ].map(({ icon: Icon, label, note }) => (
                      <li key={label}>
                        <button
                          type="button"
                          onClick={() => setToast(`${label} will open here in the full app.`)}
                          className="flex min-h-[64px] w-full items-center gap-4 rounded-2xl px-3 text-left transition hover:bg-teal-input active:scale-[0.99]"
                        >
                          <Icon size={24} className="shrink-0 text-teal" aria-hidden />
                          <span>
                            <span className="block text-sm font-bold">{label}</span>
                            <span className="block text-xs text-muted-light">{note}</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                  <Link href="/dashboard" className="btn-secondary mt-5">
                    Open desktop dashboard
                  </Link>
                  {user && (
                    <button type="button" className="btn-secondary mt-3" onClick={handleSignOut}>
                      Sign out
                    </button>
                  )}
                </div>
              )}
            </main>
            <BottomNav tab={tab} setTab={setTab} />
          </>
        ) : stage === "booking" || stage === "details" || stage === "summary" ? (
          <div className="flex flex-1 flex-col overflow-hidden">
            <div className="relative h-[248px] shrink-0">
              <AbujaMap
                pickup={pickup || "Wuse"}
                dropoff={dropoff || "Gwarimpa"}
                showRoute={Boolean(dropoff)}
                className="h-full w-full"
              />
              <div className="absolute left-4 top-4 rounded-full bg-white/95 px-3.5 py-2 shadow-card">
                <Logo size={24} wordmarkClassName="text-base" />
              </div>
              {dropoff && !liveQuote.isOutsideFct && (
                <div className="absolute bottom-9 right-4 rounded-2xl bg-white px-3.5 py-2.5 shadow-card animate-pop-in">
                  <p className="tnum text-sm font-bold text-ink">{quote.distanceKm.toFixed(1)} km</p>
                  <p className="text-xs text-muted-light">
                    About {quote.etaMins[0]}-{quote.etaMins[1]} mins
                    {liveQuote.isUpdating ? " · updating price…" : ""}
                  </p>
                </div>
              )}
            </div>

            <div key={stage} className="sheet scrollbar-hide relative z-10 -mt-6 flex-1 animate-sheet-up overflow-y-auto pb-6">
              {stage === "booking" && (
                <>
                  <BackHeader
                    title={scheduled ? "Schedule a delivery" : "Instant delivery"}
                    step={1}
                    onBack={() => setStage("home")}
                  />
                  <div className="px-5">
                    {scheduled && (
                      <fieldset className="mb-5">
                        <legend className="label">When should the rider come?</legend>
                        <div className="flex flex-wrap gap-2">
                          {["Today", "Tomorrow", "Saturday"].map((day) => (
                            <button
                              key={day}
                              type="button"
                              aria-pressed={scheduleDay === day}
                              onClick={() => setScheduleDay(day)}
                              className={`min-h-[48px] rounded-full px-4 text-sm font-semibold transition active:scale-95 ${
                                scheduleDay === day ? "bg-teal text-white" : "bg-teal-input text-ink hover:bg-teal-mint"
                              }`}
                            >
                              {day}
                            </button>
                          ))}
                        </div>
                        <div className="mt-2.5 flex flex-wrap gap-2">
                          {["9:00 am", "11:30 am", "2:00 pm", "4:30 pm", "6:00 pm"].map((time) => (
                            <button
                              key={time}
                              type="button"
                              aria-pressed={scheduleTime === time}
                              onClick={() => setScheduleTime(time)}
                              className={`tnum min-h-[48px] rounded-full px-4 text-sm font-semibold transition active:scale-95 ${
                                scheduleTime === time ? "bg-teal-mint text-teal-deep ring-2 ring-teal" : "bg-teal-input text-ink hover:bg-teal-mint"
                              }`}
                            >
                              {time}
                            </button>
                          ))}
                        </div>
                      </fieldset>
                    )}

                    <label className="label" htmlFor="pickup">Where should we pick it up?</label>
                    <div className="relative">
                      <span aria-hidden className="absolute left-4 top-1/2 h-3 w-3 -translate-y-1/2 rounded-full border-[3px] border-teal bg-white" />
                      <input
                        id="pickup"
                        value={pickup}
                        onChange={(e) => setPickup(e.target.value)}
                        placeholder="Shop name, street, or landmark"
                        className="input-field pl-11"
                        autoComplete="street-address"
                      />
                    </div>
                    <label className="label mt-4" htmlFor="dropoff">Where is it going?</label>
                    <div className="relative">
                      <MapPin size={22} weight="fill" className="absolute left-3.5 top-1/2 -translate-y-1/2 text-teal-deep" aria-hidden />
                      <input
                        id="dropoff"
                        value={dropoff}
                        onChange={(e) => setDropoff(e.target.value)}
                        placeholder="Area, estate, street, or landmark"
                        className="input-field pl-11"
                        autoComplete="street-address"
                      />
                    </div>
                    <p className="helper">Landmarks work well in Abuja. Try one:</p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {LANDMARKS.slice(0, 6).map((place) => (
                        <button key={place} type="button" className="chip" onClick={() => setDropoff(place)}>
                          {place}
                        </button>
                      ))}
                    </div>
                    {routeError && (
                      <p role="alert" className="field-error flex items-center gap-1.5">
                        <WarningCircle size={17} weight="bold" aria-hidden /> {routeError}
                      </p>
                    )}

                    <fieldset className="mt-6">
                      <legend className="label">Choose a vehicle</legend>
                      <div className="grid grid-cols-3 gap-2.5">
                        {VEHICLES.map((v) => {
                          const selected = vehicle === v.id;
                          const price = liveQuote.vehiclePrices[v.id];
                          return (
                            <button
                              key={v.id}
                              type="button"
                              aria-pressed={selected}
                              onClick={() => setVehicle(v.id)}
                              className={`min-h-[118px] rounded-3xl p-3 text-left transition duration-200 active:scale-[0.97] ${
                                selected
                                  ? "bg-teal-mint text-teal-deep ring-2 ring-teal"
                                  : "bg-teal-input text-ink hover:bg-teal-soft"
                              }`}
                            >
                              <span className={selected ? "text-teal" : "text-muted-light"}>{vehicleIcon(v.id)}</span>
                              <span className="mt-2 block text-sm font-bold">{v.label}</span>
                              <span className="tnum block text-sm font-semibold">{liveQuote.isOutsideFct ? "—" : formatKobo(price)}</span>
                            </button>
                          );
                        })}
                      </div>
                      <p className="helper" aria-live="polite">
                        {liveQuote.isOutsideFct
                          ? "We only operate within Abuja (FCT)."
                          : liveQuote.isUpdating
                            ? "Updating price…"
                            : (liveQuote.note ??
                              `${VEHICLES.find((v) => v.id === vehicle)?.note}. ${
                                liveQuote.source === "live"
                                  ? "Live price, no hidden charges."
                                  : "Price updates as you type."
                              }`)}
                      </p>
                    </fieldset>

                    <button type="button" className="btn-primary mt-6" onClick={submitRoute} disabled={liveQuote.isOutsideFct}>
                      Next: parcel details
                    </button>
                    <p className="helper mt-3 text-center">We only operate within Abuja (FCT).</p>
                  </div>
                </>
              )}

              {stage === "details" && (
                <>
                  <BackHeader title="Parcel details" step={2} onBack={() => setStage("booking")} />
                  <div className="px-5">
                    <label className="label" htmlFor="item">What are you sending?</label>
                    <select
                      id="item"
                      value={item}
                      onChange={(e) => setItem(e.target.value)}
                      className="input-field appearance-none"
                      aria-invalid={Boolean(errors.item)}
                    >
                      {ITEM_TYPES.map((type) => (
                        <option key={type} value={type}>{type}</option>
                      ))}
                    </select>
                    <p className="helper flex gap-1.5">
                      <WarningCircle size={16} weight="bold" className="mt-0.5 shrink-0 text-cream-text" aria-hidden />
                      {PROHIBITED_NOTE}
                    </p>
                    {errors.item && <p role="alert" className="field-error">{errors.item}</p>}

                    <div className="mt-5 flex items-center justify-between rounded-3xl bg-teal-input p-4">
                      <span>
                        <span className="block text-sm font-bold">How many items?</span>
                        <span className="text-xs text-muted-light">Count each bag or box</span>
                      </span>
                      <span className="flex items-center gap-3">
                        <button
                          type="button"
                          aria-label="Reduce quantity"
                          disabled={quantity <= 1}
                          onClick={() => setQuantity((q) => Math.max(1, q - 1))}
                          className="flex h-12 w-12 items-center justify-center rounded-full bg-white transition active:scale-95 disabled:opacity-40"
                        >
                          <Minus size={20} weight="bold" aria-hidden />
                        </button>
                        <span className="tnum min-w-[28px] text-center text-lg font-bold" aria-live="polite">{quantity}</span>
                        <button
                          type="button"
                          aria-label="Increase quantity"
                          onClick={() => setQuantity((q) => Math.min(20, q + 1))}
                          className="flex h-12 w-12 items-center justify-center rounded-full bg-teal text-white transition active:scale-95"
                        >
                          <Plus size={20} weight="bold" aria-hidden />
                        </button>
                      </span>
                    </div>

                    <fieldset className="mt-6">
                      <legend className="label">Who will pay?</legend>
                      <div className="grid grid-cols-2 gap-2.5">
                        {(
                          [
                            ["me", "Me", "I pay now or on pickup"],
                            ["receiver", "Receiver", "They pay when it arrives"],
                          ] as [WhoPays, string, string][]
                        ).map(([value, label, note]) => (
                          <button
                            key={value}
                            type="button"
                            aria-pressed={whoPays === value}
                            onClick={() => {
                              setWhoPays(value);
                              // Receiver-pays is cash only in v1: the
                              // receiver has no account or payment link.
                              if (value === "receiver") setPayment("cod");
                            }}
                            className={`min-h-[84px] rounded-3xl p-4 text-left transition active:scale-[0.98] ${
                              whoPays === value ? "bg-teal-mint ring-2 ring-teal" : "bg-teal-input hover:bg-teal-soft"
                            }`}
                          >
                            <span className="block font-bold">{label}</span>
                            <span className="mt-1 block text-xs leading-relaxed text-muted-light">{note}</span>
                          </button>
                        ))}
                      </div>
                    </fieldset>

                    <fieldset className="mt-6">
                      <legend className="label">How will {whoPays === "me" ? "you" : "they"} pay?</legend>
                      {whoPays === "receiver" && (
                        <p className="helper mb-2.5">
                          The receiver pays the rider in cash when the parcel
                          arrives. Card payment by the receiver is not
                          available yet.
                        </p>
                      )}
                      <div className="space-y-2.5">
                        {(
                          [
                            ["card", "Card", "Pay securely with Paystack", CreditCard],
                            ["transfer", "Bank transfer", "Pay by transfer on Paystack", Bank],
                            ["cod", "Cash on delivery", "Pay the rider in cash", Money],
                          ] as [PaymentType, string, string, typeof CreditCard][]
                        )
                          .filter(([value]) => whoPays === "me" || value === "cod")
                          .map(([value, label, note, Icon]) => (
                          <button
                            key={value}
                            type="button"
                            aria-pressed={payment === value}
                            onClick={() => setPayment(value)}
                            className={`flex min-h-[68px] w-full items-center gap-4 rounded-3xl p-4 text-left transition active:scale-[0.99] ${
                              payment === value ? "bg-teal-mint ring-2 ring-teal" : "bg-teal-input hover:bg-teal-soft"
                            }`}
                          >
                            <Icon size={26} className="shrink-0 text-teal" aria-hidden />
                            <span className="flex-1">
                              <span className="block text-sm font-bold">{label}</span>
                              <span className="block text-xs text-muted-light">{note}</span>
                            </span>
                            {payment === value && <Check size={22} weight="bold" className="text-teal" aria-hidden />}
                          </button>
                          ))}
                      </div>
                      {payment === "cod" && (
                        <div className="mt-4">
                          <label className="label" htmlFor="cod-amount">
                            Cash to collect for the shop{" "}
                            <span className="font-normal text-muted-light">(optional)</span>
                          </label>
                          <input
                            id="cod-amount"
                            value={codAmount}
                            onChange={(e) => setCodAmount(e.target.value)}
                            placeholder="Example: 15000"
                            inputMode="numeric"
                            className="input-field tnum"
                            aria-invalid={Boolean(errors.cod)}
                          />
                          <p className="helper">
                            If the receiver must also pay for the goods, put
                            that amount here in naira. The rider collects it
                            in cash and RouteFlow settles it back to you.
                            This is separate from the delivery fee.
                          </p>
                          {errors.cod && <p role="alert" className="field-error">{errors.cod}</p>}
                        </div>
                      )}
                    </fieldset>

                    <label className="label mt-6" htmlFor="receiver">Who will receive it?</label>
                    <input
                      id="receiver"
                      value={receiver}
                      onChange={(e) => setReceiver(e.target.value)}
                      placeholder="Receiver full name"
                      className="input-field"
                      autoComplete="name"
                      aria-invalid={Boolean(errors.receiver)}
                    />
                    {errors.receiver && <p role="alert" className="field-error">{errors.receiver}</p>}

                    <label className="label mt-4" htmlFor="receiver-phone">Receiver phone number</label>
                    <input
                      id="receiver-phone"
                      value={receiverPhone}
                      onChange={(e) => setReceiverPhone(e.target.value)}
                      placeholder="0803 555 0142"
                      inputMode="tel"
                      autoComplete="tel"
                      className="input-field"
                      aria-invalid={Boolean(errors.phone)}
                    />
                    <p className="helper">Share the receiver code with them yourself after booking. We do not text it to them yet.</p>
                    {errors.phone && <p role="alert" className="field-error">{errors.phone}</p>}

                    <label className="label mt-4" htmlFor="gate">Gate or estate instruction <span className="font-normal text-muted-light">(optional)</span></label>
                    <input
                      id="gate"
                      value={gate}
                      onChange={(e) => setGate(e.target.value)}
                      placeholder="Example: Blue gate opposite the pharmacy"
                      className="input-field"
                    />
                    <p className="helper">Estate name, gate colour, or a nearby landmark helps the rider find them.</p>

                    <label
                      htmlFor="parcel-photo"
                      className="mt-5 flex min-h-[84px] cursor-pointer items-center gap-4 rounded-3xl border-2 border-dashed border-teal-mint bg-teal-soft p-4 transition hover:border-teal active:scale-[0.99]"
                    >
                      {photoPreview ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          src={photoPreview}
                          alt="Your parcel"
                          className="h-16 w-16 shrink-0 rounded-2xl object-cover"
                        />
                      ) : (
                        <Camera size={28} className="shrink-0 text-teal" aria-hidden />
                      )}
                      <span>
                        <span className="block text-sm font-bold">{photoName ? "Photo added — tap to change" : "Add a photo of the parcel"}</span>
                        <span className="block text-xs text-muted-light">
                          {photoName
                            ? `${photoName} — it uploads after you book, so the rider can recognise the parcel.`
                            : "Optional. It uploads after you book, so the rider can recognise the parcel."}
                        </span>
                      </span>
                    </label>
                    <input
                      id="parcel-photo"
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      className="sr-only"
                      onChange={(e) => {
                        const file = e.target.files?.[0] ?? null;
                        setPhotoFile(file);
                        setPhotoName(file?.name ?? "");
                        setParcelPhotoNote("");
                        setParcelPhotoFailed(false);
                      }}
                    />

                    {liveQuote.note && (
                      <p className="helper mt-5 text-center" aria-live="polite">{liveQuote.note}</p>
                    )}
                    <button
                      type="button"
                      className="btn-primary mt-6"
                      onClick={submitDetails}
                      disabled={liveQuote.isOutsideFct}
                    >
                      {liveQuote.isOutsideFct ? (
                        "We only operate within Abuja (FCT)."
                      ) : (
                        <>See price · <Price kobo={quote.totalKobo} /></>
                      )}
                    </button>
                  </div>
                </>
              )}

              {stage === "summary" && (
                <>
                  <BackHeader title="Check and book" step={3} onBack={() => setStage("details")} />
                  <div className="px-5">
                    <div className="rounded-3xl bg-teal-soft p-5">
                      <SummaryRow label="Pickup" value={pickup} />
                      <SummaryRow label="Delivery to" value={dropoff} />
                      {scheduled && <SummaryRow label="When" value={`${scheduleDay} at ${scheduleTime}`} />}
                      <SummaryRow label="Sending" value={`${item} · ${quantity} item${quantity > 1 ? "s" : ""}`} />
                      <SummaryRow label="Receiver" value={`${receiver} · ${receiverPhone}`} />
                      {gate && <SummaryRow label="Gate instruction" value={gate} />}
                      <SummaryRow
                        label="Payment"
                        value={`${whoPays === "me" ? "You pay" : "Receiver pays"} · ${
                          payment === "card" ? "Card" : payment === "transfer" ? "Bank transfer" : "Cash on delivery"
                        }`}
                        last
                      />
                    </div>

                    <div className="mt-4 grid grid-cols-2 gap-2.5">
                      <div className="overflow-hidden rounded-3xl bg-teal-input text-center">
                        {photoPreview ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={photoPreview} alt="Your parcel" className="h-[104px] w-full object-cover" />
                        ) : (
                          <div className="flex min-h-[104px] flex-col items-center justify-center gap-2 p-4">
                            <Package size={30} className="text-teal" aria-hidden />
                            <span className="text-xs text-muted-light">No parcel photo added</span>
                          </div>
                        )}
                        <p className="px-3 py-2 text-xs font-bold">Parcel photo</p>
                      </div>
                      <div className="flex min-h-[104px] flex-col items-center justify-center gap-2 rounded-3xl bg-teal-input p-4 text-center">
                        <Camera size={30} className="text-teal" aria-hidden />
                        <span className="text-xs font-bold">Pickup + delivery photos</span>
                        <span className="text-xs text-muted-light">
                          The rider must take both. You will see them on your receipt.
                        </span>
                      </div>
                    </div>

                    <h2 className="mt-6 text-base font-bold">Price breakdown</h2>
                    <dl className="mt-3 space-y-2.5 text-sm">
                      <div className="flex justify-between"><dt className="text-muted-light">{VEHICLES.find((v) => v.id === vehicle)?.label} base fee</dt><dd className="tnum font-semibold">{formatKobo(quote.baseKobo)}</dd></div>
                      <div className="flex justify-between"><dt className="text-muted-light">Distance · {quote.distanceKm.toFixed(1)} km</dt><dd className="tnum font-semibold">{formatKobo(quote.distanceKobo)}</dd></div>
                      {quote.timeKobo !== 0 && (
                        <div className="flex justify-between"><dt className="text-muted-light">Time</dt><dd className="tnum font-semibold">{formatKobo(quote.timeKobo)}</dd></div>
                      )}
                      {quote.minimumAdjustmentKobo !== 0 && (
                        <div className="flex justify-between"><dt className="text-muted-light">Minimum fare adjustment</dt><dd className="tnum font-semibold">{formatKobo(quote.minimumAdjustmentKobo)}</dd></div>
                      )}
                      <div className="flex justify-between"><dt className="text-muted-light">Service fee</dt><dd className="tnum font-semibold">{formatKobo(quote.serviceKobo)}</dd></div>
                      {quote.roundingAdjustmentKobo !== 0 && (
                        <div className="flex justify-between"><dt className="text-muted-light">Rounded to nearest ₦50</dt><dd className="tnum font-semibold">{quote.roundingAdjustmentKobo > 0 ? "+" : "−"}{formatKobo(Math.abs(quote.roundingAdjustmentKobo))}</dd></div>
                      )}
                      <div className="flex justify-between border-t border-teal-input pt-3 text-base font-bold">
                        <dt>Total</dt><dd><Price kobo={quote.totalKobo} /></dd>
                      </div>
                    </dl>
                    {payment === "cod" && codAmountKobo() > 0 && (
                      <div className="mt-4 rounded-3xl bg-cream p-4 text-sm text-cream-text">
                        <div className="flex justify-between font-bold">
                          <span>Cash to collect for the shop</span>
                          <span className="tnum">{formatKobo(codAmountKobo())}</span>
                        </div>
                        <p className="mt-1.5 leading-relaxed">
                          {whoPays === "receiver"
                            ? `The receiver gives the rider ${formatKobo(quote.totalKobo + codAmountKobo())} in cash: ${formatKobo(quote.totalKobo)} delivery fee + ${formatKobo(codAmountKobo())} for the goods. The goods cash is not part of the delivery price.`
                            : `You give the rider the ${formatKobo(quote.totalKobo)} delivery fee in cash at pickup. The receiver gives ${formatKobo(codAmountKobo())} for the goods at the door. The goods cash is not part of the delivery price.`}
                        </p>
                      </div>
                    )}
                    {payment === "cod" && codAmountKobo() === 0 && (
                      <p className="helper mt-3">
                        {whoPays === "receiver"
                          ? `The receiver gives the rider ${formatKobo(quote.totalKobo)} in cash when the parcel arrives.`
                          : `Give the rider ${formatKobo(quote.totalKobo)} in cash at pickup.`}
                      </p>
                    )}
                    {payment !== "cod" && (
                      <div className="mt-5">
                        <label className="label" htmlFor="payment-email">
                          Email for your Paystack receipt
                        </label>
                        <input
                          id="payment-email"
                          type="email"
                          value={paymentEmail}
                          onChange={(e) => setPaymentEmail(e.target.value)}
                          placeholder={user?.email ?? "you@example.com"}
                          autoComplete="email"
                          className="input-field"
                        />
                        <p className="helper">
                          {user?.email
                            ? `We will use ${user.email} unless you type a different email. Payment happens on Paystack's secure page — RouteFlow never sees your card.`
                            : "Paystack needs an email for the receipt. Payment happens on Paystack's secure page — RouteFlow never sees your card."}
                        </p>
                      </div>
                    )}
                    <p className="mt-3 flex items-center gap-2 rounded-2xl bg-teal-mint px-4 py-3 text-sm font-semibold text-teal-deep">
                      <ShieldCheck size={20} weight="bold" className="shrink-0" aria-hidden />
                      {liveQuote.isOutsideFct
                        ? "We only operate within Abuja (FCT)."
                        : liveQuote.isUpdating
                          ? "Updating price…"
                          : (liveQuote.note ?? "No hidden charges. This is the full price.")}
                    </p>

                    {createError && (
                      <p role="alert" className="mt-5 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
                        <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
                        {createError}
                      </p>
                    )}
                    <button
                      type="button"
                      className="btn-primary mt-6"
                      onClick={requestRider}
                      disabled={liveQuote.isOutsideFct || creating || paying}
                    >
                      {liveQuote.isOutsideFct ? (
                        "We only operate within Abuja (FCT)."
                      ) : creating || paying ? (
                        payment === "cod" ? "Requesting your rider…" : "Opening secure payment…"
                      ) : (
                        <>
                          {payment !== "cod"
                            ? "Pay with Paystack"
                            : createError
                              ? "Try again"
                              : scheduled
                                ? "Book scheduled delivery"
                                : "Request rider"}{" "}
                          · <Price kobo={quote.totalKobo} />
                        </>
                      )}
                    </button>
                    <p className="helper mt-3 text-center">
                      About {quote.etaMins[0]}-{quote.etaMins[1]} mins after pickup. You can cancel free before a rider accepts.
                    </p>
                  </div>
                </>
              )}
            </div>
          </div>
        ) : stage === "finding" ||
          stage === "assigned" ||
          stage === "tracking" ||
          stage === "delivered" ||
          stage === "ended" ? (
          <div className="flex flex-1 flex-col overflow-hidden">
            <div className="relative h-[300px] shrink-0">
              <AbujaMap
                pickup={activeDelivery?.pickup_address ?? pickup ?? "Wuse"}
                dropoff={activeDelivery?.dropoff_address ?? dropoff ?? "Gwarimpa"}
                radar={stage === "finding"}
                nearbyRiders={stage === "finding"}
                riderLatLng={
                  stage === "assigned" || stage === "tracking"
                    ? riderLocation ??
                      (activeDelivery?.courier_location
                        ? {
                            lat: activeDelivery.courier_location.lat,
                            lng: activeDelivery.courier_location.lng,
                          }
                        : null)
                    : null
                }
                progress={stage === "delivered" ? 1 : undefined}
                className="h-full w-full"
              />
              {(stage === "finding" || stage === "assigned" || stage === "tracking") && (
                <div
                  className="absolute right-4 top-4 flex items-center gap-2 rounded-full bg-white/95 px-3.5 py-2 text-xs font-bold shadow-card"
                  aria-live="polite"
                >
                  <span
                    aria-hidden
                    className={`h-2.5 w-2.5 rounded-full ${liveConnected ? "bg-teal" : "bg-cream-deep"}`}
                  />
                  {liveConnected ? "Live" : "Reconnecting…"}
                </div>
              )}
              <div className="absolute left-4 top-4 rounded-full bg-white/95 px-3.5 py-2 shadow-card">
                <Logo size={24} wordmarkClassName="text-base" />
              </div>
              {(stage === "tracking" || stage === "assigned") && activeDelivery && (
                <div className="absolute bottom-9 right-4 rounded-2xl bg-white px-4 py-3 shadow-card animate-pop-in" aria-live="polite">
                  <p className="tnum text-base font-bold">
                    {activeDelivery.distance_km
                      ? `${activeDelivery.distance_km.toFixed(1)} km`
                      : formatKobo(activeDelivery.total_kobo)}
                  </p>
                  <p className="text-xs text-muted-light">
                    {activeDelivery.status === "assigned"
                      ? "Rider is coming to pickup"
                      : activeDelivery.duration_min
                        ? `About ${activeDelivery.duration_min} mins trip`
                        : "On the way"}
                  </p>
                </div>
              )}
            </div>

            <div key={stage} className="sheet scrollbar-hide relative z-10 -mt-6 flex-1 animate-sheet-up overflow-y-auto px-5 pb-7 pt-6">
              {pollError && stage !== "delivered" && stage !== "ended" && (
                <p role="status" className="mb-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
                  <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
                  {pollError}
                </p>
              )}

              {parcelPhotoNote && stage !== "delivered" && stage !== "ended" && (
                <div
                  role="status"
                  className="mb-4 flex items-start gap-2 rounded-2xl bg-teal-soft px-4 py-3 text-sm font-semibold text-teal-deep"
                >
                  <Camera size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
                  <span className="flex-1">{parcelPhotoNote}</span>
                  {parcelPhotoFailed && photoFile && activeDelivery && (
                    <button
                      type="button"
                      className="shrink-0 font-bold underline underline-offset-4 disabled:opacity-50"
                      disabled={parcelPhotoBusy}
                      onClick={() => void uploadParcelPhoto(activeDelivery.id, photoFile)}
                    >
                      {parcelPhotoBusy ? "Uploading…" : "Retry"}
                    </button>
                  )}
                </div>
              )}

              {(stage === "assigned" || stage === "tracking") &&
                activeDelivery &&
                !riderLocation &&
                !activeDelivery.courier_location && (
                  <p role="status" className="mb-4 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
                    Waiting for rider location… The rider needs the app open
                    with location on. Status and codes still update here.
                  </p>
                )}

              {stage === "finding" &&
                activeDelivery &&
                activeDelivery.payment_method !== "cash_on_delivery" &&
                ["unpaid", "failed", "processing"].includes(
                  activeDelivery.payment_status
                ) && (
                  <div className="animate-fade-up">
                    <span className="flex h-16 w-16 items-center justify-center rounded-full bg-cream text-cream-text">
                      <CreditCard size={32} weight="bold" aria-hidden />
                    </span>
                    <h1 className="mt-4 text-xl font-bold">
                      {activeDelivery.payment_status === "processing"
                        ? "Payment is processing"
                        : "Payment not completed"}
                    </h1>
                    <p className="mt-2 text-sm leading-relaxed text-muted-light">
                      {activeDelivery.payment_status === "processing"
                        ? "Paystack has not confirmed your payment yet. Bank transfers can take a few minutes. This screen updates when it lands — do not pay twice unless it shows as failed."
                        : "No rider has been sent yet because payment did not complete. Pay now to start finding your rider, or cancel and book again with cash on delivery."}
                    </p>
                    <div className="mt-5 rounded-3xl bg-teal-soft p-5">
                      <div className="flex justify-between text-sm">
                        <span className="text-muted-light">Delivery fee</span>
                        <span className="tnum font-bold">
                          {formatKobo(activeDelivery.total_kobo)}
                        </span>
                      </div>
                      <div className="mt-2 flex justify-between text-sm">
                        <span className="text-muted-light">Status</span>
                        <span className="font-bold">
                          {paymentStatusLabel(activeDelivery.payment_status)}
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-muted-light">
                        {activeDelivery.pickup_address} to{" "}
                        {activeDelivery.dropoff_address}
                      </p>
                    </div>
                    {!user?.email && (
                      <div className="mt-4">
                        <label className="label" htmlFor="retry-payment-email">
                          Email for your Paystack receipt
                        </label>
                        <input
                          id="retry-payment-email"
                          type="email"
                          value={paymentEmail}
                          onChange={(e) => setPaymentEmail(e.target.value)}
                          placeholder="you@example.com"
                          autoComplete="email"
                          className="input-field"
                        />
                      </div>
                    )}
                    {paymentError && (
                      <p role="alert" className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
                        <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
                        {paymentError}
                      </p>
                    )}
                    <button
                      type="button"
                      className="btn-primary mt-6"
                      onClick={() => void payForDelivery(activeDelivery)}
                      disabled={paying}
                    >
                      {paying
                        ? "Opening secure payment…"
                        : `Pay now · ${formatKobo(activeDelivery.total_kobo)}`}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary mt-3"
                      onClick={cancelActiveDelivery}
                      disabled={cancelling}
                    >
                      {cancelling
                        ? "Cancelling…"
                        : "Cancel and book with cash instead"}
                    </button>
                  </div>
                )}

              {stage === "finding" &&
                !(
                  activeDelivery &&
                  activeDelivery.payment_method !== "cash_on_delivery" &&
                  ["unpaid", "failed", "processing"].includes(
                    activeDelivery.payment_status
                  )
                ) && (
                <div className="text-center">
                  <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-teal-mint text-teal">
                    <NavigationArrow size={32} weight="fill" className="animate-pulse" aria-hidden />
                  </span>
                  {activeDelivery?.scheduled_for &&
                  new Date(activeDelivery.scheduled_for).getTime() > Date.now() + 60 * 60 * 1000 ? (
                    <>
                      <h1 className="mt-4 text-xl font-bold">Delivery booked</h1>
                      <p className="mx-auto mt-2 max-w-[310px] text-sm leading-relaxed text-muted-light">
                        Pickup is {formatLagosDateTime(activeDelivery.scheduled_for)} from{" "}
                        {activeDelivery.pickup_address}. We will look for a rider closer
                        to that time. Your pickup and receiver codes will show here
                        once a rider accepts.
                      </p>
                    </>
                  ) : (
                    <>
                      <h1 className="mt-4 text-xl font-bold">
                        Finding a rider near {activeDelivery?.pickup_address ?? pickup}
                      </h1>
                      <p className="mx-auto mt-2 max-w-[310px] text-sm leading-relaxed text-muted-light">
                        Your request is live. Approved riders nearby can accept it,
                        and this screen updates live. Your pickup and
                        receiver codes will show here once a rider accepts.
                      </p>
                      <div className="mx-auto mt-6 h-1.5 max-w-[240px] overflow-hidden rounded-full bg-teal-mint">
                        <div className="h-full w-2/3 animate-pulse rounded-full bg-teal" />
                      </div>
                    </>
                  )}
                  {activeDelivery && (
                    <p className="tnum mt-5 text-sm font-semibold text-muted-light">
                      {activeDelivery.pickup_address} to {activeDelivery.dropoff_address} ·{" "}
                      {formatKobo(activeDelivery.total_kobo)}
                    </p>
                  )}
                  <button
                    type="button"
                    className="btn-secondary mt-8"
                    onClick={cancelActiveDelivery}
                    disabled={cancelling || !activeDelivery}
                  >
                    {cancelling ? "Cancelling…" : "Cancel request"}
                  </button>
                </div>
              )}

              {(stage === "assigned" || stage === "tracking") && activeDelivery && (
                <>
                  <p className="text-sm font-bold text-teal">
                    {activeDelivery.status === "assigned"
                      ? activeDelivery.arrived_pickup_at
                        ? "Rider has arrived at pickup"
                        : "Rider found"
                      : activeDelivery.status === "picked_up"
                        ? "Parcel picked up"
                        : "On the way to receiver"}
                  </p>
                  <h1 className="mt-1 text-xl font-bold">
                    {activeDelivery.status === "assigned"
                      ? `${(activeDelivery.courier?.full_name ?? "Your rider").split(" ")[0]} is coming to pick up`
                      : activeDelivery.status === "picked_up"
                        ? "Your parcel is with the rider"
                        : `On the way to ${activeDelivery.receiver_name.split(" ")[0]}`}
                  </h1>
                  <p className="mt-1 text-sm text-muted-light">
                    {activeDelivery.pickup_address} to {activeDelivery.dropoff_address}
                    {activeDelivery.distance_km
                      ? ` · ${activeDelivery.distance_km.toFixed(1)} km`
                      : ""}
                    {activeDelivery.duration_min
                      ? ` · about ${activeDelivery.duration_min} mins trip`
                      : ""}
                  </p>

                  <div className="mt-5 flex items-center gap-4 rounded-3xl bg-teal-soft p-4">
                    <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-teal text-base font-bold text-white">
                      {initialsOf(activeDelivery.courier?.full_name ?? "Rider")}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-bold">
                        {activeDelivery.courier?.full_name ?? "Your rider"}
                      </span>
                      <span className="flex items-center gap-1 text-sm text-muted-light">
                        <Star size={16} weight="fill" className="text-cream-deep" aria-hidden />
                        {activeDelivery.courier?.rating?.toFixed(1) ?? "New rider"}
                        {activeDelivery.courier
                          ? ` · ${activeDelivery.courier.total_deliveries} deliveries`
                          : ""}
                      </span>
                      <span className="block text-sm capitalize text-muted-light">
                        {activeDelivery.vehicle
                          ? `${activeDelivery.vehicle.color} ${activeDelivery.vehicle.make} ${activeDelivery.vehicle.model}`
                          : activeDelivery.vehicle_type}
                      </span>
                    </span>
                    <span className="text-right">
                      <span className="block text-xs font-semibold text-muted-light">Plate number</span>
                      <span className="tnum block text-lg font-bold tracking-wide">
                        {activeDelivery.vehicle?.plate_number ?? "To confirm"}
                      </span>
                    </span>
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-2.5">
                    {activeDelivery.courier?.phone ? (
                      <a
                        href={`tel:${activeDelivery.courier.phone.replace(/\s/g, "")}`}
                        className="btn-secondary"
                      >
                        <Phone size={20} weight="bold" aria-hidden /> Call rider
                      </a>
                    ) : (
                      <button type="button" className="btn-secondary" disabled>
                        <Phone size={20} weight="bold" aria-hidden /> Call rider
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setToast("In-app chat is not ready yet. Please call the rider for now.")
                      }
                    >
                      <ChatCircle size={20} weight="bold" aria-hidden /> Message
                    </button>
                  </div>

                  <div className="mt-6">
                    <Timeline progress={progressForDelivery(activeDelivery)} />
                  </div>

                  <div className="mt-6 grid grid-cols-2 gap-2.5">
                    <div className="rounded-3xl bg-cream p-4 text-center">
                      <p className="text-xs font-bold text-cream-text">Pickup code</p>
                      <p className="tnum mt-1 text-[26px] font-bold tracking-[0.18em]">
                        {activeDelivery.pickup_code ?? "----"}
                      </p>
                      <p className="text-xs text-muted-light">Give this to the rider at pickup</p>
                    </div>
                    <div className="rounded-3xl bg-teal-mint p-4 text-center">
                      <p className="text-xs font-bold text-teal-deep">Receiver code</p>
                      <p className="tnum mt-1 text-[26px] font-bold tracking-[0.18em]">
                        {activeDelivery.receiver_code ?? "----"}
                      </p>
                      <p className="text-xs text-teal-deep/75">
                        Share it with {activeDelivery.receiver_name.split(" ")[0]} only when
                        the parcel arrives
                      </p>
                    </div>
                  </div>

                  <div className="mt-6 grid grid-cols-2 gap-2.5">
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setToast(
                          "Share tracking is not ready yet. You can tell the receiver the rider name and plate above."
                        )
                      }
                    >
                      <ShareNetwork size={20} weight="bold" aria-hidden /> Share tracking
                    </button>
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() =>
                        setToast(
                          "Support chat is not ready in the app yet. Call your rider first if something is wrong."
                        )
                      }
                    >
                      <ChatCircle size={20} weight="bold" aria-hidden /> Get help
                    </button>
                  </div>
                  {activeDelivery.status === "assigned" && (
                    <button
                      type="button"
                      className="mt-3 min-h-[48px] w-full text-sm font-semibold text-danger-light underline underline-offset-4 disabled:opacity-50"
                      onClick={cancelActiveDelivery}
                      disabled={cancelling}
                    >
                      {cancelling ? "Cancelling…" : "Cancel this delivery"}
                    </button>
                  )}
                </>
              )}

              {stage === "ended" && activeDelivery && (
                <div className="animate-fade-up text-center">
                  <span className="mx-auto flex h-[76px] w-[76px] items-center justify-center rounded-full bg-cream text-cream-text">
                    <WarningCircle size={40} weight="bold" aria-hidden />
                  </span>
                  <h1 className="mt-4 text-xl font-bold">
                    {activeDelivery.status === "expired"
                      ? "We could not find a rider in time"
                      : activeDelivery.status === "cancelled"
                        ? "Delivery cancelled"
                        : "This delivery could not be completed"}
                  </h1>
                  <p className="mx-auto mt-2 max-w-[320px] text-sm leading-relaxed text-muted-light">
                    {activeDelivery.status === "expired"
                      ? activeDelivery.payment_status === "paid"
                        ? "No rider accepted before the request expired. Cancel this booking to start your refund, then book again."
                        : "No rider accepted before the request expired. You have not been charged in the app. Please book again and we will keep looking."
                      : activeDelivery.status === "cancelled"
                        ? activeDelivery.payment_status === "refund_pending"
                          ? "This booking is closed. Your refund is being processed and will return to your bank."
                          : activeDelivery.payment_status === "refunded"
                            ? "This booking is closed and your payment has been refunded."
                            : "This booking is closed and you have not been charged in the app."
                        : activeDelivery.failure_reason ||
                          "The rider reported a problem with this delivery. Please book again or contact support."}
                  </p>
                  <p className="tnum mt-4 text-sm font-semibold text-muted-light">
                    {activeDelivery.pickup_address} to {activeDelivery.dropoff_address} ·{" "}
                    {formatKobo(activeDelivery.total_kobo)}
                  </p>
                  <button
                    type="button"
                    className="btn-primary mt-6"
                    onClick={() => {
                      setActiveDelivery(null);
                      idempotencyKeyRef.current = null;
                      setCreateError("");
                      setStage("summary");
                    }}
                  >
                    Book again
                  </button>
                  <button
                    type="button"
                    className="btn-secondary mt-3"
                    onClick={() => {
                      setActiveDelivery(null);
                      idempotencyKeyRef.current = null;
                      setStage("home");
                      setTab("home");
                    }}
                  >
                    Back to home
                  </button>
                </div>
              )}

              {stage === "delivered" && activeDelivery && (
                <div className="animate-fade-up text-center">
                  <span className="mx-auto flex h-[76px] w-[76px] items-center justify-center rounded-full bg-teal text-white animate-pop-in">
                    <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden>
                      <path
                        d="M9 21 L17 29 L31 12"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="4.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeDasharray="60"
                        className="animate-check-draw"
                      />
                    </svg>
                  </span>
                  <h1 className="mt-4 text-xl font-bold">Delivered safely</h1>
                  <p className="mx-auto mt-2 max-w-[310px] text-sm leading-relaxed text-muted-light">
                    {activeDelivery.receiver_name} confirmed with the receiver code.
                    Your receipt is below.
                  </p>

                  <div className="mt-6 grid grid-cols-2 gap-2.5 text-left">
                    <DeliveryPhoto
                      url={activeDelivery.pickup_photo_url}
                      label="Pickup photo"
                      emptyText="No pickup photo was saved"
                    />
                    <DeliveryPhoto
                      url={activeDelivery.proof_photo_url}
                      label="Delivery photo"
                      emptyText="Receiver code matched"
                    />
                  </div>

                  <div className="mt-4 rounded-3xl bg-teal-soft p-5 text-left">
                    <p className="flex items-center gap-2 text-sm font-bold">
                      <Receipt size={20} className="text-teal" aria-hidden /> Receipt ·{" "}
                      {activeDelivery.id.slice(0, 8).toUpperCase()}
                    </p>
                    <dl className="mt-3 space-y-2 text-sm">
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted-light">Route</dt>
                        <dd className="text-right font-semibold">
                          {activeDelivery.pickup_address} to {activeDelivery.dropoff_address}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted-light">Rider</dt>
                        <dd className="font-semibold">
                          {activeDelivery.courier?.full_name ?? "RouteFlow rider"}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted-light">Paid by</dt>
                        <dd className="font-semibold">
                          {activeDelivery.who_pays === "sender" ? "You" : "Receiver"} ·{" "}
                          {activeDelivery.payment_method === "cash_on_delivery"
                            ? "Cash on delivery"
                            : activeDelivery.payment_method === "card"
                              ? "Card"
                              : "Transfer"}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted-light">Payment status</dt>
                        <dd className="font-semibold">
                          {paymentStatusLabel(activeDelivery.payment_status)}
                        </dd>
                      </div>
                      {activeDelivery.cod_amount_kobo > 0 && (
                        <div className="flex justify-between gap-3">
                          <dt className="text-muted-light">Cash collected for the shop</dt>
                          <dd className="tnum font-semibold">
                            {formatKobo(activeDelivery.cod_amount_kobo)}
                          </dd>
                        </div>
                      )}
                      <div className="flex justify-between border-t border-teal-mint pt-2.5 font-bold">
                        <dt>Delivery fee total</dt>
                        <dd className="tnum">{formatKobo(activeDelivery.total_kobo)}</dd>
                      </div>
                    </dl>
                    {activeDelivery.payment_method === "cash_on_delivery" && (
                      <p className="helper mt-3">
                        The rider collected{" "}
                        {formatKobo(activeDelivery.cash_to_collect_kobo)} in cash
                        {activeDelivery.cod_amount_kobo > 0
                          ? ` (${formatKobo(activeDelivery.total_kobo)} delivery fee + ${formatKobo(activeDelivery.cod_amount_kobo)} for the goods). RouteFlow settles the goods cash back through the rider's wallet.`
                          : " for the delivery fee."}
                      </p>
                    )}
                    {(activeDelivery.payment_method === "card" ||
                      activeDelivery.payment_method === "transfer") &&
                      activeDelivery.payment_status === "paid" && (
                        <p className="helper mt-3">
                          Paid securely with Paystack. Keep your Paystack
                          receipt email for your records.
                        </p>
                      )}
                  </div>

                  <fieldset className="mt-6">
                    <legend className="text-sm font-bold">
                      How was {(activeDelivery.courier?.full_name ?? "your rider").split(" ")[0]}?
                    </legend>
                    <div className="mt-2 flex justify-center gap-1.5">
                      {[1, 2, 3, 4, 5].map((star) => (
                        <button
                          key={star}
                          type="button"
                          aria-label={`Rate ${star} star${star > 1 ? "s" : ""}`}
                          aria-pressed={rating === star}
                          onClick={() => setRating(star)}
                          className="flex h-12 w-12 items-center justify-center rounded-full transition hover:bg-cream active:scale-90"
                        >
                          <Star
                            size={30}
                            weight={star <= rating ? "fill" : "regular"}
                            className={star <= rating ? "text-cream-deep" : "text-muted-light"}
                            aria-hidden
                          />
                        </button>
                      ))}
                    </div>
                    <p className="helper">
                      Rating saving is not ready yet, so this stays on this screen for now.
                    </p>
                  </fieldset>

                  <button
                    type="button"
                    className="btn-primary mt-5"
                    onClick={() => {
                      setActiveDelivery(null);
                      idempotencyKeyRef.current = null;
                      setDropoff("");
                      setReceiver("");
                      setReceiverPhone("");
                      setGate("");
                      setPhotoFile(null);
                      setPhotoName("");
                      setParcelPhotoNote("");
                      setRiderLocation(null);
                      setRating(0);
                      setStage("home");
                      setTab("home");
                    }}
                  >
                    Send another parcel
                  </button>
                  <button
                    type="button"
                    className="mt-2 min-h-[48px] w-full text-sm font-semibold text-muted-light underline underline-offset-4"
                    onClick={() =>
                      setToast(
                        "Problem reporting is not ready in the app yet. Please contact RouteFlow support directly."
                      )
                    }
                  >
                    Report a problem
                  </button>
                </div>
              )}
            </div>
          </div>
        ) : null}

        {toast && (
          <div
            role="status"
            className="absolute bottom-24 left-5 right-5 z-50 flex animate-toast-in items-start gap-3 rounded-3xl bg-ink p-4 text-sm font-semibold text-white shadow-phone"
          >
            <Check size={20} weight="bold" className="mt-0.5 shrink-0 text-teal-mint" aria-hidden />
            <span className="flex-1 leading-relaxed">{toast}</span>
            <button type="button" aria-label="Dismiss message" onClick={() => setToast(null)} className="-mr-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-full hover:bg-white/10">
              <X size={18} weight="bold" aria-hidden />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function SummaryRow({ label, value, last = false }: { label: string; value: string; last?: boolean }) {
  return (
    <div className={`flex gap-4 py-2.5 ${last ? "" : "border-b border-teal-mint/70"}`}>
      <span className="w-[112px] shrink-0 text-sm font-semibold text-muted-light">{label}</span>
      <span className="min-w-0 flex-1 text-sm font-bold leading-relaxed">{value}</span>
    </div>
  );
}

function BottomNav({ tab, setTab }: { tab: Tab; setTab: (t: Tab) => void }) {
  const items: { id: Tab; label: string; icon: typeof House }[] = [
    { id: "home", label: "Home", icon: House },
    { id: "deliveries", label: "Deliveries", icon: Package },
    { id: "wallet", label: "Wallet", icon: Wallet },
    { id: "account", label: "Account", icon: User },
  ];
  return (
    <nav aria-label="Main" className="z-30 grid shrink-0 grid-cols-4 border-t border-teal-input bg-white px-2 pb-[max(env(safe-area-inset-bottom),10px)] pt-2">
      {items.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          aria-current={tab === id ? "page" : undefined}
          onClick={() => setTab(id)}
          className={`flex min-h-[56px] flex-col items-center justify-center gap-1 rounded-2xl text-xs font-semibold transition active:scale-95 ${
            tab === id ? "bg-teal-soft text-teal" : "text-muted-light hover:bg-teal-input"
          }`}
        >
          <Icon size={24} weight={tab === id ? "fill" : "regular"} aria-hidden />
          {label}
        </button>
      ))}
    </nav>
  );
}

function RiderMode({
  onExit,
  showToast,
  vehicleIcon,
  user,
  courierProfile,
  onSignIn,
  onSignOut,
  onProfileChange,
}: {
  onExit: () => void;
  showToast: (msg: string) => void;
  vehicleIcon: (id: VehicleType, size?: number) => React.ReactNode;
  user: AuthUser | null;
  courierProfile: CourierProfile | null;
  onSignIn: () => void;
  onSignOut: () => void;
  onProfileChange: (profile: CourierProfile | null) => void;
}) {
  const [tab, setTab] = useState<RiderTab>("requests");
  const [online, setOnline] = useState(courierProfile?.is_online ?? true);
  const [availabilityBusy, setAvailabilityBusy] = useState(false);
  const [availabilityError, setAvailabilityError] = useState("");
  const isRider = user?.role === "courier";
  const riderName = isRider ? user.full_name || "RouteFlow rider" : RIDER.name;
  const riderPlate = courierProfile?.vehicles[0]?.plate_number ?? RIDER.plate;

  useEffect(() => {
    if (courierProfile) setOnline(courierProfile.is_online);
  }, [courierProfile]);

  const toggleOnline = async () => {
    if (!isRider) {
      onSignIn();
      return;
    }
    if (!courierProfile) {
      onSignIn();
      return;
    }
    const next = !online;
    setAvailabilityBusy(true);
    setAvailabilityError("");
    try {
      let position: { lat: number; lng: number } | undefined;
      if (next && "geolocation" in navigator) {
        position = await new Promise<{ lat: number; lng: number } | undefined>((resolve) => {
          navigator.geolocation.getCurrentPosition(
            (pos) => resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude }),
            () => resolve(undefined),
            { timeout: 5000 }
          );
        });
      }
      const updated = await setCourierAvailability(next, position);
      onProfileChange(updated);
      setOnline(updated.is_online);
      showToast(
        updated.is_online
          ? "You are online. New requests near you will appear here."
          : "You are offline. You will not get new requests."
      );
    } catch (error) {
      // Server refusal (for example still waiting for approval) is shown
      // plainly and the toggle stays where it was.
      setAvailabilityError(
        error instanceof Error ? error.message : "We could not update your status. Try again."
      );
    } finally {
      setAvailabilityBusy(false);
    }
  };
  const [requests, setRequests] = useState<RiderRequest[]>(RIDER_REQUESTS);
  const [active, setActive] = useState<RiderRequest | null>(null);
  // Real delivery state for an approved, online rider. Guest/unapproved
  // riders keep the labelled example requests above.
  const [realRequests, setRealRequests] = useState<AvailableDelivery[]>([]);
  const [dismissedIds, setDismissedIds] = useState<string[]>([]);
  const [realActive, setRealActive] = useState<Delivery | null>(null);
  const [requestsError, setRequestsError] = useState("");
  const [actionBusy, setActionBusy] = useState(false);
  const [photoBusyKind, setPhotoBusyKind] = useState<"pickup" | "proof" | null>(null);
  const [photoError, setPhotoError] = useState("");
  const [photoPreviews, setPhotoPreviews] = useState<{
    pickup?: string;
    proof?: string;
  }>({});
  const isApproved = isRider && courierProfile?.status === "approved";
  const approvedDocuments = new Set(
    (courierProfile?.documents ?? [])
      .filter(
        (doc) =>
          doc.status === "approved" &&
          (!doc.expiry_date || doc.expiry_date >= new Date().toISOString().slice(0, 10))
      )
      .map((doc) => doc.document_type)
  );
  const documentsReady = [
    "operating_permit",
    "courier_id",
    "riding_license",
    "vehicle_insurance",
    "vehicle_inspection",
    "profile_photo",
  ].every((type) => approvedDocuments.has(type));
  const realMode = Boolean(isApproved && online);

  // Resume a real active job on load/sign-in.
  useEffect(() => {
    if (!isRider) return;
    let cancelled = false;
    getMyActiveDelivery()
      .then((delivery) => {
        if (!cancelled && delivery) setRealActive(delivery);
      })
      .catch(() => {
        // Offline: the requests poll below will surface the problem.
      });
    return () => {
      cancelled = true;
    };
  }, [isRider, user?.id]);

  // Poll available requests every 5 seconds while approved and online.
  // The socket carries only the rider's own active job, not other
  // customers' requests, so this list stays on polling with backoff.
  useEffect(() => {
    if (!realMode || realActive || tab !== "requests") return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let errors = 0;
    const poll = async () => {
      try {
        const list = await listAvailableDeliveries();
        if (cancelled) return;
        errors = 0;
        setRequestsError("");
        setRealRequests(list);
        timer = setTimeout(poll, 5000);
      } catch (error) {
        if (cancelled) return;
        errors += 1;
        setRequestsError(
          error instanceof Error
            ? `${error.message} Still trying…`
            : "Connection problem. Still trying to load requests…"
        );
        timer = setTimeout(poll, Math.min(30000, 5000 * 2 ** errors));
      }
    };
    void poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [realMode, realActive, tab]);

  const realActiveId = realActive?.id;
  const realActiveStatus = realActive?.status;

  const refreshRealActive = async () => {
    if (!realActiveId) return;
    try {
      const fresh = await getDelivery(realActiveId);
      if (["cancelled", "expired", "failed"].includes(fresh.status)) {
        setRealActive(null);
        showToast(
          fresh.status === "cancelled"
            ? "The customer cancelled this delivery."
            : "This delivery is no longer active."
        );
        return;
      }
      if (fresh.status === "requested") {
        setRealActive(null);
        showToast("This job went back to available requests.");
        return;
      }
      setRealActive(fresh);
    } catch {
      // The safety poll below keeps trying and surfaces problems.
    }
  };

  // Live socket for the active job's status events, plus the channel
  // location updates travel on. Available requests still poll: there is
  // no broadcast of other customers' jobs over the socket.
  const live = useDeliveryLive({
    deliveryId: realActiveId ?? null,
    enabled: realMode,
    onStatus: () => void refreshRealActive(),
    onReconnect: () => void refreshRealActive(),
  });
  const liveConnected = live.state === "connected";

  // GPS while online: throttled in the hook, socket first, REST
  // fallback. The browser cannot do this with the screen off, and the
  // copy below says so plainly.
  const { locationError, ownLocation } = useRiderLocationSender({
    enabled: realMode,
    sendLocation: live.sendLocation,
  });

  // Safety poll the active job so a customer cancellation shows up even
  // if the socket drops; relaxed while live events are flowing.
  useEffect(() => {
    if (!realActiveId || !realActiveStatus) return;
    if (["delivered", "cancelled", "expired", "failed"].includes(realActiveStatus)) return;
    const interval = liveConnected ? 20000 : 5000;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    let errors = 0;
    const poll = async () => {
      try {
        const fresh = await getDelivery(realActiveId);
        if (cancelled) return;
        errors = 0;
        if (["cancelled", "expired", "failed"].includes(fresh.status)) {
          setRealActive(null);
          showToast(
            fresh.status === "cancelled"
              ? "The customer cancelled this delivery."
              : "This delivery is no longer active."
          );
          return;
        }
        if (fresh.status === "requested") {
          setRealActive(null);
          showToast("This job went back to available requests.");
          return;
        }
        setRealActive(fresh);
        timer = setTimeout(poll, interval);
      } catch {
        if (cancelled) return;
        errors += 1;
        timer = setTimeout(poll, Math.min(30000, interval * 2 ** errors));
      }
    };
    timer = setTimeout(poll, interval);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [realActiveId, realActiveStatus, liveConnected]);

  // Clear local photo previews when the job changes.
  useEffect(() => {
    setPhotoPreviews({});
    setPhotoError("");
  }, [realActiveId]);

  const uploadRiderPhoto = async (kind: "pickup" | "proof", file: File) => {
    if (!realActive || photoBusyKind) return;
    const preview = URL.createObjectURL(file);
    setPhotoPreviews((current) => ({ ...current, [kind]: preview }));
    setPhotoBusyKind(kind);
    setPhotoError("");
    try {
      const updated = await uploadDeliveryPhoto(realActive.id, kind, file);
      setRealActive(updated);
      showToast(
        kind === "pickup"
          ? "Pickup photo saved. Now enter the pickup code."
          : "Delivery photo saved. Now enter the receiver code."
      );
    } catch (error) {
      setPhotoError(
        error instanceof Error
          ? error.message
          : "That photo did not upload. Check your network and take it again."
      );
    } finally {
      setPhotoBusyKind(null);
    }
  };

  const riderPhotoCapture = (kind: "pickup" | "proof") => {
    if (!realActive) return null;
    const savedUrl =
      kind === "pickup" ? realActive.pickup_photo_url : realActive.proof_photo_url;
    const saved = hasPhotoKind(savedUrl, kind);
    const busy = photoBusyKind === kind;
    const label = kind === "pickup" ? "Take pickup photo" : "Take delivery photo";
    return (
      <div className="mt-5">
        <label
          htmlFor={`rider-${kind}-photo`}
          className="flex min-h-[84px] cursor-pointer items-center gap-4 rounded-3xl border-2 border-dashed border-teal-mint bg-white p-4 transition hover:border-teal active:scale-[0.99]"
        >
          {photoPreviews[kind] ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={photoPreviews[kind]}
              alt={kind === "pickup" ? "Pickup" : "Delivery"}
              className="h-16 w-16 shrink-0 rounded-2xl object-cover"
            />
          ) : (
            <Camera size={28} className="shrink-0 text-teal" aria-hidden />
          )}
          <span>
            <span className="block text-sm font-bold">
              {busy
                ? "Uploading photo…"
                : saved
                  ? `${kind === "pickup" ? "Pickup" : "Delivery"} photo saved — tap to retake`
                  : label}
            </span>
            <span className="block text-xs text-muted-light">
              {kind === "pickup"
                ? "Show the parcel clearly. Required before the pickup code."
                : "Show the parcel at the receiver's door. Required before the receiver code."}
            </span>
          </span>
        </label>
        <input
          id={`rider-${kind}-photo`}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="environment"
          className="sr-only"
          disabled={busy}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) void uploadRiderPhoto(kind, file);
          }}
        />
        {saved && !photoPreviews[kind] && (
          <div className="mt-2.5">
            <DeliveryPhoto
              url={savedUrl}
              label={kind === "pickup" ? "Pickup photo" : "Delivery photo"}
              emptyText="Photo saved"
            />
          </div>
        )}
      </div>
    );
  };

  const acceptReal = async (request: AvailableDelivery) => {
    if (actionBusy) return;
    setActionBusy(true);
    try {
      const delivery = await acceptDelivery(request.id);
      setRealActive(delivery);
      setCode("");
      setCodeError("");
      showToast("Job accepted. Head to pickup and ask the sender for the pickup code.");
    } catch (error) {
      showToast(
        error instanceof Error
          ? error.message
          : "That job is no longer available. Pick another request."
      );
      setRealRequests((list) => list.filter((r) => r.id !== request.id));
    } finally {
      setActionBusy(false);
    }
  };

  const realAction = async (action: () => Promise<Delivery>, doneMessage?: string) => {
    if (!realActive || actionBusy) return;
    setActionBusy(true);
    setCodeError("");
    try {
      const updated = await action();
      setCode("");
      if (updated.status === "delivered") {
        setRealActive(null);
        showToast(
          updated.courier_earning_kobo !== null
            ? `Delivery complete. You earned ${formatKobo(updated.courier_earning_kobo)} after commission — check Earnings for your wallet${
                updated.payment_method === "cash_on_delivery"
                  ? " and any cash you now owe"
                  : ""
              }.`
            : "Delivery complete. The receiver code matched. Check Earnings for your wallet."
        );
        setTab("requests");
      } else if (updated.status === "requested") {
        setRealActive(null);
        showToast("Job released. Another rider can accept it now.");
      } else if (["cancelled", "failed", "expired"].includes(updated.status)) {
        setRealActive(null);
        showToast(doneMessage ?? "This job is closed.");
      } else {
        setRealActive(updated);
        if (doneMessage) showToast(doneMessage);
      }
    } catch (error) {
      setCodeError(
        error instanceof Error ? error.message : "That did not work. Check and try again."
      );
    } finally {
      setActionBusy(false);
    }
  };
  const [step, setStep] = useState(0);
  const [code, setCode] = useState("");
  const [codeError, setCodeError] = useState("");

  const steps = [
    { title: "Go to pickup", body: active ? `${active.pickup}. Call the sender when you arrive.` : "", action: "I have arrived" },
    { title: "Confirm pickup", body: "Ask the sender for the pickup code. Example code: 4821.", action: "Confirm pickup", code: "4821" },
    { title: "Deliver the parcel", body: active ? `Take it to ${active.dropoff}. Receiver: ${active.recipient}.` : "", action: "I have arrived" },
    { title: "Confirm delivery", body: "Ask the receiver for their code. Example code: 7319. Only hand over the parcel after the code matches.", action: "Complete delivery", code: "7319" },
  ];

  const advance = () => {
    const current = steps[step];
    if (current.code && code.trim() !== current.code) {
      setCodeError(`That code does not match. Check it and try again. Example code is ${current.code}.`);
      return;
    }
    setCode("");
    setCodeError("");
    if (step === steps.length - 1 && active) {
      showToast(`Delivery ${active.id} complete. You earned ${formatKobo(active.payKobo)}.`);
      setActive(null);
      setStep(0);
      setTab("earnings");
    } else {
      setStep((s) => s + 1);
    }
  };

  const nav: { id: RiderTab; label: string; icon: typeof House }[] = [
    { id: "requests", label: "Home", icon: House },
    { id: "earnings", label: "Earnings", icon: Wallet },
    { id: "bookings", label: "Bookings", icon: CalendarBlank },
    { id: "profile", label: "Profile", icon: User },
  ];

  return (
    <>
      <main className="scrollbar-hide flex-1 overflow-y-auto px-5 pb-6 pt-6">
        <header className="flex items-start justify-between gap-3">
          <div>
            <Logo size={32} />
            <h1 className="mt-4 text-xl font-bold tracking-tight">
              {tab === "requests" ? "Available requests" : tab === "earnings" ? "Your earnings" : tab === "bookings" ? "Bookings" : "Rider profile"}
            </h1>
            <p className="mt-1 text-sm text-muted-light">
              {riderName} · {riderPlate}
              {!isRider && " · example rider"}
            </p>
          </div>
          <button
            type="button"
            aria-pressed={online}
            onClick={toggleOnline}
            disabled={availabilityBusy}
            className={`min-h-[48px] shrink-0 rounded-full px-4 text-sm font-bold transition active:scale-95 disabled:opacity-50 ${
              online ? "bg-teal text-white" : "bg-teal-input text-ink"
            }`}
          >
            {availabilityBusy ? "Updating…" : online ? "Online" : "Go online"}
          </button>
        </header>

        {!isRider ? (
          <div className="mt-5 rounded-3xl bg-teal-soft p-5">
            <p className="font-bold">Sign in as a rider</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-light">
              Requests below are examples. Sign in with your phone number to
              finish rider onboarding and see your approval status.
            </p>
            <button type="button" className="btn-primary mt-4" onClick={onSignIn}>
              Sign in as a rider
            </button>
          </div>
        ) : !courierProfile ? (
          <div className="mt-5 rounded-3xl bg-cream p-5">
            <p className="font-bold text-cream-text">Finish your rider details</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-light">
              Add your licence and vehicle details so an admin can approve you.
              You cannot go online before that.
            </p>
            <button type="button" className="btn-primary mt-4" onClick={onSignIn}>
              Add rider details
            </button>
          </div>
        ) : courierProfile.status !== "approved" ? (
          <div className="mt-5 rounded-3xl bg-cream p-5" role="status">
            <p className="font-bold text-cream-text">
              {courierProfile.status === "rejected"
                ? "Your rider account was not approved"
                : courierProfile.status === "suspended"
                  ? "Your rider account is suspended"
                  : "Waiting for approval"}
            </p>
            <p className="mt-1 text-sm leading-relaxed text-muted-light">
              {courierProfile.status === "pending"
                ? "Upload your documents in the Profile tab. An admin checks each one, then approves your rider account. You cannot go online until then. Requests below are examples."
                : "Please contact RouteFlow support so we can tell you what to do next. Requests below are examples."}
            </p>
          </div>
        ) : null}

        {isApproved && !documentsReady && (
          <div className="mt-5 rounded-3xl bg-cream p-5" role="status">
            <p className="font-bold text-cream-text">A document needs attention</p>
            <p className="mt-1 text-sm leading-relaxed text-muted-light">
              One of your required documents is missing, expired, rejected,
              or waiting for review, so you cannot go online yet. Open the
              Profile tab to see exactly what is needed.
            </p>
            <button
              type="button"
              className="btn-primary mt-4"
              onClick={() => setTab("profile")}
            >
              Check my documents
            </button>
          </div>
        )}

        {availabilityError && (
          <p role="alert" className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
            <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
            {availabilityError}
          </p>
        )}

        {realMode && (
          <p
            role="status"
            className={`mt-4 flex items-start gap-2 rounded-2xl px-4 py-3 text-sm font-semibold ${
              locationError
                ? "bg-cream text-cream-text"
                : "bg-teal-soft text-teal-deep"
            }`}
          >
            <NavigationArrow size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
            <span>
              {locationError ||
                (liveConnected
                  ? "Live. The customer can see you coming while you keep the app open."
                  : "Reconnecting live updates… Your location still sends when the network allows. Keep the app open while delivering.")}
            </span>
          </p>
        )}

        {tab === "requests" && !active && !realActive && (
          <div className="mt-5 animate-fade-up">
            {realMode ? (
              <>
                {requestsError && (
                  <p role="status" className="mb-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
                    <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
                    {requestsError}
                  </p>
                )}
                {realRequests.filter((r) => !dismissedIds.includes(r.id)).length === 0 ? (
                  <div className="rounded-3xl bg-teal-input p-6 text-center">
                    <Package size={44} className="mx-auto text-teal" aria-hidden />
                    <p className="mt-3 font-bold">No requests right now</p>
                    <p className="mt-1 text-sm leading-relaxed text-muted-light">
                      You are online and this list refreshes every few seconds.
                      Stay near busy areas like Wuse or Banex, and keep the
                      app open so customers can see you coming.
                    </p>
                  </div>
                ) : (
                  <ul className="space-y-4">
                    {realRequests
                      .filter((r) => !dismissedIds.includes(r.id))
                      .map((req) => (
                        <li key={req.id} className="rounded-3xl border-2 border-teal-input bg-white p-5 shadow-card animate-fade-up">
                          <div className="flex items-start justify-between gap-3">
                            <span>
                              <span className="block font-bold">
                                {packageLabel(req.package_type)}
                                {req.quantity > 1 ? ` · ${req.quantity} items` : ""}
                                {req.fragile ? " · Fragile" : ""}
                              </span>
                              <span className="block text-sm text-muted-light">
                                Receiver: {req.receiver_first_name}
                                {req.scheduled_for
                                  ? ` · Pickup ${formatLagosDateTime(req.scheduled_for)}`
                                  : ""}
                              </span>
                            </span>
                            <span className="text-right">
                              <span className="tnum block text-lg font-bold text-teal">
                                {formatKobo(req.total_kobo)}
                              </span>
                              <span className="block text-xs text-muted-light">Delivery total</span>
                            </span>
                          </div>
                          <div className="mt-4 space-y-2.5 text-sm">
                            <p className="flex gap-2.5">
                              <span aria-hidden className="mt-1.5 h-3 w-3 shrink-0 rounded-full border-[3px] border-teal bg-white" />
                              <span><span className="font-semibold text-muted-light">Pickup · </span>{req.pickup_address}</span>
                            </p>
                            <p className="flex gap-2.5">
                              <MapPin size={18} weight="fill" className="shrink-0 text-teal-deep" aria-hidden />
                              <span><span className="font-semibold text-muted-light">Drop off · </span>{req.dropoff_address}</span>
                            </p>
                            <p className="flex flex-wrap items-center gap-2 text-muted-light">
                              {vehicleIcon(req.vehicle_type, 20)}
                              {req.distance_km ? `${req.distance_km.toFixed(1)} km` : ""}
                              {req.duration_min ? ` · about ${req.duration_min} mins` : ""}
                              <span className="rounded-full bg-teal-soft px-2.5 py-1 text-xs font-bold text-teal-deep">
                                {req.who_pays === "receiver" ? "Receiver pays" : "Sender pays"} ·{" "}
                                {req.payment_method === "cash_on_delivery"
                                  ? "Cash on delivery"
                                  : req.payment_method === "card"
                                    ? "Card"
                                    : "Transfer"}
                              </span>
                              {req.payment_method === "cash_on_delivery" && (
                                <span className="rounded-full bg-cream px-2.5 py-1 text-xs font-bold text-cream-text">
                                  {req.who_pays === "receiver"
                                    ? `Collect ${formatKobo(req.cash_to_collect_kobo)} cash at the door${req.cod_amount_kobo > 0 ? ` (fee ${formatKobo(req.total_kobo)} + shop cash ${formatKobo(req.cod_amount_kobo)})` : ""}`
                                    : `Collect ${formatKobo(req.total_kobo)} fee at pickup${req.cod_amount_kobo > 0 ? ` + ${formatKobo(req.cod_amount_kobo)} shop cash at the door` : ""}`}
                                </span>
                              )}
                              {req.payment_method !== "cash_on_delivery" && (
                                <span className="rounded-full bg-teal-mint px-2.5 py-1 text-xs font-bold text-teal-deep">
                                  Paid in app — no cash to collect
                                </span>
                              )}
                            </p>
                          </div>
                          <div className="mt-4 grid grid-cols-2 gap-2.5">
                            <button
                              type="button"
                              className="btn-secondary"
                              disabled={actionBusy}
                              onClick={() => {
                                setDismissedIds((ids) => [...ids, req.id]);
                                showToast("Request hidden. Other riders can still accept it.");
                              }}
                            >
                              Reject
                            </button>
                            <button
                              type="button"
                              className="btn-primary"
                              disabled={actionBusy}
                              onClick={() => void acceptReal(req)}
                            >
                              {actionBusy ? "Accepting…" : "Accept"}
                            </button>
                          </div>
                        </li>
                      ))}
                  </ul>
                )}
              </>
            ) : !online ? (

              <div className="rounded-3xl bg-teal-input p-6 text-center">
                <Motorcycle size={44} className="mx-auto text-teal" aria-hidden />
                <p className="mt-3 font-bold">You are offline</p>
                <p className="mt-1 text-sm leading-relaxed text-muted-light">
                  Go online when you are ready. Requests near you will show here with pickup, drop-off, and pay.
                </p>
                <button type="button" className="btn-primary mt-5" onClick={toggleOnline} disabled={availabilityBusy}>
                  {availabilityBusy ? "Updating…" : "Go online"}
                </button>
              </div>
            ) : requests.length === 0 ? (
              <div className="rounded-3xl bg-teal-input p-6 text-center">
                <Package size={44} className="mx-auto text-teal" aria-hidden />
                <p className="mt-3 font-bold">No requests right now</p>
                <p className="mt-1 text-sm leading-relaxed text-muted-light">
                  Stay near Wuse or Banex. New jobs usually come in quickly at busy times.
                </p>
                <button type="button" className="btn-secondary mt-5" onClick={() => setRequests(RIDER_REQUESTS)}>
                  Show example requests again
                </button>
              </div>
            ) : (
              <>
              <p className="helper mb-3">Example requests — sign in as an approved rider and go online to see real jobs.</p>
              <ul className="space-y-4">
                {requests.map((req) => (
                  <li key={req.id} className="rounded-3xl border-2 border-teal-input bg-white p-5 shadow-card animate-fade-up">
                    <div className="flex items-start justify-between gap-3">
                      <span>
                        <span className="block font-bold">{req.category}</span>
                        <span className="block text-sm text-muted-light">Recipient: {req.recipient}</span>
                      </span>
                      <span className="text-right">
                        <span className="tnum block text-lg font-bold text-teal">{formatKobo(req.payKobo)}</span>
                        <span className="block text-xs text-muted-light">Example pay</span>
                      </span>
                    </div>
                    <div className="mt-4 space-y-2.5 text-sm">
                      <p className="flex gap-2.5">
                        <span aria-hidden className="mt-1.5 h-3 w-3 shrink-0 rounded-full border-[3px] border-teal bg-white" />
                        <span><span className="font-semibold text-muted-light">Pickup · </span>{req.pickup}</span>
                      </p>
                      <p className="flex gap-2.5">
                        <MapPin size={18} weight="fill" className="shrink-0 text-teal-deep" aria-hidden />
                        <span><span className="font-semibold text-muted-light">Drop off · </span>{req.dropoff}</span>
                      </p>
                      <p className="flex items-center gap-2 text-muted-light">
                        {vehicleIcon("bike", 20)}
                        {req.distanceKm.toFixed(1)} km
                        {req.codKobo > 0 && (
                          <span className="rounded-full bg-cream px-2.5 py-1 text-xs font-bold text-cream-text">
                            Collect {formatKobo(req.codKobo)} cash
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="mt-4 grid grid-cols-2 gap-2.5">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => {
                          setRequests((list) => list.filter((r) => r.id !== req.id));
                          showToast(`Request ${req.id} passed to another rider.`);
                        }}
                      >
                        Reject
                      </button>
                      <button
                        type="button"
                        className="btn-primary"
                        onClick={() => {
                          setActive(req);
                          setStep(0);
                          setRequests((list) => list.filter((r) => r.id !== req.id));
                        }}
                      >
                        Accept
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
              </>
            )}
          </div>
        )}

        {tab === "requests" && active && !realActive && (
          <div className="mt-5 animate-fade-up">
            <div className="overflow-hidden rounded-3xl border-2 border-teal-input">
              <AbujaMap pickup={active.pickup} dropoff={active.dropoff} progress={step < 2 ? 0.08 : step === 2 ? 0.55 : 0.96} className="h-[220px] w-full" />
            </div>
            <div className="mt-4 rounded-3xl bg-teal-soft p-5">
              <p className="text-sm font-bold text-teal">Active job · {active.id}</p>
              <h2 className="mt-1 text-lg font-bold">{steps[step].title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-light">{steps[step].body}</p>
              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between gap-3"><dt className="text-muted-light">Parcel</dt><dd className="font-semibold">{active.category}</dd></div>
                <div className="flex justify-between gap-3"><dt className="text-muted-light">You earn</dt><dd className="tnum font-bold text-teal">{formatKobo(active.payKobo)}</dd></div>
                {active.codKobo > 0 && (
                  <div className="flex justify-between gap-3"><dt className="text-muted-light">Collect cash</dt><dd className="tnum font-bold">{formatKobo(active.codKobo)}</dd></div>
                )}
              </dl>
              {steps[step].code && (
                <div className="mt-5">
                  <label className="label" htmlFor="rider-code">Enter the 4-digit code</label>
                  <input
                    id="rider-code"
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    placeholder="0000"
                    className="input-field tnum text-center text-[26px] font-bold tracking-[0.35em]"
                    aria-invalid={Boolean(codeError)}
                  />
                  {codeError && <p role="alert" className="field-error">{codeError}</p>}
                </div>
              )}
              <button type="button" className="btn-primary mt-5" onClick={advance}>
                {steps[step].action}
              </button>
              <div className="mt-3 grid grid-cols-2 gap-2.5">
                <a href="tel:+2348035550142" className="btn-secondary">
                  <Phone size={20} weight="bold" aria-hidden /> Call
                </a>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => showToast("Navigation opens in Google Maps in the full app.")}
                >
                  <NavigationArrow size={20} weight="bold" aria-hidden /> Navigate
                </button>
              </div>
              <button
                type="button"
                className="mt-3 min-h-[48px] w-full text-sm font-semibold text-danger-light underline underline-offset-4"
                onClick={() => {
                  showToast("Support will call you now. Stay with the parcel if you already picked it up.");
                }}
              >
                I have a problem with this job
              </button>
            </div>
          </div>
        )}

        {tab === "requests" && realActive && (
          <div className="mt-5 animate-fade-up">
            <div className="overflow-hidden rounded-3xl border-2 border-teal-input">
              <AbujaMap
                pickup={realActive.pickup_address}
                dropoff={realActive.dropoff_address}
                nearbyRiders={false}
                riderLatLng={
                  ownLocation ??
                  (realActive.courier_location
                    ? {
                        lat: realActive.courier_location.lat,
                        lng: realActive.courier_location.lng,
                      }
                    : null)
                }
                className="h-[220px] w-full"
              />
            </div>
            <div className="mt-4 rounded-3xl bg-teal-soft p-5">
              <p className="text-sm font-bold text-teal">
                Active job · {realActive.id.slice(0, 8).toUpperCase()}
              </p>
              <h2 className="mt-1 text-lg font-bold">
                {realActive.status === "assigned" && !realActive.arrived_pickup_at
                  ? "Go to pickup"
                  : realActive.status === "assigned"
                    ? "Confirm pickup"
                    : realActive.status === "picked_up"
                      ? "Parcel picked up"
                      : "Deliver the parcel"}
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-light">
                {realActive.status === "assigned" && !realActive.arrived_pickup_at
                  ? `Pick up from ${realActive.pickup_address}. Tap below when you arrive, then ask the sender for the pickup code.`
                  : realActive.status === "assigned"
                    ? "Take a pickup photo, then ask the sender for the pickup code. Only take the parcel after the code matches."
                    : realActive.status === "picked_up"
                      ? `Take it to ${realActive.dropoff_address}. Receiver: ${realActive.receiver_name}.`
                      : `Take a delivery photo, then ask ${realActive.receiver_name} for their receiver code. Only hand over the parcel after the code matches.`}
              </p>
              <dl className="mt-4 space-y-2 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-muted-light">Parcel</dt>
                  <dd className="font-semibold">
                    {packageLabel(realActive.package_type)}
                    {realActive.quantity > 1 ? ` · ${realActive.quantity} items` : ""}
                    {realActive.fragile ? " · Fragile" : ""}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted-light">Pickup</dt>
                  <dd className="text-right font-semibold">{realActive.pickup_address}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted-light">Drop off</dt>
                  <dd className="text-right font-semibold">{realActive.dropoff_address}</dd>
                </div>
                {realActive.gate_instruction && (
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted-light">Gate instruction</dt>
                    <dd className="text-right font-semibold">{realActive.gate_instruction}</dd>
                  </div>
                )}
                <div className="flex justify-between gap-3">
                  <dt className="text-muted-light">Delivery total</dt>
                  <dd className="tnum font-bold text-teal">{formatKobo(realActive.total_kobo)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-muted-light">Payment</dt>
                  <dd className="font-semibold">
                    {realActive.who_pays === "receiver" ? "Receiver pays" : "Sender pays"} ·{" "}
                    {realActive.payment_method === "cash_on_delivery"
                      ? "Cash on delivery"
                      : realActive.payment_method === "card"
                        ? "Card"
                        : "Transfer"}
                  </dd>
                </div>
                {realActive.payment_method === "cash_on_delivery" && (
                  <>
                    <div className="flex justify-between gap-3">
                      <dt className="text-muted-light">
                        {realActive.who_pays === "receiver"
                          ? "Collect cash at the door"
                          : "Collect fee cash at pickup"}
                      </dt>
                      <dd className="tnum font-bold">
                        {formatKobo(
                          realActive.who_pays === "receiver"
                            ? realActive.cash_to_collect_kobo
                            : realActive.total_kobo
                        )}
                      </dd>
                    </div>
                    {realActive.cod_amount_kobo > 0 && (
                      <div className="flex justify-between gap-3">
                        <dt className="text-muted-light">Of which shop cash (goods)</dt>
                        <dd className="tnum font-semibold">
                          {formatKobo(realActive.cod_amount_kobo)}
                        </dd>
                      </div>
                    )}
                    {realActive.who_pays === "sender" &&
                      realActive.cod_amount_kobo > 0 && (
                        <div className="flex justify-between gap-3">
                          <dt className="text-muted-light">Collect shop cash at the door</dt>
                          <dd className="tnum font-bold">
                            {formatKobo(realActive.cod_amount_kobo)}
                          </dd>
                        </div>
                      )}
                  </>
                )}
                {realActive.payment_method !== "cash_on_delivery" && (
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted-light">Payment</dt>
                    <dd className="font-semibold text-teal-deep">
                      Paid in app — do not collect cash
                    </dd>
                  </div>
                )}
                {realActive.courier_earning_kobo !== null && (
                  <div className="flex justify-between gap-3">
                    <dt className="text-muted-light">You earn (after commission)</dt>
                    <dd className="tnum font-bold text-teal">
                      {formatKobo(realActive.courier_earning_kobo)}
                    </dd>
                  </div>
                )}
              </dl>

              {realActive.status === "assigned" && riderPhotoCapture("pickup")}
              {realActive.status === "in_transit" && riderPhotoCapture("proof")}
              {photoError && (
                <p role="alert" className="field-error mt-3">{photoError}</p>
              )}

              {(realActive.status === "assigned" && realActive.arrived_pickup_at) ||
              realActive.status === "in_transit" ? (
                <div className="mt-5">
                  <label className="label" htmlFor="real-rider-code">
                    Enter the 4-digit {realActive.status === "in_transit" ? "receiver" : "pickup"} code
                  </label>
                  <input
                    id="real-rider-code"
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    placeholder="0000"
                    className="input-field tnum text-center text-[26px] font-bold tracking-[0.35em]"
                    aria-invalid={Boolean(codeError)}
                  />
                  {codeError && <p role="alert" className="field-error">{codeError}</p>}
                </div>
              ) : codeError ? (
                <p role="alert" className="field-error mt-4">{codeError}</p>
              ) : null}

              {realActive.status === "assigned" && !realActive.arrived_pickup_at && (
                <button
                  type="button"
                  className="btn-primary mt-5"
                  disabled={actionBusy}
                  onClick={() =>
                    void realAction(
                      () => arriveAtPickup(realActive.id),
                      "Arrival saved. Ask the sender for the pickup code."
                    )
                  }
                >
                  {actionBusy ? "Saving…" : "I have arrived"}
                </button>
              )}
              {realActive.status === "assigned" && realActive.arrived_pickup_at && (
                <button
                  type="button"
                  className="btn-primary mt-5"
                  disabled={
                    actionBusy ||
                    code.length !== 4 ||
                    photoBusyKind !== null ||
                    !hasPhotoKind(realActive.pickup_photo_url, "pickup")
                  }
                  onClick={() =>
                    void realAction(
                      () => pickupDelivery(realActive.id, code),
                      "Pickup confirmed. Tap “I am on my way” when you leave."
                    )
                  }
                >
                  {actionBusy
                    ? "Checking code…"
                    : !hasPhotoKind(realActive.pickup_photo_url, "pickup")
                      ? "Take a pickup photo first"
                      : "Confirm pickup"}
                </button>
              )}
              {realActive.status === "picked_up" && (
                <button
                  type="button"
                  className="btn-primary mt-5"
                  disabled={actionBusy}
                  onClick={() =>
                    void realAction(
                      () => startTransit(realActive.id),
                      "On your way. The customer can see the parcel has left pickup."
                    )
                  }
                >
                  {actionBusy ? "Saving…" : "I am on my way"}
                </button>
              )}
              {realActive.status === "in_transit" &&
                realActive.payment_method === "cash_on_delivery" && (
                  <p className="mt-5 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text" role="status">
                    Collect the cash first:{" "}
                    {realActive.who_pays === "receiver"
                      ? `${formatKobo(realActive.cash_to_collect_kobo)} from the receiver`
                      : realActive.cod_amount_kobo > 0
                        ? `${formatKobo(realActive.cod_amount_kobo)} shop cash from the receiver (fee was at pickup)`
                        : "the fee was collected at pickup"}
                    . Then ask for the receiver code before handing over the
                    parcel.
                  </p>
                )}
              {realActive.status === "in_transit" && (
                <button
                  type="button"
                  className="btn-primary mt-5"
                  disabled={
                    actionBusy ||
                    code.length !== 4 ||
                    photoBusyKind !== null ||
                    !hasPhotoKind(realActive.proof_photo_url, "proof")
                  }
                  onClick={() =>
                    void realAction(() => completeDelivery(realActive.id, code))
                  }
                >
                  {actionBusy
                    ? "Checking code…"
                    : !hasPhotoKind(realActive.proof_photo_url, "proof")
                      ? "Take a delivery photo first"
                      : "Complete delivery"}
                </button>
              )}

              <div className="mt-3 grid grid-cols-2 gap-2.5">
                <a
                  href={`tel:${realActive.receiver_phone.replace(/\s/g, "")}`}
                  className="btn-secondary"
                >
                  <Phone size={20} weight="bold" aria-hidden /> Call receiver
                </a>
                <a
                  href={`https://www.google.com/maps/dir/?api=1&destination=${
                    realActive.status === "assigned"
                      ? `${realActive.pickup_lat},${realActive.pickup_lng}`
                      : `${realActive.dropoff_lat},${realActive.dropoff_lng}`
                  }`}
                  target="_blank"
                  rel="noreferrer"
                  className="btn-secondary"
                >
                  <NavigationArrow size={20} weight="bold" aria-hidden /> Navigate
                </a>
              </div>

              {realActive.status === "assigned" ? (
                <button
                  type="button"
                  className="mt-3 min-h-[48px] w-full text-sm font-semibold text-danger-light underline underline-offset-4 disabled:opacity-50"
                  disabled={actionBusy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Drop this job? It will go back to available requests for another rider."
                      )
                    ) {
                      void realAction(() =>
                        cancelDelivery(realActive.id, "Rider could not do this job")
                      );
                    }
                  }}
                >
                  I cannot do this job
                </button>
              ) : (
                <button
                  type="button"
                  className="mt-3 min-h-[48px] w-full text-sm font-semibold text-danger-light underline underline-offset-4 disabled:opacity-50"
                  disabled={actionBusy}
                  onClick={() => {
                    if (
                      window.confirm(
                        "Report a problem and close this delivery as failed? Only do this if you cannot complete it."
                      )
                    ) {
                      void realAction(
                        () => failDelivery(realActive.id, "Rider reported a problem in the app"),
                        "Delivery marked as failed. Support will follow up with the customer."
                      );
                    }
                  }}
                >
                  I have a problem with this job
                </button>
              )}
            </div>
          </div>
        )}

        {tab === "earnings" && (
          <div className="mt-5 animate-fade-up">
            <h1 className="text-xl font-bold">Earnings and wallet</h1>
            <p className="mb-5 mt-1 text-sm text-muted-light">
              Real earnings after commission, cash you owe, remittances, and
              payouts.
            </p>
            <WalletPanel
              user={isRider ? user : null}
              variant="rider"
              onSignIn={onSignIn}
            />
          </div>
        )}

        {tab === "bookings" && (
          <div className="mt-5 animate-fade-up">
            <div className="rounded-3xl bg-teal-input p-6 text-center">
              <CalendarBlank size={44} className="mx-auto text-teal" aria-hidden />
              <p className="mt-3 font-bold">No scheduled bookings yet</p>
              <p className="mt-1 text-sm leading-relaxed text-muted-light">
                When a shop books you for a set time, it will show here with pickup and pay.
              </p>
            </div>
            <h2 className="mt-6 text-base font-bold">Completed today</h2>
            <ul className="mt-3 space-y-2.5">
              {["RF-1047 · Wuse to Maitama", "RF-1041 · Banex to Jabi"].map((label) => (
                <li key={label} className="flex items-center gap-3 rounded-2xl bg-teal-soft p-4 text-sm font-semibold">
                  <Check size={20} weight="bold" className="text-teal" aria-hidden /> {label}
                </li>
              ))}
            </ul>
          </div>
        )}

        {tab === "profile" && (
          <div className="mt-5 animate-fade-up">
            <div className="flex items-center gap-4 rounded-3xl bg-teal-soft p-5">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-teal font-bold text-white">
                {isRider && user.full_name
                  ? user.full_name.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase()
                  : RIDER.initials}
              </span>
              <span className="min-w-0">
                <span className="block truncate font-bold">{riderName}</span>
                {isRider ? (
                  <>
                    <span className="tnum block text-sm text-muted-light">{formatNigerianPhone(user.phone)}</span>
                    <span className="block text-sm font-semibold text-teal-deep">
                      {courierProfile
                        ? courierProfile.status === "approved"
                          ? "Approved rider"
                          : courierProfile.status === "pending"
                            ? "Waiting for approval"
                            : `Status: ${courierProfile.status}`
                        : "Rider details not finished"}
                      {courierProfile?.vehicles[0]
                        ? ` · ${courierProfile.vehicles[0].color} ${courierProfile.vehicles[0].make} ${courierProfile.vehicles[0].model} · ${courierProfile.vehicles[0].plate_number}`
                        : ""}
                    </span>
                  </>
                ) : (
                  <>
                    <span className="flex items-center gap-1 text-sm text-muted-light">
                      <Star size={16} weight="fill" className="text-cream-deep" aria-hidden />
                      {RIDER.rating} · {RIDER.completedDeliveries.toLocaleString()} deliveries
                    </span>
                    <span className="block text-sm text-muted-light">{RIDER.vehicle} · {RIDER.plate} · example profile</span>
                  </>
                )}
              </span>
            </div>
            {isRider && courierProfile && (
              <div className="mt-5">
                <RiderDocuments
                  profile={courierProfile}
                  onProfileChange={onProfileChange}
                />
              </div>
            )}
            <ul className="mt-5 space-y-2">
              {[
                ["Bank account", "Where Friday payments go"],
                ["Help and support", "Call or WhatsApp the RouteFlow team"],
              ].map(([label, note]) => (
                <li key={label}>
                  <button
                    type="button"
                    onClick={() => showToast(`${label} will open here in the full app.`)}
                    className="min-h-[64px] w-full rounded-2xl px-3 text-left transition hover:bg-teal-input active:scale-[0.99]"
                  >
                    <span className="block text-sm font-bold">{label}</span>
                    <span className="block text-xs text-muted-light">{note}</span>
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" className="btn-secondary mt-5" onClick={onExit}>
              Switch to customer app
            </button>
            {isRider ? (
              <button type="button" className="btn-secondary mt-3" onClick={onSignOut}>
                Sign out
              </button>
            ) : (
              <button type="button" className="btn-primary mt-3" onClick={onSignIn}>
                Sign in as a rider
              </button>
            )}
          </div>
        )}
      </main>

      <nav aria-label="Rider" className="z-30 grid shrink-0 grid-cols-4 border-t border-teal-input bg-white px-2 pb-[max(env(safe-area-inset-bottom),10px)] pt-2">
        {nav.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            aria-current={tab === id ? "page" : undefined}
            onClick={() => setTab(id)}
            className={`flex min-h-[56px] flex-col items-center justify-center gap-1 rounded-2xl text-xs font-semibold transition active:scale-95 ${
              tab === id ? "bg-teal-soft text-teal" : "text-muted-light hover:bg-teal-input"
            }`}
          >
            <Icon size={24} weight={tab === id ? "fill" : "regular"} aria-hidden />
            {label}
          </button>
        ))}
      </nav>
    </>
  );
}

/**
 * Real wallet from the server ledger. Positive balance = RouteFlow owes
 * the rider (withdrawable); negative = rider owes COD cash/commission
 * and must remit. Customers see their payment history. Guests never see
 * example money here.
 */
function WalletPanel({
  user,
  variant,
  onSignIn,
}: {
  user: AuthUser | null;
  variant: "customer" | "rider";
  onSignIn: () => void;
}) {
  const [wallet, setWallet] = useState<WalletData | null>(null);
  const [earnings, setEarnings] = useState<CourierEarnings | null>(null);
  const [payouts, setPayouts] = useState<Payout[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [remitEmail, setRemitEmail] = useState("");
  const [payoutAmount, setPayoutAmount] = useState("");
  const [bankName, setBankName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [accountName, setAccountName] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const userId = user?.id;
  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    (async () => {
      try {
        const [walletData, earningsData, payoutData] = await Promise.all([
          getWallet(),
          variant === "rider" ? getCourierEarnings() : Promise.resolve(null),
          variant === "rider" ? listMyPayouts() : Promise.resolve([]),
        ]);
        if (cancelled) return;
        setWallet(walletData);
        setEarnings(earningsData);
        setPayouts(payoutData);
        if (walletData.withdrawable_kobo > 0) {
          setPayoutAmount(String(Math.floor(walletData.withdrawable_kobo / 100)));
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "We could not load your wallet. Check your network and try again."
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [userId, variant, reloadKey]);

  if (!user) {
    return (
      <div className="rounded-3xl bg-teal-soft p-5">
        <p className="font-bold">Sign in to see your wallet</p>
        <p className="mt-1 text-sm leading-relaxed text-muted-light">
          {variant === "rider"
            ? "Your earnings, cash you owe, remittances, and payouts show here after you sign in as a rider."
            : "Your card and transfer payments show here after you sign in. Cash on delivery is paid to the rider directly."}
        </p>
        <button type="button" className="btn-primary mt-4" onClick={onSignIn}>
          Sign in with phone number
        </button>
      </div>
    );
  }

  const remit = async () => {
    if (!wallet || busy) return;
    setBusy(true);
    setActionError("");
    try {
      const checkout = await initializeRemittance({
        email: remitEmail.trim() || user.email || undefined,
      });
      window.location.href = checkout.authorization_url;
    } catch (remitError) {
      setActionError(
        remitError instanceof Error
          ? remitError.message
          : "We could not start remittance. Try again, or pay cash at the office."
      );
      setBusy(false);
    }
  };

  const submitPayout = async () => {
    if (!wallet || busy) return;
    const amountNaira = Number(payoutAmount.replace(/[,\s]/g, ""));
    if (!Number.isFinite(amountNaira) || amountNaira <= 0) {
      setActionError("Enter the amount you want to withdraw, in naira.");
      return;
    }
    if (Math.round(amountNaira * 100) > wallet.withdrawable_kobo) {
      setActionError(
        `You can withdraw up to ${formatKobo(wallet.withdrawable_kobo)} right now.`
      );
      return;
    }
    if (!bankName.trim() || !accountName.trim()) {
      setActionError("Add your bank name and the account name.");
      return;
    }
    if (!/^\d{10}$/.test(accountNumber.trim())) {
      setActionError("Account number must be exactly 10 digits.");
      return;
    }
    setBusy(true);
    setActionError("");
    setNotice("");
    try {
      await requestPayout({
        amountKobo: Math.round(amountNaira * 100),
        bankName: bankName.trim(),
        accountNumber: accountNumber.trim(),
        accountName: accountName.trim(),
      });
      setNotice(
        "Payout requested. The amount is held from your balance while the team sends it to your bank."
      );
      setReloadKey((key) => key + 1);
    } catch (payoutError) {
      setActionError(
        payoutError instanceof Error
          ? payoutError.message
          : "We could not request that payout. Try again in a moment."
      );
    } finally {
      setBusy(false);
    }
  };

  if (loading && !wallet) {
    return <p className="helper" aria-live="polite">Loading your wallet…</p>;
  }
  if (error && !wallet) {
    return (
      <div className="rounded-3xl bg-cream p-5 text-cream-text">
        <p className="font-bold">Wallet did not load</p>
        <p className="mt-1 text-sm" role="alert">{error}</p>
        <button
          type="button"
          className="btn-secondary mt-4"
          onClick={() => setReloadKey((key) => key + 1)}
        >
          Try again
        </button>
      </div>
    );
  }
  if (!wallet) return null;

  const owed = wallet.owed_kobo;
  const withdrawable = wallet.withdrawable_kobo;

  return (
    <div>
      <div
        className={`rounded-3xl p-6 ${owed > 0 ? "bg-cream text-cream-text" : "bg-teal text-white"}`}
      >
        <p className={`text-sm ${owed > 0 ? "" : "text-teal-mint"}`}>
          {variant === "customer"
            ? "Wallet balance"
            : owed > 0
              ? "You owe RouteFlow"
              : "Available to withdraw"}
        </p>
        <p className="tnum mt-2 text-[34px] font-bold leading-none">
          {formatKobo(variant === "customer" ? wallet.balance_kobo : owed > 0 ? owed : withdrawable)}
        </p>
        <p className={`mt-3 text-sm leading-relaxed ${owed > 0 ? "" : "text-white/85"}`}>
          {variant === "customer"
            ? "Card and transfer payments are listed below. Cash on delivery goes to the rider, and goods cash collected for you is settled by RouteFlow."
            : owed > 0
              ? "This is commission and shop cash from cash-on-delivery jobs. Remit it online, or pay cash at the office and ask the team to record it."
              : "This is delivery earnings after commission. Request a payout to your bank below."}
        </p>
        {variant === "rider" && !wallet.can_work && (
          <p className="mt-3 rounded-2xl bg-white/70 px-4 py-3 text-sm font-bold" role="alert">
            You cannot go online or accept new jobs until you remit enough to
            get back under the {formatKobo(wallet.debt_limit_kobo)} limit.
          </p>
        )}
      </div>

      {variant === "rider" && earnings && (
        <div className="mt-4 grid grid-cols-3 gap-2.5 text-center">
          {[
            ["Today", earnings.today_kobo],
            ["This week", earnings.this_week_kobo],
            ["This month", earnings.this_month_kobo],
          ].map(([label, amount]) => (
            <div key={label as string} className="rounded-3xl bg-teal-input p-4">
              <p className="text-xs font-semibold text-muted-light">{label}</p>
              <p className="tnum mt-1 text-base font-bold">{formatKobo(amount as number)}</p>
              <p className="text-[11px] text-muted-light">earnings</p>
            </div>
          ))}
        </div>
      )}
      {variant === "rider" && earnings && earnings.pending_payout_kobo > 0 && (
        <p className="helper mt-3">
          {formatKobo(earnings.pending_payout_kobo)} payout is pending with
          the team and already held from your balance.
        </p>
      )}

      {notice && (
        <p className="mt-4 rounded-2xl bg-teal-mint px-4 py-3 text-sm font-semibold text-teal-deep" role="status">
          {notice}
        </p>
      )}
      {actionError && (
        <p className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text" role="alert">
          <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
          {actionError}
        </p>
      )}

      {variant === "rider" && owed > 0 && (
        <div className="mt-5 rounded-3xl border-2 border-cream p-5">
          <h2 className="text-base font-bold">Remit {formatKobo(owed)}</h2>
          <p className="mt-1 text-sm leading-relaxed text-muted-light">
            Pay by card or transfer on Paystack&apos;s secure page. Your
            balance updates as soon as Paystack confirms.
          </p>
          {!user.email && (
            <div className="mt-4">
              <label className="label" htmlFor="remit-email">Email for the Paystack receipt</label>
              <input
                id="remit-email"
                type="email"
                value={remitEmail}
                onChange={(e) => setRemitEmail(e.target.value)}
                placeholder="you@example.com"
                autoComplete="email"
                className="input-field"
              />
            </div>
          )}
          <button type="button" className="btn-primary mt-4" onClick={() => void remit()} disabled={busy}>
            {busy ? "Opening secure payment…" : `Remit now · ${formatKobo(owed)}`}
          </button>
        </div>
      )}

      {variant === "rider" && withdrawable > 0 && (
        <div className="mt-5 rounded-3xl border-2 border-teal-input p-5">
          <h2 className="text-base font-bold">Request payout</h2>
          <p className="mt-1 text-sm leading-relaxed text-muted-light">
            The team sends payouts by bank transfer after checking the
            request. The amount is held from your balance straight away.
          </p>
          <label className="label mt-4" htmlFor="payout-amount">Amount in naira</label>
          <input
            id="payout-amount"
            value={payoutAmount}
            onChange={(e) => setPayoutAmount(e.target.value)}
            inputMode="numeric"
            className="input-field tnum"
          />
          <label className="label mt-4" htmlFor="payout-bank">Bank name</label>
          <input
            id="payout-bank"
            value={bankName}
            onChange={(e) => setBankName(e.target.value)}
            placeholder="Example: GTBank"
            className="input-field"
          />
          <label className="label mt-4" htmlFor="payout-account-number">Account number</label>
          <input
            id="payout-account-number"
            value={accountNumber}
            onChange={(e) => setAccountNumber(e.target.value.replace(/\D/g, "").slice(0, 10))}
            placeholder="10 digits"
            inputMode="numeric"
            className="input-field tnum"
          />
          <label className="label mt-4" htmlFor="payout-account-name">Account name</label>
          <input
            id="payout-account-name"
            value={accountName}
            onChange={(e) => setAccountName(e.target.value)}
            placeholder="Name on the bank account"
            autoComplete="name"
            className="input-field"
          />
          <button type="button" className="btn-primary mt-5" onClick={() => void submitPayout()} disabled={busy}>
            {busy ? "Requesting…" : "Request payout"}
          </button>
        </div>
      )}

      {variant === "rider" && payouts.length > 0 && (
        <>
          <h2 className="mt-6 text-base font-bold">Payouts</h2>
          <ul className="mt-2 divide-y divide-teal-input">
            {payouts.slice(0, 10).map((payout) => (
              <li key={payout.id} className="flex items-center justify-between gap-3 py-3.5">
                <span className="min-w-0">
                  <span className="block text-sm font-bold">
                    {formatKobo(payout.amount_kobo)} to {payout.bank_name} ····
                    {payout.account_number.slice(-4)}
                  </span>
                  <span className="block text-xs text-muted-light">
                    {new Date(payout.created_at).toLocaleDateString("en-NG", {
                      day: "numeric",
                      month: "short",
                    })}
                    {payout.admin_note ? ` · ${payout.admin_note}` : ""}
                  </span>
                </span>
                <span
                  className={`shrink-0 rounded-full px-2.5 py-1 text-xs font-bold ${
                    payout.status === "paid"
                      ? "bg-teal-mint text-teal-deep"
                      : payout.status === "rejected"
                        ? "bg-cream text-cream-text"
                        : "bg-teal-input text-muted-light"
                  }`}
                >
                  {payout.status === "pending"
                    ? "Pending"
                    : payout.status === "paid"
                      ? "Paid"
                      : "Returned"}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {variant === "customer" && (
        <>
          <h2 className="mt-6 text-base font-bold">Payment history</h2>
          {wallet.payments.length === 0 ? (
            <p className="mt-2 rounded-3xl bg-teal-input p-4 text-sm leading-relaxed text-muted-light">
              No card or transfer payments yet. When you pay with Paystack,
              the payment and its status will show here.
            </p>
          ) : (
            <ul className="mt-2 divide-y divide-teal-input">
              {wallet.payments.map((paymentRow) => (
                <li key={paymentRow.id} className="flex items-center justify-between gap-3 py-3.5">
                  <span className="min-w-0">
                    <span className="block text-sm font-bold capitalize">
                      {paymentRow.purpose === "remittance"
                        ? "Remittance"
                        : `${paymentRow.method.replaceAll("_", " ")} payment`}
                    </span>
                    <span className="block text-xs text-muted-light">
                      {paymentStatusLabel(paymentRow.payment_status)} ·{" "}
                      {new Date(paymentRow.created_at).toLocaleDateString("en-NG", {
                        day: "numeric",
                        month: "short",
                      })}
                    </span>
                  </span>
                  <span className="tnum shrink-0 text-sm font-bold">
                    {formatKobo(paymentRow.amount_kobo)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <h2 className="mt-6 text-base font-bold">
        {variant === "rider" ? "Wallet activity" : "Wallet entries"}
      </h2>
      {wallet.entries.length === 0 ? (
        <p className="mt-2 rounded-3xl bg-teal-input p-4 text-sm leading-relaxed text-muted-light">
          {variant === "rider"
            ? "No earnings yet. When you complete a delivery, your earning (after commission) and any cash you collected will show here."
            : "No wallet entries yet."}
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-teal-input">
          {wallet.entries.map((entry) => (
            <li key={entry.id} className="flex items-start justify-between gap-3 py-3.5">
              <span className="min-w-0">
                <span className="block text-sm font-bold">{entry.label}</span>
                <span className="block text-xs leading-relaxed text-muted-light">
                  {entry.description}
                </span>
                <span className="block text-xs text-muted-light">
                  {new Date(entry.created_at).toLocaleDateString("en-NG", {
                    day: "numeric",
                    month: "short",
                  })}{" "}
                  · Balance after: {formatKobo(entry.balance_after_kobo)}
                </span>
              </span>
              <span
                className={`tnum shrink-0 text-sm font-bold ${
                  entry.amount_kobo >= 0 ? "text-teal" : "text-cream-text"
                }`}
              >
                {entry.amount_kobo >= 0 ? "+" : "−"}
                {formatKobo(Math.abs(entry.amount_kobo))}
              </span>
            </li>
          ))}
        </ul>
      )}
      {variant === "rider" && (
        <p className="helper mt-4">
          Delivery earning is the delivery total minus RouteFlow commission
          (commission is included in that figure, not charged twice). Cash
          collected is the fee plus any shop cash you took at the door.
        </p>
      )}
    </div>
  );
}
