"""Flight Product D — Special Fares (Phase 2, v1: demo-only, fail-closed).

ONE honest brain for Special Fares. It decides, server-side, which fare
categories a customer may see and select, whether a passenger is eligible, and
what a special fare costs — ALWAYS fail-closed: nothing is offered unless the
product is built + admin-enabled, the active supplier actually supports the
category in the current mode, the category is properly configured, and (for an
age-based category) the passenger's own reliable data satisfies the configured
rule. It never invents a discount, never infers supplier support from a generic
``ResultFareType``, and never treats demo as a real supplier confirmation.

SCOPE (approved v1): student, senior, corporate (supplier-supported only),
promotional (supplier-returned only). Armed-forces is DEFERRED and absent here.

SUPPLIER REALITY (``docs/TEKTRAVELS_INTEGRATION_STATUS.md``): TBO is dormant
(no creds / IP / booking wiring; fails closed at checkout) and its adapter
carries NO special-fare request field. So in v1 the only mode that can offer a
special fare is ``demo`` — and only a demo one, clearly labelled. Every live
(category, supplier) pair is ``unverified`` until proven on a sandbox, which
makes it unavailable (fail-closed). This module moves no money and books
nothing; the booking snapshot it writes rides the existing booking row.

CONFIG lives in ``FlightProductConfig['special_fares'].settings`` (merged over
``DEFAULT_SETTINGS``). All commercial values (ages, demo discounts) are admin
config with NO baked-in defaults: an unset value makes the category unavailable,
so no business rule is invented here.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal, ROUND_DOWN
from typing import Any, Mapping, Optional

from sqlalchemy.orm import Session

from app.services import flight_products_service as products
from app.services import flight_supplier_service as supplier

PRODUCT_CODE = "special_fares"
TERMS_VERSION = "sf-v1"

#: v1 categories (armed_forces DEFERRED — deliberately absent).
CATEGORIES: tuple[str, ...] = ("student", "senior", "corporate", "promotional")

#: How each category establishes eligibility.
#:   age_band   — min_age..max_age (student)
#:   min_age    — age >= min_age (senior)
#:   supplier   — tied to a negotiated/authorised supplier fare; no self-service rule (corporate)
#:   none       — no eligibility; only when the supplier RETURNS it (promotional)
ELIGIBILITY_KIND = {
    "student": "age_band",
    "senior": "min_age",
    "corporate": "supplier",
    "promotional": "none",
}

#: EXPLICIT supplier capability — NEVER inferred from a result's fare type.
#:   supported  — the supplier can offer this category in this mode (demo synthesises it)
#:   unsupported — the supplier cannot / we will not offer it
#:   unverified — plausibly supported but NOT proven on a sandbox → treated as unavailable
#: Demo offers student/senior/promotional (synthesised, labelled demo). Corporate
#: needs a real negotiated fare, which demo does not have → unsupported in demo.
#: Every live category is unverified (TBO adapter has no special-fare request path).
_SUPPLIER_CAPABILITY: dict[str, dict[str, str]] = {
    supplier.DEMO: {
        "student": "supported", "senior": "supported",
        "corporate": "unsupported", "promotional": "supported",
    },
    "tbo": {c: "unverified" for c in CATEGORIES},
    "duffel": {c: "unsupported" for c in CATEGORIES},
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "categories": {
        "student": {"enabled": False, "label": "Student fare",
                    "min_age": None, "max_age": None, "demo_discount_pct": None},
        "senior": {"enabled": False, "label": "Senior citizen fare",
                   "min_age": None, "demo_discount_pct": None},
        "corporate": {"enabled": False, "label": "Corporate fare"},
        "promotional": {"enabled": False, "label": "Promotional fare",
                        "demo_discount_pct": None},
    },
}


class SpecialFareError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


# ---------------------------------------------------------------------------
# Config (Stage A)
# ---------------------------------------------------------------------------
def settings(db: Session) -> dict[str, Any]:
    """Admin config merged over code defaults (per-category deep merge)."""
    cfg = products.get_config(db, PRODUCT_CODE)
    stored = dict((cfg.settings if cfg else None) or {})
    merged = {"categories": {}}
    stored_cats = dict(stored.get("categories") or {})
    for cat in CATEGORIES:
        base = dict(DEFAULT_SETTINGS["categories"][cat])
        base.update(dict(stored_cats.get(cat) or {}))
        merged["categories"][cat] = base
    # carry any other top-level keys verbatim
    for k, v in stored.items():
        if k != "categories":
            merged[k] = v
    return merged


def validate_config(settings_in: Mapping[str, Any]) -> None:
    """Server-side validation of an admin ``settings`` PATCH for special_fares.
    Fail-closed: reject unknown categories and nonsensical commercial values.
    Does NOT require a value to be set — unset simply keeps the category
    unavailable; it only refuses values that are present and invalid."""
    if not isinstance(settings_in, Mapping):
        raise SpecialFareError("invalid_config", "settings must be an object.", 400)
    cats = settings_in.get("categories")
    if cats is None:
        return
    if not isinstance(cats, Mapping):
        raise SpecialFareError("invalid_config", "settings.categories must be an object.", 400)
    for cat, conf in cats.items():
        if cat not in CATEGORIES:
            raise SpecialFareError(
                "unknown_category",
                f"Unknown special-fare category {cat!r}. Allowed: {', '.join(CATEGORIES)} "
                "(armed_forces is deferred).", 400)
        if not isinstance(conf, Mapping):
            raise SpecialFareError("invalid_config", f"categories.{cat} must be an object.", 400)
        for age_key in ("min_age", "max_age"):
            v = conf.get(age_key)
            if v is not None and (not isinstance(v, int) or v < 0 or v > 120):
                raise SpecialFareError("invalid_config", f"categories.{cat}.{age_key} must be 0..120.", 400)
        mn, mx = conf.get("min_age"), conf.get("max_age")
        if isinstance(mn, int) and isinstance(mx, int) and mx < mn:
            raise SpecialFareError("invalid_config", f"categories.{cat}.max_age < min_age.", 400)
        pct = conf.get("demo_discount_pct")
        if pct is not None:
            try:
                p = Decimal(str(pct))
            except Exception:  # noqa: BLE001
                raise SpecialFareError("invalid_config", f"categories.{cat}.demo_discount_pct invalid.", 400)
            if p < 0 or p > 100:
                raise SpecialFareError("invalid_config", f"categories.{cat}.demo_discount_pct must be 0..100.", 400)


# ---------------------------------------------------------------------------
# Supplier capability (Stage B) — explicit, never inferred
# ---------------------------------------------------------------------------
def supplier_capability(provider: Optional[str] = None) -> dict[str, str]:
    """The EXPLICIT capability table for a provider (default: the active one).
    Unknown providers report every category unsupported (fail-closed)."""
    prov = (provider or supplier.active_provider()).strip().lower()
    return dict(_SUPPLIER_CAPABILITY.get(prov, {c: "unsupported" for c in CATEGORIES}))


def _mode() -> str:
    return products.mode()


def category_status(db: Session, category: str) -> dict[str, Any]:
    """The honest status of one category in the CURRENT mode. ``available`` is
    True only when the product is built+enabled, the category is admin-enabled,
    the active supplier SUPPORTS it in this mode, and it is fully configured for
    this mode (demo needs a discount; age-based needs its age rule)."""
    if category not in CATEGORIES:
        raise SpecialFareError("unknown_category", f"Unknown category {category!r}.", 400)
    cap = products.capability(db, PRODUCT_CODE)          # product built + enabled gate
    conf = settings(db)["categories"][category]
    prov = supplier.active_provider()
    mode = _mode()
    sup = supplier_capability(prov).get(category, "unsupported")
    enabled = bool(conf.get("enabled")) and cap["available"]

    reason = None
    available = False
    if not cap["built"]:
        reason = "not_built"
    elif not cap["enabled"]:
        reason = "product_disabled"
    elif not conf.get("enabled"):
        reason = "category_disabled"
    elif sup == "unsupported":
        reason = "supplier_unsupported"
    elif sup == "unverified":
        reason = "supplier_unverified"          # plausible but unproven → unavailable
    else:  # sup == "supported"
        if mode == "demo":
            if category in ("student", "senior", "promotional"):
                if conf.get("demo_discount_pct") is None:
                    reason = "not_configured"
                elif ELIGIBILITY_KIND[category] in ("age_band", "min_age") and conf.get("min_age") is None:
                    reason = "not_configured"
                elif ELIGIBILITY_KIND[category] == "age_band" and conf.get("max_age") is None:
                    reason = "not_configured"
                else:
                    available = True
            else:
                reason = "supplier_unsupported"
        else:  # live — no live special-fare path exists yet
            reason = "live_unavailable"
    return {
        "category": category, "label": conf.get("label", category), "mode": mode,
        "supplier": prov, "supplier_capability": sup, "enabled": enabled,
        "available": available, "demo": mode == "demo" and available, "reason": reason,
    }


def available_categories(db: Session) -> list[dict[str, Any]]:
    """Only categories a customer may actually be offered right now."""
    return [s for s in (category_status(db, c) for c in CATEGORIES) if s["available"]]


def categories_overview(db: Session) -> dict[str, Any]:
    """Every category's honest status (for admin + a customer eligibility screen)."""
    cap = products.capability(db, PRODUCT_CODE)
    return {
        "product": PRODUCT_CODE, "built": cap["built"], "enabled": cap["enabled"],
        "mode": cap["mode"], "message": cap["message"],
        "categories": [category_status(db, c) for c in CATEGORIES],
    }


