#!/usr/bin/env python3
"""
Create or reuse TRA Stripe products + monthly prices, write api/.env.stripe (gitignored).

Re-running this script looks up existing products and prices by metadata
`tra_product` and does not create duplicates.

Usage:
  export STRIPE_SECRET_KEY=sk_test_...   # or sk_live_...
  python3 scripts/setup-stripe-products.py

Then merge .env.stripe into Render env (and local api/.env).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

try:
    import stripe
except ImportError:
    print("Install stripe: python3 -m pip install stripe")
    sys.exit(1)

# Mid-range of published pricing bands (USD / month)
PRODUCTS = [
    {
        "key": "cleaner",
        "name": "TRA Cleaner",
        "description": "Market Data Cleaner — HRIS import, Placement Engine",
        "unit_amount": 12900,  # $129
        "env": "STRIPE_PRICE_CLEANER",
    },
    {
        "key": "equity",
        "name": "TRA Equity + Merit",
        "description": "Dual-lens equity, flight risk, merit pool, and Cycle Lock",
        "unit_amount": 24900,  # $249
        "env": "STRIPE_PRICE_EQUITY",
    },
    {
        "key": "tracker",
        "name": "TRA Candidate Tracker",
        "description": "Recruiting pipeline and offer packages",
        "unit_amount": 12900,
        "env": "STRIPE_PRICE_TRACKER",
    },
    {
        "key": "closer",
        "name": "TRA Closer",
        "description": "Four-year total wealth projection + PDF",
        "unit_amount": 19900,
        "env": "STRIPE_PRICE_CLOSER",
    },
    {
        "key": "suite",
        "name": "TRA Full Suite",
        "description": "Cleaner, Equity + Merit with Cycle Lock, Tracker, Closer",
        "unit_amount": 49900,  # $499
        "env": "STRIPE_PRICE_SUITE",
    },
]


def _meta(obj: Any) -> Dict[str, Any]:
    raw = obj.get("metadata") if isinstance(obj, dict) else getattr(obj, "metadata", None)
    return dict(raw or {})


def _iter_list(list_fn, **kwargs) -> Iterable[Any]:
    listing = list_fn(limit=100, **kwargs)
    pager = getattr(listing, "auto_paging_iter", None)
    if callable(pager):
        yield from pager()
        return
    data = listing.get("data") if isinstance(listing, dict) else getattr(listing, "data", listing)
    yield from data or []


def find_product(key: str) -> Optional[Any]:
    """Return an existing product tagged with tra_product=<key>, preferring active ones."""
    matched = []
    for product in _iter_list(stripe.Product.list):
        if _meta(product).get("tra_product") == key:
            matched.append(product)
    if not matched:
        return None
    active = [p for p in matched if (p.get("active") if isinstance(p, dict) else getattr(p, "active", True))]
    return (active or matched)[0]


def find_price(product_id: str, key: str, unit_amount: int) -> Optional[Any]:
    """Return an existing monthly USD price for this product and amount."""
    matched = []
    for price in _iter_list(stripe.Price.list, product=product_id):
        recurring = price.get("recurring") if isinstance(price, dict) else getattr(price, "recurring", None)
        recurring = recurring or {}
        interval = recurring.get("interval") if isinstance(recurring, dict) else getattr(recurring, "interval", None)
        currency = price.get("currency") if isinstance(price, dict) else getattr(price, "currency", None)
        amount = price.get("unit_amount") if isinstance(price, dict) else getattr(price, "unit_amount", None)
        meta_key = _meta(price).get("tra_product")
        if currency != "usd" or interval != "month" or amount != unit_amount:
            continue
        if meta_key and meta_key != key:
            continue
        matched.append(price)
    if not matched:
        return None
    active = [p for p in matched if (p.get("active") if isinstance(p, dict) else getattr(p, "active", True))]
    preferred = [
        p
        for p in (active or matched)
        if _meta(p).get("tra_product") == key
    ]
    return (preferred or active or matched)[0]


def ensure_product_and_price(spec: Dict[str, Any]) -> tuple[Any, Any, bool, bool]:
    created_product = False
    created_price = False
    product = find_product(spec["key"])
    if product is None:
        product = stripe.Product.create(
            name=spec["name"],
            description=spec["description"],
            metadata={"tra_product": spec["key"]},
        )
        created_product = True
    product_id = product["id"] if isinstance(product, dict) else product.id
    price = find_price(product_id, spec["key"], spec["unit_amount"])
    if price is None:
        price = stripe.Price.create(
            product=product_id,
            unit_amount=spec["unit_amount"],
            currency="usd",
            recurring={"interval": "month"},
            metadata={"tra_product": spec["key"]},
        )
        created_price = True
    return product, price, created_product, created_price


def main() -> None:
    key = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not key:
        print("Set STRIPE_SECRET_KEY first (test or live secret key).")
        sys.exit(1)
    stripe.api_key = key
    mode = "LIVE" if key.startswith("sk_live") else "TEST"
    print(f"Ensuring products in Stripe ({mode})…")

    lines = [
        f"# Generated by setup-stripe-products.py ({mode})",
        f"STRIPE_SECRET_KEY={key}",
        "PUBLIC_WEB_URL=https://totalrewardsaccelerator.com",
        "# After Dashboard → Developers → Webhooks → add endpoint:",
        "#   https://tra-api-starter.onrender.com/api/v1/billing/webhook",
        "# events: checkout.session.completed, customer.subscription.updated,",
        "#         customer.subscription.deleted, customer.subscription.paused",
        "# STRIPE_WEBHOOK_SECRET=whsec_...",
        "",
    ]

    for spec in PRODUCTS:
        product, price, created_product, created_price = ensure_product_and_price(spec)
        product_id = product["id"] if isinstance(product, dict) else product.id
        price_id = price["id"] if isinstance(price, dict) else price.id
        dollars = spec["unit_amount"] / 100
        product_note = "created" if created_product else "reused"
        price_note = "created" if created_price else "reused"
        print(
            f"  {spec['key']}: product={product_id} ({product_note}) "
            f"price={price_id} ({price_note}) (${dollars:.0f}/mo)"
        )
        lines.append(f"{spec['env']}={price_id}")

    root = Path(__file__).resolve().parents[1]
    out = root / "api" / ".env.stripe"
    out.write_text("\n".join(lines) + "\n")
    out.chmod(0o600)

    desktop = Path.home() / "Desktop" / "TRA_Stripe_Setup"
    desktop.mkdir(exist_ok=True)
    desk_out = desktop / "stripe-env-for-render.txt"
    desk_out.write_text(
        out.read_text()
        + "\n\n# Also set on Render tra-api-starter Environment, then Manual Deploy.\n"
        + "# SYSTEM_ADMIN_EMAILS=mikez.lopez15@gmail.com\n"
    )
    desk_out.chmod(0o600)
    print(f"\nWrote {out}")
    print(f"Wrote {desk_out}")
    print("\nNext:")
    print("  1) Create webhook in Stripe Dashboard (URL in file comments)")
    print("  2) Paste STRIPE_WEBHOOK_SECRET into the file")
    print("  3) Add all keys to Render tra-api-starter → Environment → Deploy")
    print("  4) Re-running this script reuses products/prices tagged tra_product")


if __name__ == "__main__":
    main()
