"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, Check, Motorcycle, ShieldCheck, Storefront, WarningCircle } from "@phosphor-icons/react";
import { Logo } from "@/components/Logo";
import {
  AuthApiError,
  formatNigerianPhone,
  getCourierProfile,
  getMe,
  normalizeNigerianPhone,
  onboardCourier,
  requestOtp,
  updateCustomerProfile,
  verifyOtp,
  type AuthRole,
  type AuthUser,
  type CourierProfile,
} from "@/lib/api/auth";
import type { VehicleType } from "@/lib/mock/dispatch";

type Step = "role" | "phone" | "code" | "customer-profile" | "rider-form" | "documents";

const REQUIRED_DOCUMENTS: { type: string; label: string }[] = [
  { type: "riding_license", label: "Riding licence" },
  { type: "vehicle_insurance", label: "Vehicle insurance" },
  { type: "vehicle_inspection", label: "Vehicle inspection" },
  { type: "operating_permit", label: "Operating permit" },
  { type: "courier_id", label: "Courier ID" },
  { type: "profile_photo", label: "Profile photo" },
];

function errorText(error: unknown): string {
  if (error instanceof AuthApiError) return error.message;
  return "Something went wrong. Please try again.";
}

export default function AuthFlow({
  initialRole,
  onClose,
  onComplete,
}: {
  initialRole: AuthRole;
  onClose: () => void;
  onComplete: (user: AuthUser, courierProfile: CourierProfile | null) => void;
}) {
  const [step, setStep] = useState<Step>("role");
  const [role, setRole] = useState<AuthRole>(initialRole);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [resendIn, setResendIn] = useState(0);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [courierProfile, setCourierProfile] = useState<CourierProfile | null>(null);

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");

  const [licenseNumber, setLicenseNumber] = useState("");
  const [licenseExpiry, setLicenseExpiry] = useState("");
  const [licenseClass, setLicenseClass] = useState("A");
  const [vehicleType, setVehicleType] = useState<VehicleType>("bike");
  const [plate, setPlate] = useState("");
  const [make, setMake] = useState("");
  const [model, setModel] = useState("");
  const [year, setYear] = useState("");
  const [color, setColor] = useState("");

  useEffect(() => {
    if (resendIn <= 0) return;
    const id = setTimeout(() => setResendIn((s) => s - 1), 1000);
    return () => clearTimeout(id);
  }, [resendIn]);

  const normalizedPhone = normalizeNigerianPhone(phone);

  const sendCode = async () => {
    if (!normalizedPhone) {
      setFieldError("Enter a valid Nigerian phone number, for example 0803 555 0142.");
      return;
    }
    setBusy(true);
    setError("");
    setFieldError("");
    try {
      await requestOtp(normalizedPhone, role);
      setCode("");
      setResendIn(60);
      setStep("code");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const resendCode = async () => {
    if (!normalizedPhone || resendIn > 0) return;
    setBusy(true);
    setError("");
    try {
      await requestOtp(normalizedPhone, role);
      setResendIn(60);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submitCode = async () => {
    if (!normalizedPhone) return;
    if (code.length !== 6) {
      setFieldError("Enter the 6-digit code we sent you.");
      return;
    }
    setBusy(true);
    setError("");
    setFieldError("");
    try {
      const tokens = await verifyOtp(normalizedPhone, code, role);
      const me = await getMe();
      setUser(me);
      if (role === "customer") {
        if (tokens.is_new_user || !me.full_name.trim()) {
          setFullName(me.full_name);
          setEmail(me.email ?? "");
          setStep("customer-profile");
        } else {
          onComplete(me, null);
        }
        return;
      }
      const profile = await getCourierProfile();
      setCourierProfile(profile);
      if (!profile) {
        setFullName(me.full_name);
        setStep("rider-form");
      } else if (profile.status === "approved") {
        onComplete(me, profile);
      } else {
        setStep("documents");
      }
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submitCustomerProfile = async () => {
    if (fullName.trim().length < 2) {
      setFieldError("Add your name, or your shop name.");
      return;
    }
    if (email.trim() && !/^[^@]+@[^@]+\.[^@]+$/.test(email.trim())) {
      setFieldError("That email does not look right. Check it, or leave it empty.");
      return;
    }
    setBusy(true);
    setError("");
    setFieldError("");
    try {
      const updated = await updateCustomerProfile(fullName.trim(), email.trim() || undefined);
      onComplete(updated, null);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submitRiderForm = async () => {
    const cleanPlate = plate.replace(/[\s-]/g, "").toUpperCase();
    const yearNumber = Number(year);
    if (fullName.trim().length < 2) return setFieldError("Add your full name.");
    if (!licenseNumber.trim()) return setFieldError("Add your licence number.");
    if (!licenseExpiry) return setFieldError("Add your licence expiry date.");
    if (new Date(`${licenseExpiry}T00:00:00`) < new Date(new Date().toDateString()))
      return setFieldError("That licence has expired. You need a valid licence to ride with RouteFlow.");
    if (!/^[A-Z]{3}[0-9]{3}[A-Z]{1,2}$/.test(cleanPlate))
      return setFieldError("Check the plate number. It should look like ABC-123XY.");
    if (!make.trim() || !model.trim() || !color.trim())
      return setFieldError("Add the vehicle make, model, and colour.");
    if (!Number.isInteger(yearNumber) || yearNumber < 2000 || yearNumber > 2030)
      return setFieldError("Add the vehicle year, for example 2021.");

    setBusy(true);
    setError("");
    setFieldError("");
    try {
      const profile = await onboardCourier({
        full_name: fullName.trim(),
        license_number: licenseNumber.trim(),
        license_expiry: licenseExpiry,
        license_class: licenseClass.trim() || "A",
        vehicle: {
          plate_number: cleanPlate,
          make: make.trim(),
          model: model.trim(),
          year: yearNumber,
          color: color.trim(),
          vehicle_type: vehicleType,
        },
      });
      setCourierProfile(profile);
      if (user) setUser({ ...user, full_name: fullName.trim() });
      setStep("documents");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const finishLater = () => {
    if (user) onComplete(user, courierProfile);
    else onClose();
  };

  const goBack = () => {
    setError("");
    setFieldError("");
    if (step === "role") onClose();
    else if (step === "phone") setStep("role");
    else if (step === "code") setStep("phone");
    else finishLater();
  };

  const titles: Record<Step, string> = {
    role: "Who is signing in?",
    phone: "Your phone number",
    code: "Enter the code",
    "customer-profile": "Almost done",
    "rider-form": "Rider details",
    documents: "Documents and approval",
  };

  return (
    <main className="scrollbar-hide flex-1 overflow-y-auto px-5 pb-8 pt-5">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={goBack}
          aria-label="Go back"
          className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-teal-input text-ink transition hover:bg-teal-mint active:scale-95"
        >
          <ArrowLeft size={22} weight="bold" />
        </button>
        <Logo size={30} />
      </div>

      <h1 className="mt-7 text-[26px] font-bold leading-tight tracking-tight">{titles[step]}</h1>

      {error && (
        <p role="alert" className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
          <WarningCircle size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
          <span>
            {error}
            {error.includes("could not reach") && (
              <>
                {" "}
                <button type="button" onClick={onClose} className="font-bold text-teal underline underline-offset-2">
                  Keep browsing as a guest
                </button>
              </>
            )}
          </span>
        </p>
      )}

      {step === "role" && (
        <div className="animate-fade-up">
          <p className="mt-2 text-sm leading-relaxed text-muted-light">
            We will send a 6-digit code by SMS. No password to remember.
          </p>
          <div className="mt-6 space-y-3" role="group" aria-label="Account type">
            <button
              type="button"
              aria-pressed={role === "customer"}
              onClick={() => setRole("customer")}
              className={`flex min-h-[84px] w-full items-center gap-4 rounded-3xl border-2 p-5 text-left transition active:scale-[0.99] ${
                role === "customer" ? "border-teal bg-teal-mint" : "border-teal-input bg-white hover:border-teal-mint"
              }`}
            >
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-teal text-white">
                <Storefront size={26} weight="bold" aria-hidden />
              </span>
              <span>
                <span className="block text-base font-bold text-teal-deep">Customer or shop</span>
                <span className="block text-sm text-muted-light">Send parcels and track deliveries</span>
              </span>
              {role === "customer" && <Check size={22} weight="bold" className="ml-auto shrink-0 text-teal" aria-hidden />}
            </button>
            <button
              type="button"
              aria-pressed={role === "courier"}
              onClick={() => setRole("courier")}
              className={`flex min-h-[84px] w-full items-center gap-4 rounded-3xl border-2 p-5 text-left transition active:scale-[0.99] ${
                role === "courier" ? "border-teal bg-teal-mint" : "border-teal-input bg-white hover:border-teal-mint"
              }`}
            >
              <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-teal text-white">
                <Motorcycle size={26} weight="bold" aria-hidden />
              </span>
              <span>
                <span className="block text-base font-bold text-teal-deep">Rider</span>
                <span className="block text-sm text-muted-light">Deliver parcels and earn per job</span>
              </span>
              {role === "courier" && <Check size={22} weight="bold" className="ml-auto shrink-0 text-teal" aria-hidden />}
            </button>
          </div>
          <button type="button" className="btn-primary mt-6" onClick={() => setStep("phone")}>
            Continue
          </button>
          <button type="button" onClick={onClose} className="mt-3 min-h-[48px] w-full text-sm font-semibold text-teal">
            Keep browsing as a guest
          </button>
        </div>
      )}

      {step === "phone" && (
        <div className="animate-fade-up">
          <p className="mt-2 text-sm leading-relaxed text-muted-light">
            Signing in as a {role === "customer" ? "customer or shop" : "rider"}.{" "}
            <button type="button" onClick={() => setStep("role")} className="font-bold text-teal underline underline-offset-2">
              Change
            </button>
          </p>
          <div className="mt-6">
            <label className="label" htmlFor="auth-phone">Phone number</label>
            <input
              id="auth-phone"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              inputMode="tel"
              autoComplete="tel"
              placeholder="0803 555 0142"
              className="input-field tnum text-lg font-semibold"
              aria-invalid={Boolean(fieldError)}
              aria-describedby={fieldError ? "auth-phone-error" : "auth-phone-help"}
            />
            {fieldError ? (
              <p id="auth-phone-error" role="alert" className="field-error">{fieldError}</p>
            ) : (
              <p id="auth-phone-help" className="helper">Use the number you can receive SMS on. 0803… and +234… both work.</p>
            )}
          </div>
          <button type="button" className="btn-primary mt-6" onClick={sendCode} disabled={busy}>
            {busy ? "Sending code…" : "Send me a code"}
          </button>
          <p className="helper mt-3 text-center">The code expires in 5 minutes.</p>
        </div>
      )}

      {step === "code" && (
        <div className="animate-fade-up">
          <p className="mt-2 text-sm leading-relaxed text-muted-light">
            We sent a 6-digit code to{" "}
            <span className="tnum font-bold text-ink">
              {normalizedPhone ? formatNigerianPhone(normalizedPhone) : phone}
            </span>
            .{" "}
            <button type="button" onClick={() => setStep("phone")} className="font-bold text-teal underline underline-offset-2">
              Change number
            </button>
          </p>
          <div className="mt-6">
            <label className="label" htmlFor="auth-code">6-digit code</label>
            <input
              id="auth-code"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="000000"
              className="input-field tnum text-center text-[28px] font-bold tracking-[0.35em]"
              aria-invalid={Boolean(fieldError)}
              aria-describedby={fieldError ? "auth-code-error" : undefined}
            />
            {fieldError && <p id="auth-code-error" role="alert" className="field-error">{fieldError}</p>}
          </div>
          <button type="button" className="btn-primary mt-6" onClick={submitCode} disabled={busy || code.length !== 6}>
            {busy ? "Checking code…" : "Sign in"}
          </button>
          <button
            type="button"
            onClick={resendCode}
            disabled={busy || resendIn > 0}
            className="mt-3 min-h-[48px] w-full text-sm font-semibold text-teal disabled:text-muted-light"
          >
            {resendIn > 0 ? `Send a new code in ${resendIn} seconds` : "Send a new code"}
          </button>
        </div>
      )}

      {step === "customer-profile" && (
        <div className="animate-fade-up">
          <p className="mt-2 text-sm leading-relaxed text-muted-light">
            Tell us who is sending, so riders and receivers know who to ask for.
          </p>
          <div className="mt-6 space-y-4">
            <div>
              <label className="label" htmlFor="auth-name">Your name or shop name</label>
              <input
                id="auth-name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                autoComplete="name"
                placeholder="Adaeze Pharmacy"
                className="input-field"
              />
            </div>
            <div>
              <label className="label" htmlFor="auth-email">Email (optional)</label>
              <input
                id="auth-email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                inputMode="email"
                autoComplete="email"
                placeholder="shop@example.com"
                className="input-field"
              />
              <p className="helper">For receipts. You can add it later.</p>
            </div>
          </div>
          {fieldError && <p role="alert" className="field-error mt-3">{fieldError}</p>}
          <button type="button" className="btn-primary mt-6" onClick={submitCustomerProfile} disabled={busy}>
            {busy ? "Saving…" : "Save and continue"}
          </button>
          <button type="button" onClick={finishLater} className="mt-3 min-h-[48px] w-full text-sm font-semibold text-teal">
            Finish later
          </button>
        </div>
      )}

      {step === "rider-form" && (
        <div className="animate-fade-up">
          <p className="mt-2 text-sm leading-relaxed text-muted-light">
            Your licence and vehicle details. An admin checks them before you can go online.
          </p>
          <div className="mt-6 space-y-4">
            <div>
              <label className="label" htmlFor="rider-name">Full name</label>
              <input id="rider-name" value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="name" placeholder="Musa Abdullahi" className="input-field" />
            </div>
            <div>
              <label className="label" htmlFor="rider-licence">Licence number</label>
              <input id="rider-licence" value={licenseNumber} onChange={(e) => setLicenseNumber(e.target.value)} placeholder="ABC12345XY" className="input-field" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label" htmlFor="rider-licence-expiry">Licence expiry</label>
                <input id="rider-licence-expiry" type="date" value={licenseExpiry} onChange={(e) => setLicenseExpiry(e.target.value)} className="input-field" />
              </div>
              <div>
                <label className="label" htmlFor="rider-licence-class">Licence class</label>
                <input id="rider-licence-class" value={licenseClass} onChange={(e) => setLicenseClass(e.target.value.toUpperCase().slice(0, 3))} placeholder="A" className="input-field" />
              </div>
            </div>
            <div>
              <span className="label" id="rider-vehicle-label">Vehicle type</span>
              <div className="grid grid-cols-3 gap-2" role="group" aria-labelledby="rider-vehicle-label">
                {(
                  [
                    ["bike", "Motorbike"],
                    ["car", "Car"],
                    ["van", "Van"],
                  ] as [VehicleType, string][]
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    aria-pressed={vehicleType === id}
                    onClick={() => setVehicleType(id)}
                    className={`min-h-[52px] rounded-input text-sm font-bold transition active:scale-[0.98] ${
                      vehicleType === id ? "bg-teal text-white" : "bg-teal-input text-ink hover:bg-teal-mint"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="label" htmlFor="rider-plate">Plate number</label>
              <input id="rider-plate" value={plate} onChange={(e) => setPlate(e.target.value.toUpperCase())} placeholder="ABC-123XY" className="input-field tnum font-semibold" />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="label" htmlFor="rider-make">Make</label>
                <input id="rider-make" value={make} onChange={(e) => setMake(e.target.value)} placeholder="Bajaj" className="input-field" />
              </div>
              <div>
                <label className="label" htmlFor="rider-model">Model</label>
                <input id="rider-model" value={model} onChange={(e) => setModel(e.target.value)} placeholder="Boxer" className="input-field" />
              </div>
              <div>
                <label className="label" htmlFor="rider-year">Year</label>
                <input id="rider-year" value={year} onChange={(e) => setYear(e.target.value.replace(/\D/g, "").slice(0, 4))} inputMode="numeric" placeholder="2021" className="input-field tnum" />
              </div>
              <div>
                <label className="label" htmlFor="rider-colour">Colour</label>
                <input id="rider-colour" value={color} onChange={(e) => setColor(e.target.value)} placeholder="Red" className="input-field" />
              </div>
            </div>
          </div>
          {fieldError && <p role="alert" className="field-error mt-3">{fieldError}</p>}
          <button type="button" className="btn-primary mt-6" onClick={submitRiderForm} disabled={busy}>
            {busy ? "Saving…" : "Save rider details"}
          </button>
          <button type="button" onClick={finishLater} className="mt-3 min-h-[48px] w-full text-sm font-semibold text-teal">
            Finish later
          </button>
        </div>
      )}

      {step === "documents" && (
        <div className="animate-fade-up">
          <p className="mt-4 flex items-start gap-2 rounded-2xl bg-cream px-4 py-3 text-sm font-semibold text-cream-text">
            <ShieldCheck size={20} weight="bold" className="mt-0.5 shrink-0" aria-hidden />
            <span>
              Your rider account is{" "}
              {courierProfile?.status === "rejected"
                ? "not approved yet. Please contact support so we can tell you what to fix."
                : "waiting for approval."}{" "}
              You cannot go online until an admin approves you and your documents are checked.
            </span>
          </p>
          <h2 className="mt-6 text-base font-bold">Documents we will ask for</h2>
          <ul className="mt-3 divide-y divide-teal-input">
            {REQUIRED_DOCUMENTS.map((doc) => {
              const submitted = courierProfile?.documents.find(
                (d) => d.document_type === doc.type
              );
              return (
                <li key={doc.type} className="flex min-h-[52px] items-center justify-between gap-3 py-3">
                  <span className="text-sm font-semibold">{doc.label}</span>
                  <span className="rounded-full bg-teal-input px-2.5 py-1 text-xs font-bold text-muted-light">
                    {submitted ? submitted.status : "Not sent yet"}
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="helper mt-3">
            Document upload is not ready yet, so there is nothing to send from here today. Delivery photos work separately once you are approved.
            We will ask for these before your first job — please do not ride on an
            expired licence or insurance.
          </p>
          <button type="button" className="btn-primary mt-6" onClick={finishLater}>
            Done
          </button>
        </div>
      )}
    </main>
  );
}
