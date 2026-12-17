from types import SimpleNamespace

import pytest
import stripe

from app.providers import stripe_checkout


def test_create_checkout_uses_only_fixed_standalone_test_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("TRIPPILOT_FRONTEND_URL", "http://localhost:3000")
    captured: dict[str, object] = {}

    def create_session(**params: object) -> SimpleNamespace:
        captured.update(params)
        return SimpleNamespace(
            id="cs_test_abc123",
            url="https://checkout.stripe.com/c/pay/cs_test_abc123",
        )

    monkeypatch.setattr(
        stripe.checkout.Session,
        "create",
        create_session,
    )

    result = stripe_checkout.create_test_checkout_session()

    line_items = captured["line_items"]
    assert isinstance(line_items, list) and line_items
    line_item = line_items[0]
    assert isinstance(line_item, dict)
    price_data = line_item["price_data"]
    assert isinstance(price_data, dict)
    assert price_data["unit_amount"] == 100
    assert price_data["currency"] == "usd"
    assert result == {
        "session_id": "cs_test_abc123",
        "checkout_url": "https://checkout.stripe.com/c/pay/cs_test_abc123",
        "amount_total": 100,
        "currency": "usd",
    }
    assert captured["success_url"] == (
        "http://localhost:3000/checkout/success"
        "?session_id={CHECKOUT_SESSION_ID}"
    )
    assert captured["cancel_url"] == "http://localhost:3000/checkout/cancel"
    metadata = captured["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["trip_booking_created"] == "false"


@pytest.mark.parametrize(
    ("secret_key", "message"),
    [
        ("", "not configured"),
        ("sk_live_do_not_use", "test secret keys only"),
    ],
)
def test_create_checkout_rejects_missing_or_live_keys(
    monkeypatch: pytest.MonkeyPatch,
    secret_key: str,
    message: str,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", secret_key)

    with pytest.raises(stripe_checkout.StripeCheckoutUnavailable, match=message):
        stripe_checkout.create_test_checkout_session()


@pytest.mark.parametrize(
    "checkout_url",
    [
        "http://checkout.stripe.com/c/pay/cs_test_abc123",
        "https://malicious.example/c/pay/cs_test_abc123",
    ],
)
def test_create_checkout_rejects_untrusted_redirect_urls(
    monkeypatch: pytest.MonkeyPatch,
    checkout_url: str,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setattr(
        stripe.checkout.Session,
        "create",
        lambda **_: SimpleNamespace(
            id="cs_test_abc123",
            url=checkout_url,
        ),
    )

    with pytest.raises(stripe_checkout.StripeCheckoutError):
        stripe_checkout.create_test_checkout_session()


@pytest.mark.parametrize(
    ("payment_status", "session_status", "expected_status"),
    [
        ("paid", "complete", "paid"),
        ("unpaid", "open", "pending"),
        ("unpaid", "expired", "expired"),
    ],
)
def test_verification_reports_only_the_retrieved_stripe_status(
    monkeypatch: pytest.MonkeyPatch,
    payment_status: str,
    session_status: str,
    expected_status: str,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        lambda session_id: SimpleNamespace(
            metadata={
                "trip_pilot_flow": stripe_checkout.TEST_CHECKOUT_FLOW,
                "trip_booking_created": "false",
            },
            amount_total=100,
            currency="usd",
            payment_status=payment_status,
            status=session_status,
        ),
    )

    result = stripe_checkout.verify_test_checkout_session("cs_test_abc123")

    assert result["status"] == expected_status
    assert result["trip_booking_created"] is False
    assert result["amount_total"] == 100


def test_verification_rejects_unrelated_or_invalid_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    retrieve_calls: list[str] = []
    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        lambda session_id: retrieve_calls.append(session_id),
    )

    with pytest.raises(stripe_checkout.StripeCheckoutNotFound):
        stripe_checkout.verify_test_checkout_session("cs_live_abc123")
    assert retrieve_calls == []

    monkeypatch.setattr(
        stripe.checkout.Session,
        "retrieve",
        lambda _: SimpleNamespace(
            metadata={"trip_pilot_flow": "another_flow"},
            amount_total=100,
            currency="usd",
            payment_status="paid",
            status="complete",
        ),
    )
    with pytest.raises(stripe_checkout.StripeCheckoutNotFound):
        stripe_checkout.verify_test_checkout_session("cs_test_abc123")


def test_frontend_url_must_be_absolute_http_or_https(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("TRIPPILOT_FRONTEND_URL", "//example.com")

    with pytest.raises(
        stripe_checkout.StripeCheckoutUnavailable,
        match="absolute HTTP or HTTPS",
    ):
        stripe_checkout.create_test_checkout_session()