# ---------------------------------------------------------------------------
# Eligibility (Stage C) — per passenger, fail-closed, no documents
# ---------------------------------------------------------------------------
def _age_on(dob: Optional[dt.date], on: Optional[dt.date] = None) -> Optional[int]:
    if dob is None:
        return None
    on = on or dt.date.today()
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def _coerce_dob(value: Any) -> Optional[dt.date]:
    if value is None or isinstance(value, dt.date):
        return value
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except Exception:  # noqa: BLE001
        return None


def evaluate_eligibility(db: Session, category: str, passenger: Mapping[str, Any], *,
                         travel_date: Optional[dt.date] = None) -> dict[str, Any]:
    """Decide whether THIS passenger is eligible for THIS category. Eligibility is
    bound to the single passenger passed in — a caller evaluates each passenger
    independently, so one passenger's eligibility is never reused for another.

    Returns ``{eligible, category, reason, snapshot}``. The snapshot records only
    the rule and the verified facts (age band, age) — NEVER a raw identity-document
    number (v1 collects no document). Fail-closed on any missing data or unset rule.
    """
    status = category_status(db, category)
    if not status["available"]:
        return {"eligible": False, "category": category,
                "reason": f"category_unavailable:{status['reason']}", "snapshot": None}

    conf = settings(db)["categories"][category]
    kind = ELIGIBILITY_KIND[category]
    on = travel_date or dt.date.today()

    if kind == "none":  # promotional — no eligibility gate; supplier returns it
        return {"eligible": True, "category": category, "reason": None,
                "snapshot": {"category": category, "rule": "supplier_returned",
                             "terms_version": TERMS_VERSION, "evaluated_at": _now().isoformat()}}

    if kind == "supplier":  # corporate — only with a real supplier fare (none in demo)
        return {"eligible": False, "category": category, "reason": "corporate_requires_supplier_fare",
                "snapshot": None}

    # age-based: senior (min_age) / student (age_band)
    dob = _coerce_dob(passenger.get("date_of_birth"))
    age = _age_on(dob, on)
    if age is None:
        return {"eligible": False, "category": category, "reason": "date_of_birth_required", "snapshot": None}
    min_age = conf.get("min_age")
    max_age = conf.get("max_age")
    if kind == "min_age":
        if min_age is None:
            return {"eligible": False, "category": category, "reason": "not_configured", "snapshot": None}
        if age < int(min_age):
            return {"eligible": False, "category": category,
                    "reason": f"below_min_age:{min_age}", "snapshot": None}
    else:  # age_band
        if min_age is None or max_age is None:
            return {"eligible": False, "category": category, "reason": "not_configured", "snapshot": None}
        if age < int(min_age) or age > int(max_age):
            return {"eligible": False, "category": category,
                    "reason": f"outside_age_band:{min_age}-{max_age}", "snapshot": None}
    return {
        "eligible": True, "category": category, "reason": None,
        "snapshot": {
            "category": category, "rule": kind, "age": age,
            "min_age": min_age, "max_age": max_age,
            "terms_version": TERMS_VERSION, "evaluated_at": _now().isoformat(),
            "verified": {"age_from_dob": True},   # NO raw document number is stored
        },
    }


