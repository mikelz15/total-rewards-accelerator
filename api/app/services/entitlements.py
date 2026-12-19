"""Plan entitlements and role × module matrix."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set

MODULES = ("cleaner", "equity", "tracker", "closer", "job_match")

# Public demo stays at 10 rows. Paid plans and trial have no practical cap.
PAID_MAX_ROWS = 10_000_000
TRIAL_MAX_ROWS = 10_000_000
PAID_PLANS = frozenset({"starter", "suite", "pilot"})

ALL_MODULES: Set[str] = set(MODULES)

# Values allowed by organizations.plan / organizations_plan_check.
# Keep in sync with migration 013 and session.allow_trial_plan().
ORG_PLAN_CHECK = (
    "demo",
    "pilot",
    "starter",
    "suite",
    "trial",
    "cleaner",
    "equity",
    "tracker",
    "closer",
    "cleaner_equity",
    "ta_pack",
    "none",
    "suspended",
)

# Org commercial access by plan code
PLAN_MODULES: Dict[str, Set[str]] = {
    "trial": set(ALL_MODULES),
    "demo": set(ALL_MODULES),
    "pilot": set(ALL_MODULES),
    "starter": set(ALL_MODULES),
    "suite": set(ALL_MODULES),
    "cleaner": {"cleaner"},
    "equity": {"equity"},
    "tracker": {"tracker"},
    "closer": {"closer"},
    "cleaner_equity": {"cleaner", "equity"},
    "ta_pack": {"tracker", "closer"},
    "none": set(),
    "suspended": set(),
}

# What each seat role may use (intersected with plan entitlements).
# job_match is included for a Rewards seat that already has Cleaner or Equity.
# It is not a Talent door, an HRBP door, or an Executive door, and it is not
# its own invoice.
# hrbp places one person and can read the group file. executive is a read of
# every module except Job Match. Neither seat manages the team or the bill.
ROLE_MODULES: Dict[str, Set[str]] = {
    "owner": set(ALL_MODULES),
    "admin": set(ALL_MODULES),
    "member": set(ALL_MODULES),  # Comp analyst
    "ta": {"tracker", "closer"},
    "hrbp": {"closer", "equity"},
    "executive": set(ALL_MODULES) - {"job_match"},
    "viewer": set(ALL_MODULES),  # read paths; write checks use can_write
}

WRITE_ROLES = {"owner", "admin", "member", "ta", "hrbp"}
BILLING_ROLES = {"owner"}
TEAM_ADMIN_ROLES = {"owner", "admin"}


def normalize_plan(plan: Optional[str]) -> str:
    p = (plan or "trial").strip().lower()
    return p if p in PLAN_MODULES else "trial"


def normalize_role(role: Optional[str]) -> str:
    r = (role or "member").strip().lower()
    return r if r in ROLE_MODULES else "member"


def modules_for_plan(plan: Optional[str], override: Optional[Iterable[str]] = None) -> Set[str]:
    if override is not None:
        return {m for m in override if m in ALL_MODULES}
    return set(PLAN_MODULES.get(normalize_plan(plan), set()))


def modules_for_role(role: Optional[str]) -> Set[str]:
    return set(ROLE_MODULES.get(normalize_role(role), set()))


def effective_modules(
    plan: Optional[str],
    role: Optional[str],
    *,
    suspended: bool = False,
    entitlement_override: Optional[Iterable[str]] = None,
) -> Set[str]:
    if suspended:
        return set()
    mods = modules_for_plan(plan, entitlement_override) & modules_for_role(role)
    role_name = normalize_role(role)
    # A Rewards seat includes Job Match on a full plan, and on Cleaner or Equity.
    # A stored override that names only the invoice must not drop it.
    # Talent, HRBP, and Executive stay off this module.
    rewards = role_name in {"owner", "admin", "member", "viewer"}
    full_plan = normalize_plan(plan) in {"trial", "demo", "pilot", "starter", "suite"}
    if rewards and (full_plan or ({"cleaner", "equity"} & mods)):
        mods.add("job_match")
    return mods


def can_access_module(
    module: str,
    plan: Optional[str],
    role: Optional[str],
    *,
    suspended: bool = False,
    entitlement_override: Optional[Iterable[str]] = None,
) -> bool:
    return module in effective_modules(
        plan, role, suspended=suspended, entitlement_override=entitlement_override
    )


def can_write(role: Optional[str]) -> bool:
    return normalize_role(role) in WRITE_ROLES


def can_manage_billing(role: Optional[str]) -> bool:
    return normalize_role(role) in BILLING_ROLES


def owner_may_add_license(plan: Optional[str]) -> bool:
    """Checkout opens a license only while the workspace has none.

    Trial, demo, and an empty plan can take the first one. A plan that is
    already set, including one the platform granted, does not take another
    from the owner. Unknown plan names stay closed.
    """
    p = (plan or "trial").strip().lower()
    return p in {"", "trial", "demo", "none"}


def can_manage_team(role: Optional[str]) -> bool:
    return normalize_role(role) in TEAM_ADMIN_ROLES


def permission_payload(
    plan: Optional[str],
    role: Optional[str],
    *,
    suspended: bool = False,
    entitlement_override: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    plan_mods = sorted(modules_for_plan(plan, entitlement_override if not suspended else []))
    role_mods = sorted(modules_for_role(role))
    effective = sorted(
        effective_modules(
            plan, role, suspended=suspended, entitlement_override=entitlement_override
        )
    )
    return {
        "plan": normalize_plan(plan),
        "role": normalize_role(role),
        "suspended": bool(suspended),
        "plan_modules": plan_mods,
        "role_modules": role_mods,
        "modules": effective,
        "can_write": can_write(role) and not suspended,
        "can_manage_billing": can_manage_billing(role) and not suspended,
        "can_manage_team": can_manage_team(role) and not suspended,
        "module_access": {m: m in effective for m in MODULES},
    }


def catalog() -> List[Dict[str, Any]]:
    """Fixed prices — must stay aligned with Stripe Price objects + /pricing page."""
    return [
        {
            "id": "cleaner",
            "name": "Cleaner",
            "price_label": "$129/mo",
            "price_usd": 129,
            "stripe_price_env": "STRIPE_PRICE_CLEANER",
        },
        {
            "id": "equity",
            "name": "Equity + Merit",
            "price_label": "$249/mo",
            "price_usd": 249,
            "stripe_price_env": "STRIPE_PRICE_EQUITY",
        },
        {
            "id": "tracker",
            "name": "Candidate Tracker",
            "price_label": "$129/mo",
            "price_usd": 129,
            "stripe_price_env": "STRIPE_PRICE_TRACKER",
        },
        {
            "id": "closer",
            "name": "Closer",
            "price_label": "$199/mo",
            "price_usd": 199,
            "stripe_price_env": "STRIPE_PRICE_CLOSER",
        },
        {
            "id": "suite",
            "name": "Full suite",
            "price_label": "$499/mo",
            "price_usd": 499,
            "stripe_price_env": "STRIPE_PRICE_SUITE",
            "modules": sorted(ALL_MODULES),
        },
    ]
