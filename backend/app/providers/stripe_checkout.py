import logging
import os
import re
from typing import Literal, TypedDict
from urllib.parse import urlsplit

import stripe

logger = logging.getLogger(__name__)

TEST_CHECKOUT_AMOUNT_CENTS = 100
TEST_CHECKOUT_CURRENCY = "usd"
TEST_CHECKOUT_FLOW = "trippilot_test_checkout"
DEFAULT_FRONTEND_URL = "http://localhost:3000"


class StripeCheckoutUnavailable(Exception):
    """Raised when test-mode Stripe credentials are not configured."""


class StripeCheckoutError(Exception):
    """Raised when Stripe cannot create or verify the test session."""


class StripeCheckoutNotFound(Exception):
    """Raised when the session is not a TripPilot test-checkout session."""


class TestCheckoutStatus(TypedDict):
    status: Literal["paid", "pending", "expired"]
    amount_total: int
    currency: str
    trip_booking_created: Literal[False]
    message: str


def _test_secret_key() -> str:
    secret_key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not secret_key:
        raise StripeCheckoutUnavailable(
            "Stripe test mode is not configured. Set STRIPE_SECRET_KEY to a "
            "Stripe test secret key to use the standalone demo checkout."
        )
    if not secret_key.startswith("sk_test_"):
        raise StripeCheckoutUnavailable(
            "TripPilot accepts Stripe test secret keys only. Live keys are "
            "intentionally disabled."
        )
    return secret_key


def _frontend_url() -> str:
    value = os.environ.get(
        "TRIPPILOT_FRONTEND_URL",
        DEFAULT_FRONTEND_URL,
    ).strip()
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise StripeCheckoutUnavailable(
            "TRIPPILOT_FRONTEND_URL must be an absolute HTTP or HTTPS URL."
        )
    return value.rstrip("/")


def _session_value(session: object, key: str) -> object:
    if isinstance(session, dict):
        return session.get(key)
    return getattr(session, key, None)


def create_test_checkout_session() -> dict[str, str | int]:
    secret_key = _test_secret_key()
    frontend_url = _frontend_url()
    stripe.api_key = secret_key

    try:
        session = stripe.checkout.Session.create(
            mode="payment",
            payment_method_types=["card"],
            line_items=[
                {
                    "price_data": {
                        "currency": TEST_CHECKOUT_CURRENCY,
                        "unit_amount": TEST_CHECKOUT_AMOUNT_CENTS,
                        "product_data": {
                            "name": "TripPilot Stripe test transaction",
                            "description": (
                                "Standalone integration test only. This is not "
                                "a trip payment or booking."
                            ),
                        },
                    },
                    "quantity": 1,
                }
            ],
            success_url=(
                f"{frontend_url}/checkout/success"
                "?session_id={CHECKOUT_SESSION_ID}"
            ),
            cancel_url=f"{frontend_url}/checkout/cancel",
            metadata={
                "trip_pilot_flow": TEST_CHECKOUT_FLOW,
                "trip_booking_created": "false",
            },
            payment_intent_data={
                "metadata": {
                    "trip_pilot_flow": TEST_CHECKOUT_FLOW,
                    "trip_booking_created": "false",
                }
            },
        )
    except stripe.StripeError as exc:
        logger.warning(
            "Stripe test Checkout session creation failed: %s",
            type(exc).__name__,
        )
        raise StripeCheckoutError(
            "Stripe could not create the test Checkout session. Please try "
            "again later."
        ) from exc

    session_id = _session_value(session, "id")
    checkout_url = _session_value(session, "url")
    parsed_checkout_url = (
        urlsplit(checkout_url) if isinstance(checkout_url, str) else None
    )
    if (
        not isinstance(session_id, str)
        or not re.fullmatch(r"cs_test_[A-Za-z0-9]+", session_id)
        or parsed_checkout_url is None
        or parsed_checkout_url.scheme != "https"
        or parsed_checkout_url.hostname != "checkout.stripe.com"
    ):
        raise StripeCheckoutError(
            "Stripe returned an invalid test Checkout session."
        )

    return {
        "session_id": session_id,
        "checkout_url": checkout_url,
        "amount_total": TEST_CHECKOUT_AMOUNT_CENTS,
        "currency": TEST_CHECKOUT_CURRENCY,
    }


def verify_test_checkout_session(session_id: str) -> TestCheckoutStatus:
    if not re.fullmatch(r"cs_test_[A-Za-z0-9]+", session_id):
        raise StripeCheckoutNotFound("Test Checkout session was not found.")

    stripe.api_key = _test_secret_key()
    try:
        session = stripe.checkout.Session.retrieve(session_id)
    except stripe.InvalidRequestError as exc:
        raise StripeCheckoutNotFound(
            "Test Checkout session was not found."
        ) from exc
    except stripe.StripeError as exc:
        logger.warning(
            "Stripe test Checkout session verification failed: %s",
            type(exc).__name__,
        )
        raise StripeCheckoutError(
            "Stripe could not verify the test Checkout session. Please try "
            "again later."
        ) from exc

    metadata = _session_value(session, "metadata")
    if (
        not isinstance(metadata, dict)
        or metadata.get("trip_pilot_flow") != TEST_CHECKOUT_FLOW
        or metadata.get("trip_booking_created") != "false"
        or _session_value(session, "amount_total") != TEST_CHECKOUT_AMOUNT_CENTS
        or _session_value(session, "currency") != TEST_CHECKOUT_CURRENCY
    ):
        raise StripeCheckoutNotFound("Test Checkout session was not found.")

    payment_status = _session_value(session, "payment_status")
    session_status = _session_value(session, "status")
    if payment_status == "paid":
        status: Literal["paid", "pending", "expired"] = "paid"
        message = (
            "Stripe verified the $1.00 test-mode transaction. No trip payment "
            "or booking was created."
        )
    elif session_status == "expired":
        status = "expired"
        message = (
            "This Stripe test Checkout session expired. No trip payment or "
            "booking was created."
        )
    else:
        status = "pending"
        message = (
            "Stripe has not confirmed payment for this test session. No trip "
            "payment or booking was created."
        )

    return {
        "status": status,
        "amount_total": TEST_CHECKOUT_AMOUNT_CENTS,
        "currency": TEST_CHECKOUT_CURRENCY,
        "trip_booking_created": False,
        "message": message,
    }