# ---------------------------------------------------------------------------
# Demo fare presentation (Stage D) & quote/revalidation (Stage E)
# ---------------------------------------------------------------------------
def _floor_pct(amount_minor: int, pct: Decimal) -> int:
    disc = (Decimal(amount_minor) * pct / Decimal(100)).quantize(Decimal(1), rounding=ROUND_DOWN)
    return int(disc)


def special_offer(db: Session, category: str, regular_price_minor: int, *,
                  supplier_confirmed_price_minor: Optional[int] = None) -> Optional[dict[str, Any]]:
    """The special price for a category, or ``None`` when none may be offered.

    DEMO: synthesises ``regular − regular×demo_discount_pct`` (floored) ONLY for a
    demo-supported, configured category — never an invented price. LIVE: returns
    an offer ONLY if the supplier confirmed one (``supplier_confirmed_price_minor``);
    with no live special-fare path today that stays ``None`` (fail-closed). The
    offer is clearly flagged ``demo``/``supplier_confirmed`` so no surface can
    pass a demo price off as a real supplier fare."""
    status = category_status(db, category)
    if not status["available"] or regular_price_minor is None or int(regular_price_minor) < 0:
        return None
    mode = status["mode"]
    conf = settings(db)["categories"][category]
    regular = int(regular_price_minor)
    if mode == "live":
        if supplier_confirmed_price_minor is None:
            return None
        special = min(int(supplier_confirmed_price_minor), regular)
        return {"category": category, "mode": "live", "demo": False, "supplier_confirmed": True,
                "regular_price_minor": regular, "special_price_minor": special,
                "discount_minor": max(regular - special, 0), "label": conf.get("label", category),
                "terms_version": TERMS_VERSION}
    # demo
    pct = conf.get("demo_discount_pct")
    if pct is None:
        return None
    disc = _floor_pct(regular, Decimal(str(pct)))
    special = max(regular - disc, 0)
    return {"category": category, "mode": "demo", "demo": True, "supplier_confirmed": False,
            "regular_price_minor": regular, "special_price_minor": special,
            "discount_minor": disc, "label": conf.get("label", category),
            "terms_version": TERMS_VERSION,
            "notice": "Demonstration fare — not a real supplier offer; no real payment is taken."}


