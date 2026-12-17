import Link from "next/link";

export default function CheckoutCancelPage() {
  return (
    <main className="checkout-page">
      <section aria-labelledby="checkout-cancel-title" className="checkout-card">
        <p className="step-label">STRIPE SANDBOX</p>
        <h1 id="checkout-cancel-title">Checkout canceled</h1>
        <p>
          The standalone test checkout was canceled. No test payment was
          confirmed, and no trip booking was created.
        </p>
        <p className="checkout-disclaimer">
          This demo is not connected to trip prices or travel reservations.
        </p>
        <Link className="checkout-return-link" href="/">
          Return to TripPilot
        </Link>
      </section>
    </main>
  );
}
