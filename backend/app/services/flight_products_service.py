"""Shared Phase 5 foundation for the additional flight products.

ONE PLACE decides, honestly, whether a product may be offered and in which mode:

* ``enabled`` is the admin on/off switch (``flight_product_configs.enabled``),
  default FALSE — nothing is live in production until an owner turns it on with
  real backing.
* ``mode`` is ``live`` only when a live supplier is configured AND the payments
  environment is live; otherwise ``demo``. In demo a product may be exercised
  end to end but NO real money moves and every surface says so.

Product A (Price Lock / Internal Price Hold) ships on top of this; B–E will
reuse the same config table and ``capability`` contract. This module deliberately
never moves money and never books: it only reports capability and reads/writes
the admin config. Money rides the existing payment / refund rails.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models_customer import FlightProductConfig
from app.services import flight_supplier_service as supplier
from app.services import supplier_guard

#: Every Phase 5 product code, in display order. Only ``price_lock`` is
#: implemented so far; the rest are listed so the admin desk and the config
#: table have a stable, complete catalogue to switch on as each ships.
PRODUCTS: tuple[str, ...] = (
    "price_lock",
    "price_drop",
    "zero_cancellation",
    "special_fares",
    "fare_alerts",
)

LABELS: dict[str, str] = {
    "price_lock": "Internal Price Hold",
    "price_drop": "Price Drop Protection",
    "zero_cancellation": "Zero Cancellation",
    "special_fares": "Special Fares",
    "fare_alerts": "Fare Alerts",
}

#: Products that are not built yet — reported as available:false regardless of
#: any config row, so a stray enable cannot surface an unbuilt product.
#: ``special_fares`` (Product D) is built as a demo-only, fail-closed capability
#: (``special_fares_service``); it stays disabled by default and offers nothing
#: live (every live category is unverified until proven on a supplier sandbox).
#: ``fare_alerts`` (Product E) ships its schema/config foundation here (Phase 2):
#: it is demo-only and fail-closed like the rest, stays disabled by default, and
#: moves no money and books nothing — it only observes prices and notifies.
IMPLEMENTED: frozenset[str] = frozenset(
    {"price_lock", "price_drop", "special_fares", "fare_alerts"}
)

#: Per-product demonstration-mode wording. The hold/purchase products share the
#: default (a hold can be created, no real money moves). Fare Alerts takes NO
#: payment and holds NO fare, so it must never imply either — in demo its prices
#: are simulated and no notification reaches a real channel.
_DEFAULT_DEMO_MESSAGE: str = (
    "{label} — demonstration mode: a hold can be created so you "
    "can try the flow, but no real payment is taken."
)
_DEMO_MESSAGES: dict[str, str] = {
    "fare_alerts": (
        "{label} — demonstration mode: you can create a price watch to try the "
        "flow, but prices are simulated, nothing is reserved, availability is not "
        "guaranteed, and no notification is sent to a real channel."
    ),
}


def get_config(db: Session, product_code: str) -> Optional[FlightProductConfig]:
    return db.get(FlightProductConfig, product_code)


def is_enabled(db: Session, product_code: str) -> bool:
    cfg = get_config(db, product_code)
    return bool(cfg and cfg.enabled)


def mode() -> str:
    """``live`` only with a live supplier AND a live payments environment."""
    live = (
        supplier.active_provider() != supplier.DEMO
        and supplier_guard.live_payments_environment()
    )
    return "live" if live else "demo"


def capability(db: Session, product_code: str, *, label: str | None = None) -> dict[str, Any]:
    """The honest offer state for one product.

    ``available`` is True only when the product is BUILT and an admin has
    enabled it. ``mode`` tells the caller whether a real charge is possible
    (``live``) or everything is a demonstration (``demo``). The message is the
    single source of customer-facing wording so no surface invents its own.
    """
    label = label or LABELS.get(product_code, product_code)
    built = product_code in IMPLEMENTED
    enabled = bool(get_config(db, product_code) and get_config(db, product_code).enabled)
    m = mode()
    available = built and enabled
    if not built:
        msg = f"{label} is not available yet."
    elif not enabled:
        msg = f"{label} is not currently available."
    elif m == "demo":
        msg = _DEMO_MESSAGES.get(product_code, _DEFAULT_DEMO_MESSAGE).format(label=label)
    else:
        msg = f"{label} is available."
    return {
        "product": product_code,
        "label": label,
        "available": available,
        "enabled": enabled,
        "built": built,
        "mode": m,
        "live_supplier": supplier.active_provider() != supplier.DEMO,
        "message": msg,
    }


def set_config(
    db: Session,
    product_code: str,
    *,
    enabled: bool | None = None,
    settings: dict[str, Any] | None = None,
    actor_user_id: int | None = None,
) -> FlightProductConfig:
    """Create-or-update one product's admin config. ``settings`` is merged, not
    replaced, so a partial PATCH keeps the keys it does not mention. The caller
    (admin router) is responsible for the audit-log entry."""
    if product_code not in PRODUCTS:
        raise ValueError(f"unknown product {product_code!r}")
    cfg = get_config(db, product_code)
    if cfg is None:
        cfg = FlightProductConfig(product_code=product_code, enabled=False, settings=None)
        db.add(cfg)
    if enabled is not None:
        cfg.enabled = bool(enabled)
    if settings is not None:
        merged = dict(cfg.settings or {})
        merged.update(settings)
        cfg.settings = merged
    if actor_user_id is not None:
        cfg.updated_by_user_id = actor_user_id
    db.flush()
    return cfg


def list_all(db: Session) -> list[dict[str, Any]]:
    """Every product's config + capability, for the admin desk."""
    rows = {c.product_code: c for c in db.scalars(select(FlightProductConfig)).all()}
    out: list[dict[str, Any]] = []
    for code in PRODUCTS:
        c = rows.get(code)
        out.append({
            "product": code,
            "label": LABELS.get(code, code),
            "enabled": bool(c and c.enabled),
            "built": code in IMPLEMENTED,
            "settings": (c.settings if c else None) or {},
            "updated_by_user_id": (c.updated_by_user_id if c else None),
            "capability": capability(db, code),
        })
    return out
