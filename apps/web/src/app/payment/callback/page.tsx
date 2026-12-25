"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Check, WarningCircle } from "@phosphor-icons/react";
import { Logo } from "@/components/Logo";
import { refreshSession } from "@/lib/api/auth";
import { formatKobo } from "@/lib/money";
import {
  PaymentApiError,
  paymentStatusLabel,
  verifyPayment,
  type PaymentVerifyResult,
} from "@/lib/api/payments";

type State =
  | { kind: "checking" }
  | { kind: "done"; result: PaymentVerifyResult }
  | { kind: "signin" }
  | { kind: "error"; message: string };

/**
 * Where Paystack sends the customer/rider back after checkout.
 * The reference alone proves nothing: we restore the session and ask
 * our server to verify with Paystack before saying "paid".
 */
export default function PaymentCallbackPage() {
  const [state, setState] = useState<State>({ kind: "checking" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const reference = new URLSearchParams(window.location.search).get(
        "reference"
      );
      if (!reference) {
        setState({
          kind: "error",
          message:
            "This payment link is missing its reference. Open RouteFlow and check your delivery — if payment went through, it will show there.",
        });
        return;
      }
      setState({ kind: "checking" });
      try {
        const tokens = await refreshSession();
        if (!tokens) {
          if (!cancelled) setState({ kind: "signin" });
          return;
        }
        const result = await verifyPayment(reference);
        if (!cancelled) setState({ kind: "done", result });
      } catch (error) {
        if (cancelled) return;
        if (error instanceof PaymentApiError && error.status === 401) {
          setState({ kind: "signin" });
        } else {
          setState({
            kind: "error",
            message:
              error instanceof Error
                ? error.message
                : "We could not confirm this payment yet. Check your delivery in the app — do not pay again until you see the status there.",
          });
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const result = state.kind === "done" ? state.result : null;
  const paid = result?.payment_status === "paid";
  const processing =
    result?.payment_status === "processing" ||
    result?.payment_status === "unpaid";
  const isRemittance = result?.purpose === "remittance";

  return (
    <main className="flex min-h-dvh items-center justify-center bg-teal-soft p-5">
      <div className="w-full max-w-md rounded-[28px] bg-white p-6 shadow-card">
        <Logo size={44} />
        {state.kind === "checking" && (
          <>
            <h1 className="mt-6 text-xl font-bold">Confirming your payment…</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              We are checking with Paystack. This takes a few seconds — please
              do not pay again.
            </p>
          </>
        )}
        {state.kind === "signin" && (
          <>
            <h1 className="mt-6 text-xl font-bold">Sign in to see your payment</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              Your payment may already be complete. Sign in with your phone
              number and open your delivery — the payment status will show
              there. Do not pay again until you check.
            </p>
            <Link href="/" className="btn-primary mt-6">
              Open RouteFlow
            </Link>
          </>
        )}
        {state.kind === "error" && (
          <>
            <h1 className="mt-6 flex items-center gap-2 text-xl font-bold">
              <WarningCircle size={26} weight="bold" className="text-cream-text" aria-hidden />
              We could not confirm it yet
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-light" role="alert">
              {state.message}
            </p>
            <button
              type="button"
              className="btn-primary mt-6"
              onClick={() => setAttempt((n) => n + 1)}
            >
              Check again
            </button>
            <Link href="/" className="btn-secondary mt-3">
              Open RouteFlow
            </Link>
          </>
        )}
        {result && paid && (
          <>
            <h1 className="mt-6 flex items-center gap-2 text-xl font-bold">
              <span className="flex h-10 w-10 items-center justify-center rounded-full bg-teal text-white">
                <Check size={22} weight="bold" aria-hidden />
              </span>
              {isRemittance ? "Remittance received" : "Payment received"}
            </h1>
            <p className="mt-3 text-sm leading-relaxed text-muted-light">
              {formatKobo(result.amount_kobo)} confirmed.{" "}
              {isRemittance
                ? "Your wallet balance has been updated."
                : "We are finding your rider now."}
            </p>
            <Link href="/" className="btn-primary mt-6">
              {isRemittance ? "Back to RouteFlow" : "Track your delivery"}
            </Link>
          </>
        )}
        {result && processing && (
          <>
            <h1 className="mt-6 text-xl font-bold">Payment is still processing</h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              Paystack has not confirmed {formatKobo(result.amount_kobo)} yet.
              Bank transfers can take a few minutes. Check again shortly — do
              not pay twice.
            </p>
            <button
              type="button"
              className="btn-primary mt-6"
              onClick={() => setAttempt((n) => n + 1)}
            >
              Check again
            </button>
            <Link href="/" className="btn-secondary mt-3">
              Open RouteFlow
            </Link>
          </>
        )}
        {result && !paid && !processing && (
          <>
            <h1 className="mt-6 flex items-center gap-2 text-xl font-bold">
              <WarningCircle size={26} weight="bold" className="text-cream-text" aria-hidden />
              {paymentStatusLabel(result.payment_status)}
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-muted-light">
              {isRemittance
                ? "This remittance did not complete, so your balance has not changed. You can try again from your wallet."
                : "This payment did not complete, so no rider has been sent yet. Open your delivery to pay again, or cancel and book with cash on delivery."}
            </p>
            <Link href="/" className="btn-primary mt-6">
              Open RouteFlow
            </Link>
          </>
        )}
      </div>
    </main>
  );
}