def quote(db: Session, category: str, passenger: Mapping[str, Any], regular_price_minor: int, *,
          travel_date: Optional[dt.date] = None,
          supplier_confirmed_price_minor: Optional[int] = None) -> dict[str, Any]:
    """Produce a special-fare quote: re-evaluate eligibility AND derive the offer
    together. Raises ``SpecialFareError`` fail-closed when the category is
    unavailable, the passenger is ineligible, or no confirmed price exists."""
    elig = evaluate_eligibility(db, category, passenger, travel_date=travel_date)
    if not elig["eligible"]:
        raise SpecialFareError("not_eligible",
                               f"Passenger is not eligible for {category!r}: {elig['reason']}.", 409)
    offer = special_offer(db, category, regular_price_minor,
                          supplier_confirmed_price_minor=supplier_confirmed_price_minor)
    if offer is None:
        raise SpecialFareError("no_special_fare",
                               "No special fare is confirmed for this category right now.", 409)
    return {
        "category": category, "mode": offer["mode"], "demo": offer["demo"],
        "regular_price_minor": offer["regular_price_minor"],
        "special_price_minor": offer["special_price_minor"],
        "discount_minor": offer["discount_minor"],
        "eligibility": elig["snapshot"], "terms_version": TERMS_VERSION,
        "quoted_at": _now().isoformat(),
    }


def revalidate(db: Session, prior: Mapping[str, Any], *, category: str, passenger: Mapping[str, Any],
               current_regular_price_minor: int, travel_date: Optional[dt.date] = None,
               supplier_confirmed_price_minor: Optional[int] = None) -> dict[str, Any]:
    """Re-check a prior quote before payment. Fail-closed:
      * a changed category requires a brand-new quote (``category_changed``);
      * a changed special price requires re-confirmation (``fare_revalidation_required``);
      * eligibility is re-evaluated (``not_eligible``);
      * supplier confirmation must still exist (``no_special_fare``).
    Returns the fresh, revalidated quote the booking must use."""
    if prior.get("category") != category:
        raise SpecialFareError("category_changed",
                               "The fare category changed since the quote; request a new quote.", 409)
    fresh = quote(db, category, passenger, current_regular_price_minor,
                  travel_date=travel_date, supplier_confirmed_price_minor=supplier_confirmed_price_minor)
    if int(fresh["special_price_minor"]) != int(prior.get("special_price_minor", -1)):
        raise SpecialFareError(
            "fare_revalidation_required",
            f"The fare changed (quoted {prior.get('special_price_minor')}, now "
            f"{fresh['special_price_minor']}); re-confirm before booking.", 409)
    return fresh


def confirm_snapshot(passenger_row, *, category: str, quote_result: Mapping[str, Any], mode: str) -> None:
    """Persist the confirmed category + supplier-fare evidence onto a
    ``CustomerBookingPassenger`` row (the booking snapshot). Fail-closed: refuses
    to write a snapshot without a quote. Writes only the new nullable columns;
    nothing else on the booking is touched. Stores NO raw identity document."""
    if not quote_result or quote_result.get("category") != category:
        raise SpecialFareError("no_special_fare", "Cannot confirm a special fare without a valid quote.", 409)
    passenger_row.special_fare_category = category
    passenger_row.special_fare_mode = mode
    passenger_row.special_fare_terms_version = quote_result.get("terms_version", TERMS_VERSION)
    passenger_row.special_fare_eligibility = quote_result.get("eligibility")
    passenger_row.regular_price_minor = int(quote_result["regular_price_minor"])
    passenger_row.special_fare_price_minor = int(quote_result["special_price_minor"])
