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
import {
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
  ITEM_TYPES,
  LANDMARKS,
  PROHIBITED_NOTE,
  RECENT_DELIVERIES,
  RIDER,
  RIDER_REQUESTS,
  VEHICLES,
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
  | "delivered";
type Tab = "home" | "deliveries" | "wallet" | "account";
type RiderTab = "requests" | "earnings" | "bookings" | "profile";

const ONBOARDING = [
  {
    title: "Send a parcel across Abuja in a few taps",
    body: "Book a rider, see the price first, and follow your parcel until it arrives.",
  },
  {
    title: "Know the price before you book",
    body: "No hidden charges. You or the receiver can pay by card, transfer, or cash on delivery.",
  },
  {
    title: "Proof it arrived safely",
    body: "The receiver confirms with a code, and you get a photo and receipt for every delivery.",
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
  const [receiver, setReceiver] = useState("");
  const [receiverPhone, setReceiverPhone] = useState("");
  const [gate, setGate] = useState("");
  const [photoName, setPhotoName] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const [progress, setProgress] = useState(0);
  const [rating, setRating] = useState(0);

  const [user, setUser] = useState<AuthUser | null>(null);
  const [courierProfile, setCourierProfile] = useState<CourierProfile | null>(null);
  const [authOpen, setAuthOpen] = useState<{ role: AuthRole; returnTo: Stage | "rider" } | null>(null);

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
        }
      } catch {
        // Guest browsing still works when the API is unreachable.
      }
    })();
    return () => {
      cancelled = true;
    };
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
    if (returnTo === "summary") {
      setStage("summary");
      setToast("You are signed in. Check the details and request your rider.");
    } else {
      setStage("home");
      setTab("home");
      setToast(`Welcome${signedIn.full_name ? `, ${signedIn.full_name}` : ""}.`);
    }
  };

  const handleSignOut = async () => {
    await logout();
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
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 3400);
    return () => clearTimeout(id);
  }, [toast]);

  useEffect(() => {
    if (stage !== "finding") return;
    const id = setTimeout(() => setStage("assigned"), 3400);
    return () => clearTimeout(id);
  }, [stage]);

  useEffect(() => {
    if (stage !== "tracking") return;
    const id = setInterval(() => {
      setProgress((p) => {
        const next = p + 0.008;
        if (next >= 1) {
          clearInterval(id);
          setTimeout(() => setStage("delivered"), 650);
          return 1;
        }
        return next;
      });
    }, 140);
    return () => clearInterval(id);
  }, [stage]);

  const startBooking = (isScheduled: boolean) => {
    setScheduled(isScheduled);
    setRouteError("");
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
    setErrors(next);
    if (Object.keys(next).length === 0) setStage("summary");
  };

  const requestRider = () => {
    if (!user) {
      // Booking details stay in state; sign-in returns to this summary.
      openAuth("customer", "summary");
      return;
    }
    if (user.role !== "customer") {
      setToast("You are signed in as a rider. Sign out first to book as a customer.");
      return;
    }
    setProgress(0);
    setRating(0);
    setStage("finding");
  };

  const vehicleIcon = (id: VehicleType, size = 34) =>
    id === "bike" ? (
      <Motorcycle size={size} weight="regular" aria-hidden />
    ) : id === "car" ? (
      <Car size={size} weight="regular" aria-hidden />
    ) : (
      <Truck size={size} weight="regular" aria-hidden />
    );

  const etaMins = Math.max(2, Math.round((1 - progress) * quote.etaMins[1]));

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
          from pickup to proof of delivery. Sign-in and prices connect to
          the API when it is running; jobs shown are examples until matching
          is wired in.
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
            "Receiver code and photo proof on every delivery",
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
                        aria-label="Notifications, 1 unread"
                        onClick={() => setToast("Your rider Musa is on the way to Gwarimpa.")}
                        className="relative flex h-12 w-12 items-center justify-center rounded-full bg-teal-input transition hover:bg-teal-mint active:scale-95"
                      >
                        <Bell size={22} aria-hidden />
                        <span aria-hidden className="absolute right-3 top-3 h-2.5 w-2.5 rounded-full bg-danger-light ring-2 ring-white" />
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

                  <button
                    type="button"
                    onClick={() => {
                      setDropoff("Gwarimpa Estate gate");
                      setReceiver("Aisha Bello");
                      setProgress(0.45);
                      setStage("tracking");
                    }}
                    className="mt-5 w-full rounded-3xl bg-cream p-5 text-left shadow-card transition hover:brightness-[0.99] active:scale-[0.99]"
                  >
                    <span className="flex items-center justify-between gap-3">
                      <span className="text-sm font-bold text-cream-text">1 delivery in progress</span>
                      <span className="rounded-full bg-white px-2.5 py-1 text-xs font-bold text-cream-text">On the way</span>
                    </span>
                    <span className="mt-2 block text-base font-bold text-ink">RF-1042 · Pharmacy items</span>
                    <span className="mt-1 block text-sm text-muted-light">
                      To Aisha Bello in Gwarimpa
                    </span>
                    <span className="mt-3 flex items-center gap-1.5 text-sm font-bold text-teal">
                      <Clock size={18} weight="bold" aria-hidden />
                      About 18-27 mins to delivery · Tap to track
                    </span>
                  </button>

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
                    <h2 className="text-lg font-bold">Recent deliveries</h2>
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
                  <button
                    type="button"
                    onClick={() => {
                      setDropoff("Gwarimpa Estate gate");
                      setProgress(0.45);
                      setStage("tracking");
                    }}
                    className="mt-5 w-full rounded-3xl bg-cream p-5 text-left"
                  >
                    <span className="text-sm font-bold text-cream-text">In progress · RF-1042</span>
                    <span className="mt-1 block font-bold">Wuse to Gwarimpa</span>
                    <span className="text-sm text-muted-light">Pharmacy items · About 18-27 mins left</span>
                  </button>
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
                  <p className="mt-1 text-sm text-muted-light">Delivery fees and cash collected for you.</p>
                  <div className="mt-5 rounded-3xl bg-teal p-6 text-white">
                    <p className="text-sm text-teal-mint">Cash on delivery to remit to you</p>
                    <p className="tnum mt-2 text-[34px] font-bold leading-none">{formatKobo(3650000)}</p>
                    <p className="mt-3 text-sm text-white/85">From 3 deliveries. Paid to your bank every Friday.</p>
                  </div>
                  <ul className="mt-5 divide-y divide-teal-input">
                    {[
                      ["RF-1041 · Cash collected", "+₦15,000", "Today"],
                      ["RF-1047 · Delivery fee", "₦2,100", "Today"],
                      ["RF-1031 · Delivery fee", "₦2,800", "Yesterday"],
                    ].map(([label, amount, when]) => (
                      <li key={label} className="flex items-center justify-between py-4">
                        <span>
                          <span className="block text-sm font-bold">{label}</span>
                          <span className="text-xs text-muted-light">{when}</span>
                        </span>
                        <span className="tnum text-sm font-bold">{amount}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="helper">Example wallet figures for the prototype. Real balances come from the payments ledger.</p>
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
                            onClick={() => setWhoPays(value)}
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
                      <div className="space-y-2.5">
                        {(
                          [
                            ["card", "Card", "Pay securely with Paystack", CreditCard],
                            ["transfer", "Bank transfer", "We send account details", Bank],
                            ["cod", "Cash on delivery", "Pay the rider in cash", Money],
                          ] as [PaymentType, string, string, typeof CreditCard][]
                        ).map(([value, label, note, Icon]) => (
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
                    <p className="helper">We will send them tracking updates and the delivery code.</p>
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
                      <Camera size={28} className="shrink-0 text-teal" aria-hidden />
                      <span>
                        <span className="block text-sm font-bold">{photoName ? "Photo added" : "Add a photo of the parcel"}</span>
                        <span className="block text-xs text-muted-light">
                          {photoName || "Optional. It helps the rider confirm pickup."}
                        </span>
                      </span>
                    </label>
                    <input
                      id="parcel-photo"
                      type="file"
                      accept="image/*"
                      className="sr-only"
                      onChange={(e) => setPhotoName(e.target.files?.[0]?.name ?? "")}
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
                      {["Pickup photo", "Delivery photo"].map((label) => (
                        <div key={label} className="flex min-h-[104px] flex-col items-center justify-center gap-2 rounded-3xl bg-teal-input p-4 text-center">
                          <Package size={30} className="text-teal" aria-hidden />
                          <span className="text-xs font-bold">{label}</span>
                          <span className="text-xs text-muted-light">
                            {label === "Pickup photo" && photoName ? photoName : "Added by the rider"}
                          </span>
                        </div>
                      ))}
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
                    <p className="mt-3 flex items-center gap-2 rounded-2xl bg-teal-mint px-4 py-3 text-sm font-semibold text-teal-deep">
                      <ShieldCheck size={20} weight="bold" className="shrink-0" aria-hidden />
                      {liveQuote.isOutsideFct
                        ? "We only operate within Abuja (FCT)."
                        : liveQuote.isUpdating
                          ? "Updating price…"
                          : (liveQuote.note ?? "No hidden charges. This is the full price.")}
                    </p>

                    <button
                      type="button"
                      className="btn-primary mt-6"
                      onClick={requestRider}
                      disabled={liveQuote.isOutsideFct}
                    >
                      {liveQuote.isOutsideFct ? (
                        "We only operate within Abuja (FCT)."
                      ) : (
                        <>
                          {scheduled ? "Book scheduled delivery" : "Request rider"} ·{" "}
                          <Price kobo={quote.totalKobo} />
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
        ) : stage === "finding" || stage === "assigned" || stage === "tracking" || stage === "delivered" ? (
          <div className="flex flex-1 flex-col overflow-hidden">
            <div className="relative h-[300px] shrink-0">
              <AbujaMap
                pickup={pickup || "Wuse"}
                dropoff={dropoff || "Gwarimpa"}
                radar={stage === "finding"}
                progress={stage === "tracking" || stage === "delivered" ? progress : stage === "assigned" ? 0.04 : undefined}
                className="h-full w-full"
              />
              <div className="absolute left-4 top-4 rounded-full bg-white/95 px-3.5 py-2 shadow-card">
                <Logo size={24} wordmarkClassName="text-base" />
              </div>
              {(stage === "tracking" || stage === "assigned") && (
                <div className="absolute bottom-9 right-4 rounded-2xl bg-white px-4 py-3 shadow-card animate-pop-in" aria-live="polite">
                  <p className="tnum text-base font-bold">{stage === "assigned" ? "6-9 mins" : `${etaMins}-${etaMins + 7} mins`}</p>
                  <p className="text-xs text-muted-light">{stage === "assigned" ? "Rider to pickup" : "To delivery"}</p>
                </div>
              )}
            </div>

            <div key={stage} className="sheet scrollbar-hide relative z-10 -mt-6 flex-1 animate-sheet-up overflow-y-auto px-5 pb-7 pt-6">
              {stage === "finding" && (
                <div className="text-center">
                  <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-teal-mint text-teal">
                    <NavigationArrow size={32} weight="fill" className="animate-pulse" aria-hidden />
                  </span>
                  <h1 className="mt-4 text-xl font-bold">Finding a rider near {pickup || "you"}</h1>
                  <p className="mx-auto mt-2 max-w-[300px] text-sm leading-relaxed text-muted-light">
                    We are asking riders close to pickup first. This usually takes under a minute.
                  </p>
                  <div className="mx-auto mt-6 h-1.5 max-w-[240px] overflow-hidden rounded-full bg-teal-mint">
                    <div className="h-full w-2/3 animate-pulse rounded-full bg-teal" />
                  </div>
                  <button
                    type="button"
                    className="btn-secondary mt-8"
                    onClick={() => {
                      setStage("summary");
                      setToast("Request cancelled. You have not been charged.");
                    }}
                  >
                    Cancel request
                  </button>
                </div>
              )}

              {(stage === "assigned" || stage === "tracking") && (
                <>
                  <p className="text-sm font-bold text-teal">
                    {stage === "assigned" ? "Rider found" : progress < 0.18 ? "Rider is going to pickup" : progress < 0.45 ? "Parcel picked up" : "On the way to receiver"}
                  </p>
                  <h1 className="mt-1 text-xl font-bold">
                    {stage === "assigned" ? `${RIDER.name.split(" ")[0]} is coming to pick up` : `Arriving in about ${etaMins}-${etaMins + 7} mins`}
                  </h1>

                  <div className="mt-5 flex items-center gap-4 rounded-3xl bg-teal-soft p-4">
                    <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-teal text-base font-bold text-white">
                      {RIDER.initials}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-bold">{RIDER.name}</span>
                      <span className="flex items-center gap-1 text-sm text-muted-light">
                        <Star size={16} weight="fill" className="text-cream-deep" aria-hidden />
                        {RIDER.rating} · {RIDER.completedDeliveries.toLocaleString()} deliveries
                      </span>
                      <span className="block text-sm text-muted-light">{RIDER.vehicle}</span>
                    </span>
                    <span className="text-right">
                      <span className="block text-xs font-semibold text-muted-light">Plate number</span>
                      <span className="tnum block text-lg font-bold tracking-wide">{RIDER.plate}</span>
                    </span>
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-2.5">
                    <a href={`tel:${RIDER.phone.replace(/\s/g, "")}`} className="btn-secondary">
                      <Phone size={20} weight="bold" aria-hidden /> Call rider
                    </a>
                    <button type="button" className="btn-secondary" onClick={() => setToast("Chat will open here. In the full app you can message the rider and share a gate photo.")}>
                      <ChatCircle size={20} weight="bold" aria-hidden /> Message
                    </button>
                  </div>

                  <div className="mt-6">
                    <Timeline progress={stage === "assigned" ? 0.05 : progress} />
                  </div>

                  <div className="mt-6 grid grid-cols-2 gap-2.5">
                    <div className="rounded-3xl bg-cream p-4 text-center">
                      <p className="text-xs font-bold text-cream-text">Pickup code</p>
                      <p className="tnum mt-1 text-[26px] font-bold tracking-[0.18em]">4821</p>
                      <p className="text-xs text-muted-light">Give this to the rider at pickup</p>
                    </div>
                    <div className="rounded-3xl bg-teal-mint p-4 text-center">
                      <p className="text-xs font-bold text-teal-deep">Receiver code</p>
                      <p className="tnum mt-1 text-[26px] font-bold tracking-[0.18em]">7319</p>
                      <p className="text-xs text-teal-deep/75">Receiver shares it only when the parcel arrives</p>
                    </div>
                  </div>

                  {stage === "assigned" ? (
                    <button
                      type="button"
                      className="btn-primary mt-6"
                      onClick={() => {
                        setProgress(0.05);
                        setStage("tracking");
                      }}
                    >
                      Track delivery
                    </button>
                  ) : (
                    <>
                      <div className="mt-6 grid grid-cols-2 gap-2.5">
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => setToast("Tracking link copied. Send it to the receiver on WhatsApp or SMS.")}
                        >
                          <ShareNetwork size={20} weight="bold" aria-hidden /> Share tracking
                        </button>
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => setToast("Support: call or WhatsApp 0803 555 0100. Quote delivery RF-1053.")}
                        >
                          <ChatCircle size={20} weight="bold" aria-hidden /> Get help
                        </button>
                      </div>
                      <button
                        type="button"
                        className="mt-3 min-h-[48px] w-full text-sm font-semibold text-muted-light underline underline-offset-4"
                        onClick={() => setProgress((p) => Math.min(0.99, p + 0.3))}
                      >
                        Prototype: speed up simulation
                      </button>
                    </>
                  )}
                </>
              )}

              {stage === "delivered" && (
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
                    {receiver || "The receiver"} confirmed with the delivery code. Photo proof and receipt are saved below.
                  </p>

                  <div className="mt-6 grid grid-cols-2 gap-2.5 text-left">
                    <div className="flex min-h-[104px] flex-col items-center justify-center gap-2 rounded-3xl bg-teal-input p-4 text-center">
                      <Package size={30} className="text-teal" aria-hidden />
                      <span className="text-xs font-bold">Pickup photo</span>
                      <span className="text-xs text-muted-light">Confirmed at {pickup || "pickup"}</span>
                    </div>
                    <div className="flex min-h-[104px] flex-col items-center justify-center gap-2 rounded-3xl bg-teal-mint p-4 text-center">
                      <Check size={30} weight="bold" className="text-teal" aria-hidden />
                      <span className="text-xs font-bold">Delivery photo</span>
                      <span className="text-xs text-teal-deep/75">Code 7319 confirmed</span>
                    </div>
                  </div>

                  <div className="mt-4 rounded-3xl bg-teal-soft p-5 text-left">
                    <p className="flex items-center gap-2 text-sm font-bold">
                      <Receipt size={20} className="text-teal" aria-hidden /> Receipt · RF-1053
                    </p>
                    <dl className="mt-3 space-y-2 text-sm">
                      <div className="flex justify-between"><dt className="text-muted-light">Route</dt><dd className="font-semibold">{pickup || "Wuse"} to {dropoff || "Gwarimpa"}</dd></div>
                      <div className="flex justify-between"><dt className="text-muted-light">Paid by</dt><dd className="font-semibold">{whoPays === "me" ? "You" : "Receiver"} · {payment === "cod" ? "Cash" : payment === "card" ? "Card" : "Transfer"}</dd></div>
                      <div className="flex justify-between border-t border-teal-mint pt-2.5 font-bold"><dt>Total</dt><dd className="tnum">{formatKobo(quote.totalKobo)}</dd></div>
                    </dl>
                  </div>

                  <fieldset className="mt-6">
                    <legend className="text-sm font-bold">How was {RIDER.name.split(" ")[0]}?</legend>
                    <div className="mt-2 flex justify-center gap-1.5">
                      {[1, 2, 3, 4, 5].map((star) => (
                        <button
                          key={star}
                          type="button"
                          aria-label={`Rate ${star} star${star > 1 ? "s" : ""}`}
                          aria-pressed={rating === star}
                          onClick={() => {
                            setRating(star);
                            setToast(`Thanks. You rated ${RIDER.name.split(" ")[0]} ${star} star${star > 1 ? "s" : ""}.`);
                          }}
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
                  </fieldset>

                  <button
                    type="button"
                    className="btn-primary mt-5"
                    onClick={() => {
                      setDropoff("");
                      setReceiver("");
                      setReceiverPhone("");
                      setGate("");
                      setProgress(0);
                      setStage("home");
                      setTab("home");
                    }}
                  >
                    Send another parcel
                  </button>
                  <button
                    type="button"
                    className="mt-2 min-h-[48px] w-full text-sm font-semibold text-muted-light underline underline-offset-4"
                    onClick={() => setToast("Tell us what went wrong and we will look into it today.")}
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
  const [step, setStep] = useState(0);
  const [code, setCode] = useState("");
  const [codeError, setCodeError] = useState("");
  const [earnedToday, setEarnedToday] = useState(2310000);
  const [doneCount, setDoneCount] = useState(11);

  const steps = [
    { title: "Go to pickup", body: active ? `${active.pickup}. Call the sender when you arrive.` : "", action: "I have arrived" },
    { title: "Confirm pickup", body: "Ask the sender for the pickup code. Demo code: 4821.", action: "Confirm pickup", code: "4821" },
    { title: "Deliver the parcel", body: active ? `Take it to ${active.dropoff}. Receiver: ${active.recipient}.` : "", action: "I have arrived" },
    { title: "Confirm delivery", body: "Ask the receiver for their code. Demo code: 7319. Only hand over the parcel after the code matches.", action: "Complete delivery", code: "7319" },
  ];

  const advance = () => {
    const current = steps[step];
    if (current.code && code.trim() !== current.code) {
      setCodeError(`That code does not match. Check it and try again. Demo code is ${current.code}.`);
      return;
    }
    setCode("");
    setCodeError("");
    if (step === steps.length - 1 && active) {
      setEarnedToday((v) => v + active.payKobo);
      setDoneCount((v) => v + 1);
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
                ? "An admin is checking your details and documents. You cannot go online until you are approved. Requests below are examples."
                : "Please contact RouteFlow support so we can tell you what to do next. Requests below are examples."}
            </p>
          </div>
        ) : null}

        {availabilityError && (
          <p role="alert" className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
            <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
            {availabilityError}
          </p>
        )}

        {tab === "requests" && !active && (
          <div className="mt-5 animate-fade-up">
            {!online ? (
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
                  Prototype: load requests again
                </button>
              </div>
            ) : (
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
                        <span className="block text-xs text-muted-light">You earn</span>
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
            )}
          </div>
        )}

        {tab === "requests" && active && (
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

        {tab === "earnings" && (
          <div className="mt-5 animate-fade-up">
            <div className="rounded-3xl bg-teal p-6 text-white">
              <p className="text-sm text-teal-mint">Earned today</p>
              <p className="tnum mt-2 text-[34px] font-bold leading-none">{formatKobo(earnedToday)}</p>
              <p className="mt-3 text-sm text-white/85">{doneCount} deliveries completed. Paid to your bank every Friday.</p>
            </div>
            <ul className="mt-5 divide-y divide-teal-input">
              {[
                ["RF-1047 · Wuse to Maitama", "₦1,850"],
                ["RF-1041 · Banex to Jabi", "₦2,100"],
                ["RF-1038 · Maitama to Area 1", "₦2,250"],
              ].map(([label, amount]) => (
                <li key={label} className="flex items-center justify-between py-4">
                  <span className="text-sm font-semibold">{label}</span>
                  <span className="tnum text-sm font-bold text-teal">{amount}</span>
                </li>
              ))}
            </ul>
            <p className="helper">Example earnings for the prototype. Cash collected for shops is shown separately in the full app.</p>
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
                <h2 className="text-base font-bold">My documents</h2>
                {courierProfile.documents.length === 0 ? (
                  <p className="mt-2 rounded-2xl bg-teal-input p-4 text-sm leading-relaxed text-muted-light">
                    No documents sent yet. Photo upload is not ready, so we will
                    ask for your licence, insurance, inspection, operating
                    permit, courier ID, and profile photo before your first job.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-teal-input">
                    {courierProfile.documents.map((doc) => (
                      <li key={doc.id} className="flex min-h-[52px] items-center justify-between gap-3 py-3">
                        <span className="text-sm font-semibold capitalize">{doc.document_type.replace(/_/g, " ")}</span>
                        <span className="rounded-full bg-teal-input px-2.5 py-1 text-xs font-bold text-muted-light">{doc.status}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            <ul className="mt-5 space-y-2">
              {[
                ["My documents", "Licence, insurance, and vehicle papers"],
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
