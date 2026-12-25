"use client";

import { useMemo, useState } from "react";
import {
  ArrowClockwise,
  Camera,
  Check,
  Clock,
  UploadSimple,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  getCourierProfile,
  listCourierDocuments,
  uploadCourierDocument,
  type CourierDocument,
  type CourierProfile,
} from "@/lib/api/auth";
import { preparePhotoForUpload } from "@/lib/api/deliveries";

export const REQUIRED_RIDER_DOCUMENTS: {
  type: string;
  label: string;
  expiryRequired: boolean;
  hint: string;
}[] = [
  {
    type: "operating_permit",
    label: "Operating permit",
    expiryRequired: true,
    hint: "Photo or PDF of the permit, with its expiry date.",
  },
  {
    type: "courier_id",
    label: "Courier ID",
    expiryRequired: false,
    hint: "Photo or PDF of your courier ID card.",
  },
  {
    type: "riding_license",
    label: "Riding licence",
    expiryRequired: true,
    hint: "Photo or PDF of your licence, with its expiry date.",
  },
  {
    type: "vehicle_insurance",
    label: "Vehicle insurance",
    expiryRequired: true,
    hint: "Photo or PDF of the insurance paper, with its expiry date.",
  },
  {
    type: "vehicle_inspection",
    label: "Vehicle inspection",
    expiryRequired: true,
    hint: "Photo or PDF of the inspection paper, with its expiry date.",
  },
  {
    type: "profile_photo",
    label: "Profile photo",
    expiryRequired: false,
    hint: "A clear photo of your face. No PDF for this one.",
  },
];

const MAX_BYTES = 10 * 1024 * 1024;

