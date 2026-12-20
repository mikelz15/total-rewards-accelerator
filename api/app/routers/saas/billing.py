"""Stripe billing (optional) + plan catalog."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.auth.deps import CurrentUser, ensure_user_org, get_current_user
from app.db.models import Organization, StripeEvent, Subscription
from app.db.session import allow_trial_plan, bind_rls, ensure_stripe_events, get_session
from app.services.access import perms_for, require_billing_admin
from app.services.entitlements import catalog, owner_may_add_license

router = APIRouter(prefix="/api/v1/billing", tags=["saas-billing"])

_LOCAL_REDIRECT_HOSTS = frozenset({"localhost", "127.0.0.1"})
_DEFAULT_PUBLIC_WEB_URL = "https://totalrewardsaccelerator.com"


class CheckoutBody(BaseModel):
    product: str  # cleaner | equity | tracker | closer | suite
    success_url: Optional[str] = None
    cancel_url: Optional[str] = None


def _stripe():
    key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not key:
        return None
    try:
        import stripe  # type: ignore

        stripe.api_key = key
        return stripe
    except ImportError:
        return None


def _price_id(product: str) -> Optional[str]:
    env_map = {
        "cleaner": "STRIPE_PRICE_CLEANER",
        "equity": "STRIPE_PRICE_EQUITY",
        "tracker": "STRIPE_PRICE_TRACKER",
        "closer": "STRIPE_PRICE_CLOSER",
        "suite": "STRIPE_PRICE_SUITE",
    }
    env = env_map.get(product)
    if not env:
        return None
    return os.environ.get(env, "").strip() or None


def _plan_for_product(product: str) -> str:
    return {
        "cleaner": "cleaner",
        "equity": "equity",
        "tracker": "tracker",
        "closer": "closer",
        "suite": "suite",
    }.get(product, "trial")


def _trial_days() -> int:
    """Launch promo: first N days free (card required). Set STRIPE_TRIAL_DAYS=0 to disable."""
    raw = os.environ.get("STRIPE_TRIAL_DAYS", "30").strip()
    try:
        days = int(raw)
    except ValueError:
        days = 30
    return max(0, min(days, 90))


def _public_web_url() -> str:
    return os.environ.get("PUBLIC_WEB_URL", _DEFAULT_PUBLIC_WEB_URL).rstrip("/")


def _origin_key(parsed) -> tuple[str, str, Optional[int]]:
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port is None:
        if scheme == "https":
            port = 443
        elif scheme == "http":
            port = 80
    return scheme, host, port


def redirect_url_allowed(url: Optional[str], public_web_url: Optional[str] = None) -> bool:
    """Accept checkout redirects only on PUBLIC_WEB_URL, or localhost for local dev."""
    if not url or not isinstance(url, str):
        return False
    raw = url.strip()
    if not raw:
        return False
    try:
        parsed = urlparse(raw)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if host in _LOCAL_REDIRECT_HOSTS:
        return True
    site = (public_web_url or _public_web_url()).rstrip("/")
    allowed = urlparse(site if "://" in site else f"https://{site}")
    if not allowed.hostname:
        return False
    return _origin_key(parsed) == _origin_key(allowed)


def _require_allowed_redirect(url: str, field: str) -> str:
    if not redirect_url_allowed(url):
        raise HTTPException(
            status_code=400,
            detail=(
                f"{field} must be on the configured PUBLIC_WEB_URL origin "
                "(or localhost / 127.0.0.1 for local development)."
            ),
        )
    return url


def _had_stripe_subscription(sub: Optional[Subscription]) -> bool:
    """True once Stripe has created a subscription for this org, including canceled ones."""
    return bool(sub and (sub.stripe_subscription_id or "").strip())


def _event_mapping(event: Any) -> Dict[str, Any]:
    if isinstance(event, dict):
        return event
    to_dict = getattr(event, "to_dict", None)
    if callable(to_dict):
        data = to_dict()
        if isinstance(data, dict):
            return data
    return {
        "id": event["id"],
        "type": event["type"],
        "data": event["data"],
    }


@router.get("/catalog")
def billing_catalog() -> Dict[str, Any]:
    trial_days = _trial_days()
    items = []
    for c in catalog():
        items.append(
            {
                **{k: v for k, v in c.items() if k != "stripe_price_env"},
                "stripe_configured": bool(_price_id(c["id"])),
                "checkout_ready": bool(_stripe() and _price_id(c["id"])),
                "trial_days": trial_days,
            }
        )
    promo = None
    if trial_days > 0:
        promo = {
            "enabled": True,
            "trial_days": trial_days,
            "label": f"First {trial_days} days free",
            "detail": (
                f"Card required. You won’t be charged until the {trial_days}-day trial ends. "
                "Cancel anytime from Billing → Manage payment method."
            ),
        }
    return {
        "products": items,
        "stripe_enabled": bool(_stripe()),
        "trial_days": trial_days,
        "promo": promo,
        "note": (
            "When Stripe is not configured, org owners can still use trial/pilot plans; "
            "platform admin can grant paid plans manually."
        ),
    }


@router.get("/status")
def billing_status(user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    with get_session() as session:
        ctx = ensure_user_org(session, user)
        sub = session.scalar(select(Subscription).where(Subscription.org_id == ctx.org.id))
        perms = perms_for(ctx.org, ctx.membership.role)
        return {
            "plan": ctx.org.plan,
            "suspended": bool(getattr(ctx.org, "suspended", False)),
            "permissions": perms,
            "subscription": (
                {
                    "status": sub.status,
                    "stripe_customer_id": sub.stripe_customer_id,
                    "stripe_subscription_id": sub.stripe_subscription_id,
                    "modules": sub.modules_json or [],
                }
                if sub
                else None
            ),
            "stripe_enabled": bool(_stripe()),
            "can_manage_billing": perms["can_manage_billing"],
        }


@router.post("/checkout")
def create_checkout(body: CheckoutBody, user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    stripe = _stripe()
    price = _price_id(body.product)
    if not stripe or not price:
        raise HTTPException(
            status_code=503,
            detail=(
                "Stripe checkout is not configured. Set STRIPE_SECRET_KEY and "
                f"price env for “{body.product}”, or ask platform admin to grant a plan."
            ),
        )
    site = _public_web_url()
    success = _require_allowed_redirect(
        body.success_url or f"{site}/app/billing?checkout=success",
        "success_url",
    )
    cancel = _require_allowed_redirect(
        body.cancel_url or f"{site}/app/billing?checkout=cancel",
        "cancel_url",
    )
    with get_session() as session:
        ctx = ensure_user_org(session, user)
        require_billing_admin(ctx.membership.role)
        if not owner_may_add_license(ctx.org.plan):
            raise HTTPException(
                status_code=409,
                detail="This workspace already has a plan. Another license is not added from here.",
            )
        sub = session.scalar(select(Subscription).where(Subscription.org_id == ctx.org.id))
        customer_id = sub.stripe_customer_id if sub else None
        if not customer_id:
            customer = stripe.Customer.create(
                email=user.email,
                metadata={"org_id": str(ctx.org.id), "org_slug": ctx.org.slug},
            )
            customer_id = customer["id"]
            if not sub:
                sub = Subscription(org_id=ctx.org.id, status="checkout")
                session.add(sub)
            sub.stripe_customer_id = customer_id
            session.flush()

        configured_trial_days = _trial_days()
        # A workspace that already completed Stripe Checkout does not get a second free trial.
        offer_trial = configured_trial_days > 0 and not _had_stripe_subscription(sub)
        trial_days = configured_trial_days if offer_trial else 0
        sub_data: Dict[str, Any] = {
            "metadata": {
                "org_id": str(ctx.org.id),
                "product": body.product,
                "plan": _plan_for_product(body.product),
            }
        }
        if offer_trial:
            sub_data["trial_period_days"] = trial_days
        session_obj = stripe.checkout.Session.create(
            mode="subscription",
            customer=customer_id,
            line_items=[{"price": price, "quantity": 1}],
            success_url=success,
            cancel_url=cancel,
            metadata={
                "org_id": str(ctx.org.id),
                "product": body.product,
                "plan": _plan_for_product(body.product),
                "trial_days": str(trial_days),
            },
            subscription_data=sub_data,
            allow_promotion_codes=True,
        )
        return {
            "url": session_obj["url"],
            "session_id": session_obj["id"],
            "trial_days": trial_days,
        }


@router.post("/portal")
def customer_portal(user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    stripe = _stripe()
    if not stripe:
        raise HTTPException(status_code=503, detail="Stripe is not configured.")
    with get_session() as session:
        ctx = ensure_user_org(session, user)
        require_billing_admin(ctx.membership.role)
        sub = session.scalar(select(Subscription).where(Subscription.org_id == ctx.org.id))
        if not sub or not sub.stripe_customer_id:
            raise HTTPException(status_code=400, detail="No Stripe customer for this org yet.")
        site = _public_web_url()
        # Full Customer Portal: cancel, update payment method, and manage the subscription.
        portal = stripe.billing_portal.Session.create(
            customer=sub.stripe_customer_id,
            return_url=f"{site}/app/billing",
        )
        return {"url": portal["url"]}


def _apply_checkout_completed(session, data: Dict[str, Any]) -> None:
    org_id = (data.get("metadata") or {}).get("org_id")
    plan = (data.get("metadata") or {}).get("plan") or "suite"
    product = (data.get("metadata") or {}).get("product")
    if not org_id:
        return
    from uuid import UUID

    org = session.get(Organization, UUID(org_id))
    if not org:
        return
    org.plan = plan
    org.access_until = None
    sub = session.scalar(select(Subscription).where(Subscription.org_id == org.id))
    if not sub:
        sub = Subscription(org_id=org.id)
        session.add(sub)
    trial_meta = (data.get("metadata") or {}).get("trial_days")
    try:
        trial_n = int(trial_meta) if trial_meta is not None else _trial_days()
    except ValueError:
        trial_n = _trial_days()
    sub.status = "trialing" if trial_n > 0 else "active"
    sub.stripe_customer_id = data.get("customer") or sub.stripe_customer_id
    sub.stripe_subscription_id = data.get("subscription") or sub.stripe_subscription_id
    if product == "suite":
        sub.modules_json = ["cleaner", "equity", "tracker", "closer"]
        org.entitlements_json = None
        org.plan = "suite"
    elif product:
        sub.modules_json = [product]
        org.entitlements_json = [product]
        org.plan = product


def _downgrade_canceled_org(session, sub: Subscription) -> None:
    sub_org = session.get(Organization, sub.org_id)
    if sub_org:
        sub_org.plan = "trial"
        sub_org.access_until = datetime.now(timezone.utc)
        sub_org.entitlements_json = None


def _apply_subscription_ended(session, data: Dict[str, Any], etype: str) -> None:
    sub_id = data.get("id")
    sub = session.scalar(select(Subscription).where(Subscription.stripe_subscription_id == sub_id))
    if not sub:
        return
    sub.status = "canceled" if "deleted" in etype else "paused"
    _downgrade_canceled_org(session, sub)


def _apply_subscription_updated(session, data: Dict[str, Any]) -> None:
    sub_id = data.get("id")
    status = data.get("status") or "active"
    sub = session.scalar(select(Subscription).where(Subscription.stripe_subscription_id == sub_id))
    if not sub:
        return
    sub.status = status
    meta = data.get("metadata") or {}
    plan = meta.get("plan")
    product = meta.get("product")
    if plan or product:
        org = session.get(Organization, sub.org_id)
        if org and status in ("active", "trialing"):
            org.access_until = None
            if plan:
                org.plan = plan
            if product == "suite":
                org.entitlements_json = None
                sub.modules_json = ["cleaner", "equity", "tracker", "closer"]
                org.plan = "suite"
            elif product:
                org.plan = product
                org.entitlements_json = [product]
                sub.modules_json = [product]
    if status in ("canceled", "unpaid", "incomplete_expired"):
        _downgrade_canceled_org(session, sub)


@router.post("/webhook")
async def stripe_webhook(request: Request) -> Dict[str, Any]:
    stripe = _stripe()
    secret = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
    if not stripe or not secret:
        raise HTTPException(status_code=503, detail="Stripe webhook not configured")
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")
    try:
        event = stripe.Webhook.construct_event(payload, sig, secret)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Webhook error: {exc}") from exc

    mapped = _event_mapping(event)
    etype = mapped["type"]
    data = mapped["data"]["object"]
    event_id = str(mapped.get("id") or "")

    with get_session() as session:
        # Signature already verified. Platform scope so the webhook can update any org.
        bind_rls(session, platform_admin=True)
        allow_trial_plan(session)
        ensure_stripe_events(session)
        if event_id:
            existing = session.get(StripeEvent, event_id)
            if existing:
                return {"received": True, "duplicate": True}
            session.add(StripeEvent(event_id=event_id, event_type=etype))
            session.flush()
        if etype == "checkout.session.completed":
            _apply_checkout_completed(session, data)
        elif etype in (
            "customer.subscription.deleted",
            "customer.subscription.paused",
        ):
            _apply_subscription_ended(session, data, etype)
        elif etype == "customer.subscription.updated":
            _apply_subscription_updated(session, data)
    return {"received": True}
