"""Stripe billing endpoints with mocked Stripe — no live keys or network."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Dict, Iterator, Optional
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.auth.deps import CurrentUser, OrgContext, get_current_user
from app.db.models import Membership, Organization, StripeEvent, Subscription
from app.main import app
from app.routers.saas import billing
from app.services.entitlements import ORG_PLAN_CHECK, PLAN_MODULES


PRICE_ENV = {
    "STRIPE_PRICE_CLEANER": "price_cleaner_test",
    "STRIPE_PRICE_EQUITY": "price_equity_test",
    "STRIPE_PRICE_TRACKER": "price_tracker_test",
    "STRIPE_PRICE_CLOSER": "price_closer_test",
    "STRIPE_PRICE_SUITE": "price_suite_test",
    "STRIPE_TRIAL_DAYS": "30",
    "PUBLIC_WEB_URL": "https://totalrewardsaccelerator.com",
}


class MemorySession:
    """In-memory stand-in for the handful of billing queries."""

    def __init__(self) -> None:
        self.orgs: Dict[uuid.UUID, Organization] = {}
        self.subs_by_org: Dict[uuid.UUID, Subscription] = {}
        self.events: Dict[str, StripeEvent] = {}
        self.added: list[Any] = []

    def get(self, model: Any, ident: Any) -> Any:
        name = getattr(model, "__name__", "")
        if name == "Organization":
            return self.orgs.get(ident)
        if name == "StripeEvent":
            return self.events.get(ident)
        if name == "Subscription":
            for sub in self.subs_by_org.values():
                if getattr(sub, "id", None) == ident:
                    return sub
        return None

    def scalar(self, stmt: Any) -> Any:
        compiled = stmt.compile()
        sql = str(compiled).lower()
        params = compiled.params
        if "subscriptions" not in sql:
            return None
        if "where" in sql and "stripe_subscription_id" in sql.split("where", 1)[1]:
            wanted = next(iter(params.values()), None)
            for sub in self.subs_by_org.values():
                if sub.stripe_subscription_id == wanted:
                    return sub
            return None
        org_id = next(iter(params.values()), None)
        return self.subs_by_org.get(org_id)

    def add(self, obj: Any) -> None:
        self.added.append(obj)
        self._index(obj)

    def flush(self) -> None:
        for obj in list(self.added) + list(self.subs_by_org.values()):
            self._index(obj)

    def execute(self, *args: Any, **kwargs: Any) -> Any:
        result = MagicMock()
        result.scalar.return_value = None
        return result

    def _index(self, obj: Any) -> None:
        if isinstance(obj, StripeEvent) or obj.__class__.__name__ == "StripeEvent":
            self.events[obj.event_id] = obj
        if isinstance(obj, Subscription) or obj.__class__.__name__ == "Subscription":
            if getattr(obj, "org_id", None) is not None:
                self.subs_by_org[obj.org_id] = obj


def _org(plan: str = "trial") -> Organization:
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        plan=plan,
        max_upload_rows=5000,
        suspended=False,
    )
    return org


def _user() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), email="owner@example.com", raw={})


def _ctx(org: Organization, role: str = "owner") -> OrgContext:
    membership = Membership(id=uuid.uuid4(), org_id=org.id, user_id=uuid.uuid4(), role=role)
    return OrgContext(user=_user(), org=org, membership=membership, workspace=None)


def _stripe_mock() -> MagicMock:
    stripe = MagicMock()
    stripe.Customer.create.return_value = {"id": "cus_test"}
    stripe.checkout.Session.create.return_value = {
        "id": "cs_test",
        "url": "https://checkout.stripe.com/c/pay/cs_test",
    }
    stripe.billing_portal.Session.create.return_value = {
        "url": "https://billing.stripe.com/p/session/test",
    }
    return stripe


@pytest.fixture(autouse=True)
def _clean_billing_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in (
        "STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET",
        "STRIPE_PRICE_CLEANER",
        "STRIPE_PRICE_EQUITY",
        "STRIPE_PRICE_TRACKER",
        "STRIPE_PRICE_CLOSER",
        "STRIPE_PRICE_SUITE",
        "STRIPE_TRIAL_DAYS",
        "PUBLIC_WEB_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def stripe_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_mocked_not_live")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_mocked_not_live")
    for key, value in PRICE_ENV.items():
        monkeypatch.setenv(key, value)


def _override_user(user: Optional[CurrentUser] = None) -> CurrentUser:
    current = user or _user()
    app.dependency_overrides[get_current_user] = lambda: current
    return current


@contextmanager
def _billing_db(session: MemorySession, ctx: OrgContext) -> Iterator[None]:
    @contextmanager
    def fake_get_session() -> Iterator[MemorySession]:
        yield session

    with (
        patch.object(billing, "get_session", fake_get_session),
        patch.object(billing, "ensure_user_org", return_value=ctx),
        patch.object(billing, "bind_rls", lambda *a, **k: None),
        patch.object(billing, "allow_trial_plan", lambda *a, **k: None),
        patch.object(billing, "ensure_stripe_events", lambda *a, **k: None),
    ):
        yield


def test_org_plan_check_covers_entitlement_plans() -> None:
    assert set(ORG_PLAN_CHECK) == set(PLAN_MODULES)


def test_catalog_is_public_and_lists_products(client: TestClient) -> None:
    res = client.get("/api/v1/billing/catalog")
    assert res.status_code == 200
    body = res.json()
    ids = [p["id"] for p in body["products"]]
    assert ids == ["cleaner", "equity", "tracker", "closer", "suite"]
    assert body["stripe_enabled"] is False
    assert all(p["checkout_ready"] is False for p in body["products"])
    assert body["promo"]["detail"].startswith("Card required.")
    assert "Cancel anytime from Billing → Manage payment method." in body["promo"]["detail"]


def test_catalog_marks_checkout_ready_when_mocked_stripe_configured(
    client: TestClient, stripe_env: None
) -> None:
    stripe = _stripe_mock()
    with patch.object(billing, "_stripe", return_value=stripe):
        res = client.get("/api/v1/billing/catalog")
    assert res.status_code == 200
    body = res.json()
    assert body["stripe_enabled"] is True
    assert all(p["checkout_ready"] is True for p in body["products"])
    assert all("stripe_price_env" not in p for p in body["products"])


def test_checkout_requires_auth(client: TestClient, stripe_env: None) -> None:
    with patch("app.auth.deps.saas_enabled", return_value=True):
        res = client.post("/api/v1/billing/checkout", json={"product": "suite"})
    assert res.status_code == 401


def test_checkout_is_owner_only(client: TestClient, stripe_env: None) -> None:
    org = _org("trial")
    session = MemorySession()
    session.orgs[org.id] = org
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org, role="admin")),
    ):
        res = client.post("/api/v1/billing/checkout", json={"product": "suite"})
    assert res.status_code == 403
    stripe.checkout.Session.create.assert_not_called()


def test_checkout_enforces_one_license_rule(client: TestClient, stripe_env: None) -> None:
    org = _org("suite")
    session = MemorySession()
    session.orgs[org.id] = org
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org, role="owner")),
    ):
        res = client.post("/api/v1/billing/checkout", json={"product": "cleaner"})
    assert res.status_code == 409
    stripe.checkout.Session.create.assert_not_called()


def test_checkout_rejects_external_redirect_urls(client: TestClient, stripe_env: None) -> None:
    org = _org("trial")
    session = MemorySession()
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org)),
    ):
        res = client.post(
            "/api/v1/billing/checkout",
            json={
                "product": "suite",
                "success_url": "https://evil.example/steal",
                "cancel_url": "https://totalrewardsaccelerator.com/app/billing?checkout=cancel",
            },
        )
    assert res.status_code == 400
    assert "success_url" in res.json()["detail"]
    stripe.checkout.Session.create.assert_not_called()


def test_checkout_allows_public_web_and_localhost_redirects(
    client: TestClient, stripe_env: None
) -> None:
    org = _org("trial")
    session = MemorySession()
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org)),
    ):
        res = client.post(
            "/api/v1/billing/checkout",
            json={
                "product": "cleaner",
                "success_url": "https://totalrewardsaccelerator.com/app/billing?checkout=success",
                "cancel_url": "http://localhost:3000/app/billing?checkout=cancel",
            },
        )
    assert res.status_code == 200
    kwargs = stripe.checkout.Session.create.call_args.kwargs
    assert kwargs["success_url"].startswith("https://totalrewardsaccelerator.com/")
    assert kwargs["cancel_url"].startswith("http://localhost:3000/")
    assert kwargs["subscription_data"]["trial_period_days"] == 30
    assert res.json()["trial_days"] == 30


def test_checkout_does_not_offer_a_second_trial(client: TestClient, stripe_env: None) -> None:
    org = _org("trial")
    session = MemorySession()
    sub = Subscription(
        org_id=org.id,
        status="canceled",
        stripe_customer_id="cus_existing",
        stripe_subscription_id="sub_previous",
        modules_json=[],
    )
    session.add(sub)
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org)),
    ):
        res = client.post("/api/v1/billing/checkout", json={"product": "suite"})
    assert res.status_code == 200
    kwargs = stripe.checkout.Session.create.call_args.kwargs
    assert "trial_period_days" not in kwargs["subscription_data"]
    assert kwargs["metadata"]["trial_days"] == "0"
    assert res.json()["trial_days"] == 0
    stripe.Customer.create.assert_not_called()


def test_checkout_503_when_stripe_is_not_configured(client: TestClient) -> None:
    _override_user()
    res = client.post("/api/v1/billing/checkout", json={"product": "suite"})
    assert res.status_code == 503
    assert "not configured" in res.json()["detail"].lower()


def test_portal_creates_full_management_session(client: TestClient, stripe_env: None) -> None:
    org = _org("suite")
    session = MemorySession()
    session.add(
        Subscription(
            org_id=org.id,
            status="active",
            stripe_customer_id="cus_portal",
            stripe_subscription_id="sub_portal",
            modules_json=["cleaner", "equity", "tracker", "closer"],
        )
    )
    _override_user()
    stripe = _stripe_mock()
    with (
        patch.object(billing, "_stripe", return_value=stripe),
        _billing_db(session, _ctx(org)),
    ):
        res = client.post("/api/v1/billing/portal")
    assert res.status_code == 200
    assert res.json()["url"].startswith("https://billing.stripe.com/")
    kwargs = stripe.billing_portal.Session.create.call_args.kwargs
    assert kwargs["customer"] == "cus_portal"
    assert kwargs["return_url"] == "https://totalrewardsaccelerator.com/app/billing"
    assert "flow_data" not in kwargs


def test_portal_503_when_stripe_is_not_configured(client: TestClient) -> None:
    _override_user()
    res = client.post("/api/v1/billing/portal")
    assert res.status_code == 503


def test_webhook_503_when_stripe_is_not_configured(client: TestClient) -> None:
    res = client.post("/api/v1/billing/webhook", content=b"{}")
    assert res.status_code == 503


def test_webhook_rejects_bad_signature(client: TestClient, stripe_env: None) -> None:
    stripe = _stripe_mock()
    stripe.Webhook.construct_event.side_effect = ValueError("bad signature")
    with patch.object(billing, "_stripe", return_value=stripe):
        res = client.post(
            "/api/v1/billing/webhook",
            content=b'{"id":"evt_bad"}',
            headers={"stripe-signature": "t=1,v1=nope"},
        )
    assert res.status_code == 400
    assert "Webhook error" in res.json()["detail"]


def _post_event(client: TestClient, stripe: MagicMock, event: Dict[str, Any]) -> Any:
    stripe.Webhook.construct_event.return_value = event
    with patch.object(billing, "_stripe", return_value=stripe):
        return client.post(
            "/api/v1/billing/webhook",
            content=b"{}",
            headers={"stripe-signature": "t=1,v1=ok"},
        )


def test_webhook_checkout_completed_activates_single_module_plan(
    client: TestClient, stripe_env: None
) -> None:
    org = _org("trial")
    session = MemorySession()
    session.orgs[org.id] = org
    stripe = _stripe_mock()
    event = {
        "id": "evt_checkout_cleaner",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_1",
                "subscription": "sub_1",
                "metadata": {
                    "org_id": str(org.id),
                    "plan": "cleaner",
                    "product": "cleaner",
                    "trial_days": "30",
                },
            }
        },
    }
    with _billing_db(session, _ctx(org)):
        res = _post_event(client, stripe, event)
    assert res.status_code == 200
    assert res.json()["received"] is True
    assert org.plan == "cleaner"
    assert org.entitlements_json == ["cleaner"]
    sub = session.subs_by_org[org.id]
    assert sub.status == "trialing"
    assert sub.stripe_subscription_id == "sub_1"
    assert sub.modules_json == ["cleaner"]
    assert "evt_checkout_cleaner" in session.events


def test_webhook_checkout_completed_activates_suite(client: TestClient, stripe_env: None) -> None:
    org = _org("trial")
    session = MemorySession()
    session.orgs[org.id] = org
    stripe = _stripe_mock()
    event = {
        "id": "evt_checkout_suite",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_suite",
                "subscription": "sub_suite",
                "metadata": {
                    "org_id": str(org.id),
                    "plan": "suite",
                    "product": "suite",
                    "trial_days": "0",
                },
            }
        },
    }
    with _billing_db(session, _ctx(org)):
        res = _post_event(client, stripe, event)
    assert res.status_code == 200
    assert org.plan == "suite"
    assert org.entitlements_json is None
    assert session.subs_by_org[org.id].status == "active"
    assert session.subs_by_org[org.id].modules_json == ["cleaner", "equity", "tracker", "closer"]


def test_webhook_is_idempotent_for_replayed_events(client: TestClient, stripe_env: None) -> None:
    org = _org("trial")
    session = MemorySession()
    session.orgs[org.id] = org
    stripe = _stripe_mock()
    event = {
        "id": "evt_replay",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "customer": "cus_replay",
                "subscription": "sub_replay",
                "metadata": {
                    "org_id": str(org.id),
                    "plan": "equity",
                    "product": "equity",
                    "trial_days": "30",
                },
            }
        },
    }
    with _billing_db(session, _ctx(org)):
        first = _post_event(client, stripe, event)
        org.plan = "suite"
        second = _post_event(client, stripe, event)
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json().get("duplicate") is True
    assert org.plan == "suite"


def test_webhook_subscription_updated_deleted_and_paused(
    client: TestClient, stripe_env: None
) -> None:
    org = _org("tracker")
    session = MemorySession()
    session.orgs[org.id] = org
    session.add(
        Subscription(
            org_id=org.id,
            status="trialing",
            stripe_customer_id="cus_upd",
            stripe_subscription_id="sub_upd",
            modules_json=["tracker"],
        )
    )
    stripe = _stripe_mock()
    updated = {
        "id": "evt_updated",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_upd",
                "status": "active",
                "metadata": {"plan": "tracker", "product": "tracker"},
            }
        },
    }
    paused = {
        "id": "evt_paused",
        "type": "customer.subscription.paused",
        "data": {"object": {"id": "sub_upd"}},
    }
    deleted = {
        "id": "evt_deleted",
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_upd"}},
    }
    with _billing_db(session, _ctx(org)):
        res_updated = _post_event(client, stripe, updated)
        assert res_updated.status_code == 200
        assert session.subs_by_org[org.id].status == "active"
        assert org.plan == "tracker"

        res_paused = _post_event(client, stripe, paused)
        assert res_paused.status_code == 200
        assert session.subs_by_org[org.id].status == "paused"
        assert org.plan == "trial"

        org.plan = "closer"
        session.subs_by_org[org.id].status = "active"
        res_deleted = _post_event(client, stripe, deleted)
        assert res_deleted.status_code == 200
        assert session.subs_by_org[org.id].status == "canceled"
        assert org.plan == "trial"


def test_redirect_url_helper_allows_only_configured_origins() -> None:
    assert billing.redirect_url_allowed(
        "https://totalrewardsaccelerator.com/app/billing",
        "https://totalrewardsaccelerator.com",
    )
    assert billing.redirect_url_allowed("http://127.0.0.1:3000/app/billing")
    assert billing.redirect_url_allowed("http://localhost:3000/ok")
    assert not billing.redirect_url_allowed("https://evil.example/phish")
    assert not billing.redirect_url_allowed("javascript:alert(1)")
    assert not billing.redirect_url_allowed("/app/billing")
    assert not billing.redirect_url_allowed(
        "https://totalrewardsaccelerator.com.evil.example/app/billing",
        "https://totalrewardsaccelerator.com",
    )


def test_setup_script_reuses_products_and_prices_by_metadata() -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "setup-stripe-products.py"
    spec = importlib.util.spec_from_file_location("setup_stripe_products", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    product = {"id": "prod_cleaner", "active": True, "metadata": {"tra_product": "cleaner"}}
    price = {
        "id": "price_cleaner",
        "active": True,
        "currency": "usd",
        "unit_amount": 12900,
        "recurring": {"interval": "month"},
        "metadata": {"tra_product": "cleaner"},
        "product": "prod_cleaner",
    }
    fake_stripe = SimpleNamespace(
        Product=SimpleNamespace(
            list=lambda **kwargs: {"data": [product]},
            create=MagicMock(),
        ),
        Price=SimpleNamespace(
            list=lambda **kwargs: {"data": [price]},
            create=MagicMock(),
        ),
    )
    with patch.object(module, "stripe", fake_stripe):
        found_product = module.find_product("cleaner")
        found_price = module.find_price("prod_cleaner", "cleaner", 12900)
        ensured = module.ensure_product_and_price(module.PRODUCTS[0])
    assert found_product["id"] == "prod_cleaner"
    assert found_price["id"] == "price_cleaner"
    assert ensured[2] is False and ensured[3] is False
    fake_stripe.Product.create.assert_not_called()
    fake_stripe.Price.create.assert_not_called()
