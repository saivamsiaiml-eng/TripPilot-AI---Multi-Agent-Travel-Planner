"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/$/, "");

type CheckoutVerification = {
  status: "paid" | "pending" | "expired";
  amount_total: 100;
  currency: "usd";
  mode: "test";
  trip_booking_created: false;
  message: string;
};

type PageState =
  | { kind: "loading" }
  | { kind: "verified"; result: CheckoutVerification }
  | { kind: "error"; message: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isCheckoutVerification(
  value: unknown,
): value is CheckoutVerification {
  return (
    isRecord(value) &&
    (value.status === "paid" ||
      value.status === "pending" ||
      value.status === "expired") &&
    value.amount_total === 100 &&
    value.currency === "usd" &&
    value.mode === "test" &&
    value.trip_booking_created === false &&
    typeof value.message === "string"
  );
}

function getErrorMessage(body: unknown): string {
  if (isRecord(body) && typeof body.detail === "string") {
    return body.detail;
  }
  return "Could not verify the Stripe test session.";
}

export default function CheckoutSuccessPage() {
  const [pageState, setPageState] = useState<PageState>({
    kind: "loading",
  });

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    async function verifySession() {
      const sessionId = new URLSearchParams(window.location.search).get(
        "session_id",
      );
      if (!sessionId || !/^cs_test_[A-Za-z0-9]+$/.test(sessionId)) {
        setPageState({
          kind: "error",
          message: "A valid Stripe test session ID was not provided.",
        });
        return;
      }

      try {
        const response = await fetch(
          `${API_BASE_URL}/api/v1/payments/test-checkout/${encodeURIComponent(sessionId)}`,
          { signal: controller.signal },
        );
        const body: unknown = await response.json();
        if (!response.ok) {
          throw new Error(getErrorMessage(body));
        }
        if (!isCheckoutVerification(body)) {
          throw new Error("The API returned an invalid Stripe session status.");
        }
        if (active) {
          setPageState({ kind: "verified", result: body });
        }
      } catch (error) {
        if (!active || controller.signal.aborted) {
          return;
        }
        setPageState({
          kind: "error",
          message:
            error instanceof Error
              ? error.message
              : "Could not verify the Stripe test session.",
        });
      }
    }

    void verifySession();
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  return (
    <main className="checkout-page">
      <section aria-labelledby="checkout-result-title" className="checkout-card">
        <p className="step-label">STRIPE SANDBOX</p>
        <h1 id="checkout-result-title">Test checkout status</h1>
        {pageState.kind === "loading" && (
          <p role="status">Verifying the session with Stripe...</p>
        )}
        {pageState.kind === "error" && (
          <p className="form-feedback error" role="alert">
            {pageState.message}
          </p>
        )}
        {pageState.kind === "verified" && (
          <>
            <p className="checkout-status">
              {pageState.result.status === "paid"
                ? "Test payment verified"
                : pageState.result.status === "expired"
                  ? "Test session expired"
                  : "Test payment is not confirmed"}
            </p>
            <p>{pageState.result.message}</p>
          </>
        )}
        <p className="checkout-disclaimer">
          This $1.00 USD transaction is an integration test only. It is not a
          trip payment and does not create a travel reservation or booking.
        </p>
        <Link className="checkout-return-link" href="/">
          Return to TripPilot
        </Link>
      </section>
    </main>
  );
}
