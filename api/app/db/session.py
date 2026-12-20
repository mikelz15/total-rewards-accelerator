"""SQLAlchemy engine / sessions. SaaS is optional until DATABASE_URL is set."""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None
_composite_applied = False
_trial_plan_ready = False
_seat_roles_ready = False
_stripe_events_ready = False
SEAT_ROLES = ("owner", "admin", "member", "ta", "hrbp", "executive", "viewer")
_composite_meta: dict = {
    "tra_saas_json_present": False,
    "tra_saas_json_parse_ok": False,
    "tra_saas_json_keys": [],
    "tra_stripe_json_present": False,
    "tra_stripe_json_parse_ok": False,
    "tra_stripe_json_keys": [],
}


def _merge_json_env(var_name: str, *, override: bool = False) -> tuple[bool, bool, list]:
    """Load JSON object from env var into os.environ. Returns (present, parse_ok, keys)."""
    raw = os.environ.get(var_name, "").strip()
    if not raw:
        return False, False, []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return True, False, []
    if not isinstance(data, dict):
        return True, False, []
    keys: list = []
    for key, value in data.items():
        if not key or value is None:
            continue
        k = str(key).strip()
        v = str(value).strip()
        if not k or not v:
            continue
        keys.append(k)
        if override or k not in os.environ or not str(os.environ.get(k, "")).strip():
            os.environ[k] = v
    return True, True, sorted(keys)


def apply_composite_saas_env() -> None:
    """
    Optional JSON bootstrap for hosts that drop individual dashboard secrets.

    TRA_SAAS_JSON — DB + Supabase (+ optional Stripe)
    TRA_STRIPE_JSON — Stripe-only (recommended if TRA_SAAS_JSON is already large)
    """
    global _composite_applied, _composite_meta
    if _composite_applied:
        return
    _composite_applied = True
    p1, ok1, k1 = _merge_json_env("TRA_SAAS_JSON", override=False)
    p2, ok2, k2 = _merge_json_env("TRA_STRIPE_JSON", override=True)
    _composite_meta = {
        "tra_saas_json_present": p1,
        "tra_saas_json_parse_ok": ok1,
        "tra_saas_json_keys": k1,
        "tra_stripe_json_present": p2,
        "tra_stripe_json_parse_ok": ok2,
        "tra_stripe_json_keys": k2,
    }


def saas_config_status() -> dict:
    """Booleans only — never expose secret values (for /health diagnostics)."""
    apply_composite_saas_env()
    secret = os.environ.get("SUPABASE_JWT_SECRET", "").strip()
    anon = (
        os.environ.get("SUPABASE_ANON_KEY", "").strip()
        or os.environ.get("NEXT_PUBLIC_SUPABASE_ANON_KEY", "").strip()
    )
    has_real_secret = bool(secret) and not secret.startswith("eyJ")
    has_db = bool(os.environ.get("DATABASE_URL", "").strip())
    has_url = bool(os.environ.get("SUPABASE_URL", "").strip())
    has_anon = bool(anon)
    # Key names only (helps catch typos / wrong service) — never values
    related_keys = sorted(
        k
        for k in os.environ
        if k.upper().startswith(
            ("DATABASE", "SUPABASE", "CORS", "DEMO", "TRA_SAAS", "STRIPE", "PUBLIC_WEB", "SYSTEM_ADMIN", "RENDER_", "PYTHON")
        )
    )
    return {
        "has_database_url": has_db,
        "has_supabase_url": has_url,
        "has_supabase_anon_key": has_anon,
        "has_jwt_secret": has_real_secret,
        "has_tra_saas_json": bool(os.environ.get("TRA_SAAS_JSON", "").strip()),
        "has_tra_stripe_json": bool(os.environ.get("TRA_STRIPE_JSON", "").strip()),
        "composite": dict(_composite_meta),
        "ready": has_db and (has_real_secret or (has_url and has_anon)),
        "related_env_keys": related_keys,
    }


def saas_enabled() -> bool:
    """True when DB + (JWT secret or Supabase URL for Auth API) are configured."""
    return bool(saas_config_status()["ready"])


def use_ipv4_pooler(url: str) -> str:
    """Direct db.<ref>.supabase.co is IPv6-only. Render cannot open that route.

    The shared pooler in us-east-2 has IPv4. This project's database answered
    from 2600:1f16::/36, which is that region. The password stays in the URL.
    """
    match = re.match(
        r"(?P<scheme>postgres(?:ql)?(?:\+\w+)?://)"
        r"postgres"
        r"(?P<secret>:[^@]+@)"
        r"db\.(?P<ref>[a-z0-9]+)\.supabase\.co"
        r"(?::\d+)?"
        r"(?P<rest>/.*)?$",
        url,
    )
    if not match:
        return url
    rest = match.group("rest") or "/postgres"
    if "sslmode=" not in rest:
        rest += ("&" if "?" in rest else "?") + "sslmode=require"
    return (
        f"{match.group('scheme')}postgres.{match.group('ref')}"
        f"{match.group('secret')}aws-0-us-east-2.pooler.supabase.com:5432{rest}"
    )