function todayIso(): string {
  const now = new Date();
  const local = new Date(now.getTime() - now.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

function tomorrowIso(): string {
  const date = new Date(`${todayIso()}T00:00:00`);
  date.setDate(date.getDate() + 1);
  return date.toISOString().slice(0, 10);
}

type DocState = "not-sent" | "pending" | "approved" | "rejected" | "expired";

function docState(doc: CourierDocument | undefined): DocState {
  if (!doc) return "not-sent";
  if (doc.expiry_date && doc.expiry_date < todayIso()) return "expired";
  if (doc.status === "approved") return "approved";
  if (doc.status === "rejected") return "rejected";
  if (doc.status === "expired") return "expired";
  return "pending";
}

const STATE_LABEL: Record<DocState, string> = {
  "not-sent": "Not sent",
  pending: "Waiting for review",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Expired",
};

const STATE_STYLE: Record<DocState, string> = {
  "not-sent": "bg-teal-input text-muted-light",
  pending: "bg-cream text-cream-text",
  approved: "bg-teal-mint text-teal-deep",
  rejected: "bg-red-50 text-danger-light",
  expired: "bg-red-50 text-danger-light",
};

function errorText(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "Something went wrong. Please try again.";
}

export default function RiderDocuments({
  profile,
  onProfileChange,
}: {
  profile: CourierProfile;
  onProfileChange?: (profile: CourierProfile) => void;
}) {
  const [documents, setDocuments] = useState<CourierDocument[]>(
    profile.documents
  );
  const [status, setStatus] = useState(profile.status);
  const [expiry, setExpiry] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      profile.documents.map((doc) => [doc.document_type, doc.expiry_date ?? ""])
    )
  );
  const [files, setFiles] = useState<Record<string, File | undefined>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [busyType, setBusyType] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [notice, setNotice] = useState("");

  const byType = useMemo(
    () => new Map(documents.map((doc) => [doc.document_type, doc])),
    [documents]
  );
  const missing = REQUIRED_RIDER_DOCUMENTS.filter(
    (item) => docState(byType.get(item.type)) !== "approved"
  );

  const applyDocuments = (next: CourierDocument[], nextStatus?: string) => {
    setDocuments(next);
    if (nextStatus) setStatus(nextStatus);
    setExpiry((current) => {
      const merged = { ...current };
      for (const doc of next) {
        if (!merged[doc.document_type] && doc.expiry_date) {
          merged[doc.document_type] = doc.expiry_date;
        }
      }
      return merged;
    });
    onProfileChange?.({
      ...profile,
      status: nextStatus ?? status,
      documents: next,
      is_online:
        nextStatus && nextStatus !== "approved" ? false : profile.is_online,
    });
  };

  const refresh = async () => {
    setRefreshing(true);
    setNotice("");
    try {
      const [freshProfile, freshDocuments] = await Promise.all([
        getCourierProfile(),
        listCourierDocuments(),
      ]);
      if (freshProfile) {
        setStatus(freshProfile.status);
        setDocuments(freshDocuments);
        onProfileChange?.({ ...freshProfile, documents: freshDocuments });
        setNotice(
          freshProfile.status === "approved"
            ? "You are approved. You can go online when you are ready."
            : "Status refreshed. Anything still missing is listed below."
        );
      }
    } catch (error) {
      setNotice(errorText(error));
    } finally {
      setRefreshing(false);
    }
  };

  const upload = async (item: (typeof REQUIRED_RIDER_DOCUMENTS)[number]) => {
    const file = files[item.type];
    const expiryDate = expiry[item.type] || null;
    const fail = (message: string) =>
      setErrors((current) => ({ ...current, [item.type]: message }));
    if (!file) {
      fail(
        item.type === "profile_photo"
          ? "Take or choose a clear photo of your face first."
          : "Choose a photo or PDF of this document first."
      );
      return;
    }
    if (item.expiryRequired && !expiryDate) {
      fail(`Enter the expiry date on your ${item.label.toLowerCase()}.`);
      return;
    }
    if (expiryDate && expiryDate <= todayIso()) {
      fail(
        `That ${item.label.toLowerCase()} expiry date has passed. Upload a current document.`
      );
      return;
    }
    if (item.type === "profile_photo" && file.type === "application/pdf") {
      fail("Your profile photo must be a photo, not a PDF.");
      return;
    }
    if (file.size > MAX_BYTES && file.type === "application/pdf") {
      fail("That PDF is larger than 10MB. Choose a smaller file.");
      return;
    }

    setBusyType(item.type);
    setErrors((current) => ({ ...current, [item.type]: "" }));
    setNotice("");
    try {
      const prepared =
        file.type === "application/pdf"
          ? file
          : await preparePhotoForUpload(file);
      if (prepared.size > MAX_BYTES) {
        fail("That file is larger than 10MB. Choose a smaller photo or PDF.");
        return;
      }
      const extension =
        prepared.type === "application/pdf"
          ? "pdf"
          : prepared.type === "image/png"
            ? "png"
            : prepared.type === "image/webp"
              ? "webp"
              : "jpg";
      const saved = await uploadCourierDocument(
        item.type,
        expiryDate,
        prepared,
        `document.${extension}`
      );
      const next = [
        ...documents.filter((doc) => doc.document_type !== item.type),
        saved,
      ];
      applyDocuments(next);
      setFiles((current) => ({ ...current, [item.type]: undefined }));
      setNotice(
        `${item.label} sent. It is waiting for review — we will show the result here.`
      );
    } catch (error) {
      // Keep the chosen file so Retry is one tap.
      fail(errorText(error));
    } finally {
      setBusyType(null);
    }
  };

  return (
    <section aria-label="Rider documents">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-bold">Your documents</h2>
          <p className="mt-1 text-sm leading-relaxed text-muted-light">
            {status === "approved" && missing.length === 0
              ? "All documents are approved. You are ready to go online."
              : status === "approved"
                ? "A document below needs attention before you can go online again."
                : status === "rejected"
                  ? "Your rider account was not approved. Fix anything below, then contact support."
                  : status === "suspended"
                    ? "Your rider account is suspended. You cannot go online right now."
                    : missing.length === 0
                      ? "All documents are approved. An admin still needs to approve your rider account."
                      : `Still needed: ${missing.map((item) => item.label).join(", ")}.`}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refresh()}
          disabled={refreshing}
          className="flex min-h-[48px] shrink-0 items-center gap-2 rounded-full bg-teal-input px-4 text-sm font-bold text-teal-deep transition hover:bg-teal-mint active:scale-95 disabled:opacity-50"
        >
          <ArrowClockwise
            size={18}
            weight="bold"
            className={refreshing ? "animate-spin" : ""}
            aria-hidden
          />
          {refreshing ? "Checking…" : "Refresh"}
        </button>
      </div>

      {notice && (
        <p
          role="status"
          className="mt-4 rounded-2xl bg-teal-soft px-4 py-3 text-sm font-semibold text-teal-deep"
        >
          {notice}
        </p>
      )}

      <ul className="mt-4 space-y-3">
        {REQUIRED_RIDER_DOCUMENTS.map((item) => {
          const doc = byType.get(item.type);
          const state = docState(doc);
          const busy = busyType === item.type;
          const selected = files[item.type];
          const inputId = `rider-document-${item.type}`;
          return (
            <li
              key={item.type}
              className="rounded-3xl border border-teal-input bg-white p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <h3 className="text-sm font-bold">{item.label}</h3>
                  <p className="mt-0.5 text-xs leading-relaxed text-muted-light">
                    {item.hint}
                  </p>
                  {doc?.expiry_date && (
                    <p className="tnum mt-1 text-xs font-semibold text-muted-light">
                      Expires {doc.expiry_date}
                    </p>
                  )}
                </div>
                <span
                  className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${STATE_STYLE[state]}`}
                >
                  {state === "approved" ? (
                    <Check size={13} weight="bold" aria-hidden />
                  ) : state === "pending" ? (
                    <Clock size={13} weight="bold" aria-hidden />
                  ) : state === "rejected" || state === "expired" ? (
                    <WarningCircle size={13} weight="bold" aria-hidden />
                  ) : null}
                  {STATE_LABEL[state]}
                </span>
              </div>

              {state === "rejected" && doc?.rejection_reason && (
                <p className="mt-3 rounded-2xl bg-red-50 px-3.5 py-2.5 text-sm font-semibold text-danger-light">
                  Reason: {doc.rejection_reason}
                </p>
              )}
              {state === "expired" && (
                <p className="mt-3 rounded-2xl bg-red-50 px-3.5 py-2.5 text-sm font-semibold text-danger-light">
                  This document has expired. Upload a current one.
                </p>
              )}
              {state === "approved" && (
                <p className="mt-3 text-xs leading-relaxed text-muted-light">
                  Replacing it sends the new file for review and takes you
                  offline until it is approved again.
                </p>
              )}

              {(item.expiryRequired || doc?.expiry_date) && (
                <div className="mt-3">
                  <label className="label" htmlFor={`${inputId}-expiry`}>
                    Expiry date{item.expiryRequired ? "" : " (if it has one)"}
                  </label>
                  <input
                    id={`${inputId}-expiry`}
                    type="date"
                    min={tomorrowIso()}
                    value={expiry[item.type] ?? ""}
                    onChange={(event) =>
                      setExpiry((current) => ({
                        ...current,
                        [item.type]: event.target.value,
                      }))
                    }
                    className="input-field tnum"
                  />
                </div>
              )}

              <div className="mt-3 flex flex-wrap items-center gap-2">
                <label
                  htmlFor={inputId}
                  className="flex min-h-[48px] cursor-pointer items-center gap-2 rounded-full bg-teal-input px-4 text-sm font-bold text-teal-deep transition hover:bg-teal-mint active:scale-95"
                >
                  {item.type === "profile_photo" ? (
                    <Camera size={18} weight="bold" aria-hidden />
                  ) : (
                    <UploadSimple size={18} weight="bold" aria-hidden />
                  )}
                  {selected
                    ? "Choose a different file"
                    : doc
                      ? "Choose replacement"
                      : item.type === "profile_photo"
                        ? "Take or choose photo"
                        : "Choose photo or PDF"}
                </label>
                <input
                  id={inputId}
                  type="file"
                  className="sr-only"
                  accept={
                    item.type === "profile_photo"
                      ? "image/jpeg,image/png,image/webp"
                      : "image/jpeg,image/png,image/webp,application/pdf"
                  }
                  {...(item.type === "profile_photo"
                    ? { capture: "environment" as const }
                    : {})}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    setFiles((current) => ({
                      ...current,
                      [item.type]: file,
                    }));
                    setErrors((current) => ({ ...current, [item.type]: "" }));
                  }}
                />
                <button
                  type="button"
                  disabled={busy || !selected}
                  onClick={() => void upload(item)}
                  className="min-h-[48px] rounded-full bg-teal px-5 text-sm font-bold text-white transition hover:bg-teal-dark active:scale-95 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {busy
                    ? "Uploading…"
                    : errors[item.type] && selected
                      ? "Retry upload"
                      : doc
                        ? "Upload replacement"
                        : "Upload"}
                </button>
              </div>
              {selected && (
                <p className="mt-2 truncate text-xs font-semibold text-muted-light">
                  Selected: {selected.name} (
                  {Math.max(1, Math.round(selected.size / 1024))} KB)
                </p>
              )}
              {busy && (
                <div
                  role="progressbar"
                  aria-label={`Uploading ${item.label}`}
                  className="mt-3 h-2 overflow-hidden rounded-full bg-teal-input"
                >
                  <div className="h-full w-1/2 animate-pulse rounded-full bg-teal" />
                </div>
              )}
              {errors[item.type] && (
                <p role="alert" className="field-error mt-2">
                  {errors[item.type]}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      <p className="helper mt-3">
        Photos are made smaller on your phone before upload. PDFs must be
        10MB or less. Documents are private — only you and RouteFlow admin
        can open them.
      </p>
    </section>
  );
}