def allow_trial_plan(session: Session) -> None:
    """Widen organizations_plan_check so Stripe and admin plan codes can be stored.

    001/004 allowed demo, pilot, starter, suite, and trial. Checkout writes
    single-module plans (cleaner, equity, tracker, closer) and admin can grant
    pack plans (cleaner_equity, ta_pack). First login and the Stripe webhook
    apply this so a database that has not run migration 013 still catches up.
    """
    global _trial_plan_ready
    if _trial_plan_ready:
        return
    from sqlalchemy import text

    from app.services.entitlements import ORG_PLAN_CHECK

    definition = session.execute(
        text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'organizations_plan_check'"
        )
    ).scalar()
    if definition and all(plan in definition for plan in ORG_PLAN_CHECK):
        _trial_plan_ready = True
        return
    allowed = ", ".join(f"'{plan}'" for plan in ORG_PLAN_CHECK)
    session.execute(text("ALTER TABLE organizations DROP CONSTRAINT IF EXISTS organizations_plan_check"))
    session.execute(
        text(
            "ALTER TABLE organizations ADD CONSTRAINT organizations_plan_check "
            f"CHECK (plan IN ({allowed}))"
        )
    )
    _trial_plan_ready = True


def ensure_stripe_events(session: Session) -> None:
    """Create stripe_events if migration 013 has not been applied yet."""
    global _stripe_events_ready
    if _stripe_events_ready:
        return
    from sqlalchemy import text

    session.execute(
        text(
            "CREATE TABLE IF NOT EXISTS stripe_events ("
            "event_id TEXT PRIMARY KEY, "
            "event_type TEXT NOT NULL, "
            "processed_at TIMESTAMPTZ NOT NULL DEFAULT now()"
            ")"
        )
    )
    tra_app = session.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tra_app')")
    ).scalar()
    if tra_app:
        session.execute(
            text("GRANT SELECT, INSERT, UPDATE, DELETE ON stripe_events TO tra_app")
        )
    _stripe_events_ready = True


def allow_seat_roles(session: Session) -> None:
    """001 only allowed owner, admin, member, and viewer. ta, hrbp, and executive are seats."""
    global _seat_roles_ready
    if _seat_roles_ready:
        return
    from sqlalchemy import text

    rows = session.execute(
        text(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid = 'memberships'::regclass AND contype = 'c' "
            "AND pg_get_constraintdef(oid) ILIKE '%role%'"
        )
    ).all()
    if rows and all(
        all(role in (definition or "") for role in ("ta", "hrbp", "executive"))
        for _name, definition in rows
    ):
        _seat_roles_ready = True
        return
    for name, _definition in rows:
        if name and str(name).replace("_", "").isalnum():
            session.execute(text(f"ALTER TABLE memberships DROP CONSTRAINT {name}"))
    allowed = ", ".join(f"'{role}'" for role in SEAT_ROLES)
    session.execute(
        text(
            "ALTER TABLE memberships ADD CONSTRAINT memberships_role_check "
            f"CHECK (role IN ({allowed}))"
        )
    )
    _seat_roles_ready = True


def connect_args_for(url: str) -> dict:
    """psycopg prepared statements break on the Supabase transaction pooler."""
    lowered = url.lower()
    if "pooler.supabase.com" in lowered or ":6543" in lowered or "pgbouncer=true" in lowered:
        return {"prepare_threshold": None}
    return {}


def get_engine() -> Engine:
    global _engine, _SessionLocal
    url = use_ipv4_pooler(os.environ.get("DATABASE_URL", "").strip())
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    # Supabase pooler sometimes needs this; sync driver for simplicity in Phase 1
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://") and "+psycopg" not in url and "+asyncpg" not in url:
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    if _engine is None:
        _engine = create_engine(
            url,
            pool_pre_ping=True,
            pool_size=3,
            max_overflow=5,
            connect_args=connect_args_for(url),
        )
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)
    return _engine


def bind_rls(
    session: Session,
    *,
    user_id: Optional[str] = None,
    org_id: Optional[str] = None,
    platform_admin: bool = False,
    invite_token: str = "",
) -> None:
    """Apply tenant RLS for this transaction.

    Call it. Do not enter it. A contextmanager decorator here used to return
    a generator and skip the body, so signed-in routes never set the tenant.

    No-op until migration 003 has created role tra_app. After that, the
    transaction runs as tra_app when this connection is allowed to. If it is
    not, the savepoint rolls back and the connecting role continues.
    The Stripe webhook passes platform_admin=True after signature verification.
    """
    from sqlalchemy import text

    ready = session.execute(
        text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tra_app')")
    ).scalar()
    if not ready:
        return
    session.execute(text("SELECT set_config('app.user_id', :v, true)"), {"v": user_id or ""})
    session.execute(text("SELECT set_config('app.org_id', :v, true)"), {"v": org_id or ""})
    session.execute(
        text("SELECT set_config('app.platform_admin', :v, true)"),
        {"v": "on" if platform_admin else "off"},
    )
    session.execute(
        text("SELECT set_config('app.invite_token', :v, true)"),
        {"v": invite_token or ""},
    )
    nested = session.begin_nested()
    try:
        session.execute(text("SET LOCAL ROLE tra_app"))
    except Exception:
        nested.rollback()
        return
    nested.commit()


@contextmanager
def get_session() -> Generator[Session, None, None]:
    get_engine()
    assert _SessionLocal is not None
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
