"""Cab Booking admin, Stage 3: suppliers, vehicles, drivers and the cab rate card.

Used only by ``routers/admin_cab.py``. The router owns RBAC and the audit rows;
this module owns validation and the integrity rules:

* A licence or registration is NORMALISED (spaces, hyphens, dots and slashes
  removed, upper-cased) before it is checked or stored, so ``TS-09 2015 0012345``
  and ``TS0920150012345`` are the same licence. The normalised form carries the
  database's UNIQUE constraint (0110).
* A driver, vehicle or supplier that is committed to a live trip (confirmed,
  driver assigned or on trip) cannot be deactivated, sent off duty, put into
  maintenance or moved to another supplier. The refusal names the bookings, so
  the desk knows what to reassign first. The row is locked ``FOR UPDATE`` before
  that check, which serialises it against a concurrent assignment (the
  assignment locks the same rows).
* Every rate-card write carries the ``pricing_version`` the admin was looking at.
  A stale version is refused (409) and a successful write bumps it, so two admins
  editing prices cannot silently overwrite each other. Bookings already made keep
  the fare and cancellation rules frozen onto them; nothing here touches them.

Nothing here commits; the router commits together with the audit rows.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models_customer import (
    CAB_CATEGORIES,
    CustomerCabBooking,
    CustomerCabDriver,
    CustomerCabFareRule,
    CustomerCabModel,
    CustomerCabPricingSettings,
    CustomerCabRentalPackage,
    CustomerCabSupplier,
    CustomerCabVehicle,
)
from app.services import customer_cab_pricing_service as pricing

IST = pricing.IST
#: Booking statuses that hold a driver/vehicle/supplier to a trip.
ACTIVE_TRIP = ("confirmed", "driver_assigned", "on_trip")


class CabAdminError(Exception):
    """A refused admin action. ``code`` is stable; ``str(exc)`` is staff-safe."""

    def __init__(self, code: str, message: str, http_status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _not_found(what: str) -> CabAdminError:
    return CabAdminError("not_found", f"No such {what}.", 404)


def today_ist() -> dt.date:
    return dt.datetime.now(IST).date()


def _num(value) -> int | float | None:
    if value is None:
        return None
    return pricing._num(Decimal(str(value)))


# ===========================================================================
# Validation
# ===========================================================================
#: Indian state / union-territory codes used on licences and number plates.
STATE_CODES = frozenset(
    "AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR "
    "PB PY RJ SK TN TR TS TG UK UA UP WB".split()
)
_SEPARATORS = re.compile(r"[\s\-./]")
_LICENCE = re.compile(r"([A-Z]{2})(\d{2})(\d{4})(\d{7})")
_PLATE = re.compile(r"([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{4})")
_BH_PLATE = re.compile(r"(\d{2})BH(\d{4})([A-Z]{1,2})")
_GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_CODE = re.compile(r"[A-Z0-9][A-Z0-9_-]{1,39}")
_RENTAL_CODE = re.compile(r"[a-z0-9]{2,20}")


def normalise_licence(raw: str | None) -> tuple[str, str]:
    """``(normalised, display)`` for a modern 15-character Indian driving licence
    (owner decision D3): state (2 letters) + RTO (2 digits) + year of issue (4) +
    serial (7). Older formats are refused rather than guessed at."""
    norm = _SEPARATORS.sub("", (raw or "").upper())
    m = _LICENCE.fullmatch(norm)
    if not m:
        raise CabAdminError(
            "invalid_licence",
            "Enter the 15-character driving licence number: state code, RTO code, year of issue and "
            "7-digit number, e.g. TS09 20150012345.",
        )
    state, rto, year, _serial = m.groups()
    if state not in STATE_CODES:
        raise CabAdminError("invalid_licence", f"{state} is not an Indian state or union-territory code.")
    if rto == "00":
        raise CabAdminError("invalid_licence", "The RTO code in a licence number cannot be 00.")
    if not 1950 <= int(year) <= today_ist().year:
        raise CabAdminError("invalid_licence", f"{year} is not a possible year of issue for a licence.")
    return norm, f"{norm[:4]} {norm[4:]}"


def normalise_registration(raw: str | None) -> tuple[str, str]:
    """``(normalised, display)`` for an Indian number plate: the standard series
    (``KA01AB1234``; a single-digit RTO is zero-padded so ``KA1AB1234`` is the
    same vehicle) or the Bharat series (``22BH1234AA``)."""
    norm = _SEPARATORS.sub("", (raw or "").upper())
    bh = _BH_PLATE.fullmatch(norm)
    if bh:
        return norm, f"{bh[1]} BH {bh[2]} {bh[3]}"
    m = _PLATE.fullmatch(norm)
    if not m or m[1] not in STATE_CODES or int(m[2]) == 0 or m[4] == "0000":
        raise CabAdminError(
            "invalid_registration",
            "Enter a valid Indian registration number, e.g. KA01AB1234 or 22BH1234AA.",
        )
    rto = m[2].zfill(2)
    return f"{m[1]}{rto}{m[3]}{m[4]}", " ".join(p for p in (m[1], rto, m[3], m[4]) if p)


def normalise_phone(raw: str | None) -> str:
    """A 10-digit Indian mobile; +91 / 91 / 0 prefixes are accepted and dropped."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise CabAdminError("invalid_phone", "Enter a 10-digit Indian mobile number.")
    return digits


def _email(raw: str | None) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if len(value) > 255 or not _EMAIL.fullmatch(value):
        raise CabAdminError("invalid_email", "Enter a valid email address.")
    return value


def _text(raw: Any, limit: int, *, required: str | None = None) -> str | None:
    value = " ".join(str(raw).split()) if raw is not None else ""
    if not value:
        if required:
            raise CabAdminError("required", f"{required} is required.")
        return None
    return value[:limit]


def _gstin(raw: str | None) -> str | None:
    value = _SEPARATORS.sub("", (raw or "").upper())
    if not value:
        return None
    if not _GSTIN.fullmatch(value):
        raise CabAdminError("invalid_gstin", "Enter a valid 15-character GSTIN.")
    return value


def _pct(raw, what: str) -> Decimal:
    value = Decimal(str(raw))
    if not Decimal(0) <= value <= Decimal(100):
        raise CabAdminError("invalid_percent", f"{what} must be between 0 and 100.")
    return value


def _category(raw: str | None) -> str:
    value = (raw or "").strip().lower()
    if value not in CAB_CATEGORIES:
        raise CabAdminError("invalid_category", "Category must be one of: " + ", ".join(CAB_CATEGORIES) + ".")
    return value


def _lock(db: Session, model, pk: int, what: str):
    row = db.execute(
        select(model).where(model.__mapper__.primary_key[0] == pk)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if row is None:
        raise _not_found(what)
    return row


def commitments(db: Session, *, driver_id: int | None = None, vehicle_id: int | None = None,
                supplier_id: int | None = None) -> list[str]:
    """Booking refs that still hold this driver / vehicle / supplier to a trip."""
    q = select(CustomerCabBooking.booking_ref).where(CustomerCabBooking.status.in_(ACTIVE_TRIP))
    if driver_id is not None:
        q = q.where(CustomerCabBooking.driver_id == driver_id)
    if vehicle_id is not None:
        q = q.where(CustomerCabBooking.vehicle_id == vehicle_id)
    if supplier_id is not None:
        q = q.where(CustomerCabBooking.supplier_id == supplier_id)
    return list(db.scalars(q.order_by(CustomerCabBooking.pickup_at)).all())


def _refuse_if_committed(refs: list[str], what: str) -> None:
    if refs:
        shown = ", ".join(refs[:10]) + (f" and {len(refs) - 10} more" if len(refs) > 10 else "")
        raise CabAdminError(
            "has_active_trips",
            f"{what} is assigned to live trips ({shown}). Reassign or close those trips first.", 409,
        )


def _unique(db: Session, column, value, *, exclude_pk=None, pk_col=None, message: str) -> None:
    q = select(func.count()).where(column == value)
    if exclude_pk is not None:
        q = q.where(pk_col != exclude_pk)
    if db.scalar(q):
        raise CabAdminError("duplicate", message, 409)


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a == b
    if isinstance(a, (int, float, Decimal)) and isinstance(b, (int, float, Decimal)):
        return Decimal(str(a)) == Decimal(str(b))
    return a == b


def _diff(row, changes: dict) -> tuple[dict, dict]:
    """Apply ``changes`` to ``row``; return (before, after) of what really changed."""
    before, after = {}, {}
    for key, value in changes.items():
        old = getattr(row, key)
        if not _same(old, value):
            before[key] = old if not isinstance(old, (Decimal, dt.date)) else str(old)
            after[key] = value if not isinstance(value, (Decimal, dt.date)) else str(value)
            setattr(row, key, value)
    return before, after


# ===========================================================================
# Suppliers
# ===========================================================================
def supplier_dict(db: Session, s: CustomerCabSupplier, *, counts: bool = True) -> dict:
    out = {
        "id": s.customer_cab_supplier_id, "code": s.code, "name": s.name,
        "contact_name": s.contact_name, "phone": s.phone, "email": s.email, "city": s.city,
        "gstin": s.gstin, "commission_pct": _num(s.commission_pct), "is_own_fleet": bool(s.is_own_fleet),
        "status": s.status, "created_at": s.created_at, "updated_at": s.updated_at,
    }
    if counts:
        sid = s.customer_cab_supplier_id
        out["vehicles"] = db.scalar(select(func.count()).where(CustomerCabVehicle.supplier_id == sid)) or 0
        out["drivers"] = db.scalar(select(func.count()).where(CustomerCabDriver.supplier_id == sid)) or 0
        out["active_trips"] = len(commitments(db, supplier_id=sid))
    return out


def list_suppliers(db: Session, *, search: str | None = None, status: str | None = None) -> list[dict]:
    q = select(CustomerCabSupplier)
    if status:
        q = q.where(CustomerCabSupplier.status == status)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(or_(CustomerCabSupplier.name.ilike(like), CustomerCabSupplier.code.ilike(like),
                        CustomerCabSupplier.city.ilike(like)))
    rows = db.scalars(q.order_by(CustomerCabSupplier.name)).all()
    return [supplier_dict(db, s) for s in rows]


def get_supplier(db: Session, supplier_id: int) -> CustomerCabSupplier:
    row = db.get(CustomerCabSupplier, supplier_id)
    if row is None:
        raise _not_found("supplier")
    return row


def _supplier_fields(data: dict) -> dict:
    out: dict[str, Any] = {}
    if "code" in data:
        code = (data["code"] or "").strip().upper()
        if not _CODE.fullmatch(code):
            raise CabAdminError("invalid_code", "Supplier code: 2-40 letters, digits, - or _.")
        out["code"] = code
    if "name" in data:
        out["name"] = _text(data["name"], 150, required="Supplier name")
    for key, limit in (("contact_name", 120), ("city", 100)):
        if key in data:
            out[key] = _text(data[key], limit)
    if "phone" in data:
        out["phone"] = normalise_phone(data["phone"]) if (data["phone"] or "").strip() else None
    if "email" in data:
        out["email"] = _email(data["email"])
    if "gstin" in data:
        out["gstin"] = _gstin(data["gstin"])
    if "commission_pct" in data:
        out["commission_pct"] = _pct(data["commission_pct"] if data["commission_pct"] is not None else 0, "Commission")
    if "is_own_fleet" in data:
        out["is_own_fleet"] = bool(data["is_own_fleet"])
    return out


def create_supplier(db: Session, data: dict, user_id: int | None) -> CustomerCabSupplier:
    fields = _supplier_fields({"commission_pct": 0, "is_own_fleet": False, **data})
    if "code" not in fields or "name" not in fields:
        raise CabAdminError("required", "Supplier code and name are required.")
    _unique(db, CustomerCabSupplier.code, fields["code"], message=f"Supplier code {fields['code']} is already used.")
    row = CustomerCabSupplier(**fields, status="active", created_by_user_id=user_id, updated_by_user_id=user_id)
    db.add(row)
    db.flush()
    return row


def update_supplier(db: Session, supplier_id: int, data: dict, user_id: int | None):
    row = _lock(db, CustomerCabSupplier, supplier_id, "supplier")
    fields = _supplier_fields(data)
    if "code" in fields:
        _unique(db, CustomerCabSupplier.code, fields["code"], exclude_pk=supplier_id,
                pk_col=CustomerCabSupplier.customer_cab_supplier_id,
                message=f"Supplier code {fields['code']} is already used.")
    before, after = _diff(row, fields)
    if after:
        row.updated_by_user_id = user_id
    db.flush()
    return row, before, after


def set_supplier_status(db: Session, supplier_id: int, status: str, user_id: int | None):
    if status not in ("active", "inactive"):
        raise CabAdminError("invalid_status", "Supplier status must be active or inactive.")
    row = _lock(db, CustomerCabSupplier, supplier_id, "supplier")
    previous = row.status
    if status == "inactive" and previous != "inactive":
        _refuse_if_committed(commitments(db, supplier_id=supplier_id), f"Supplier {row.name}")
        # Its fleet cannot be assigned while it is inactive; trips already
        # assigned were refused above.
    row.status = status
    row.updated_by_user_id = user_id
    db.flush()
    return row, previous


# ===========================================================================
# Vehicles
# ===========================================================================
def vehicle_dict(db: Session, v: CustomerCabVehicle, *, detail: bool = False) -> dict:
    supplier = db.get(CustomerCabSupplier, v.supplier_id)
    model = db.get(CustomerCabModel, v.model_id) if v.model_id else None
    out = {
        "id": v.customer_cab_vehicle_id, "registration_no": v.registration_no,
        "supplier": {"id": v.supplier_id, "name": supplier.name if supplier else None,
                     "status": supplier.status if supplier else None},
        "model": {"code": model.code, "name": model.name} if model else None,
        "category": v.category, "seats": v.seats, "luggage": v.luggage, "has_ac": bool(v.has_ac),
        "fuel": v.fuel, "colour": v.colour, "year": v.year, "availability": v.availability,
        "notes": v.notes, "created_at": v.created_at, "updated_at": v.updated_at,
    }
    if detail:
        out["active_trips"] = commitments(db, vehicle_id=v.customer_cab_vehicle_id)
    return out


def list_vehicles(db: Session, *, search: str | None = None, supplier_id: int | None = None,
                  availability: str | None = None, category: str | None = None) -> list[dict]:
    q = select(CustomerCabVehicle)
    if supplier_id:
        q = q.where(CustomerCabVehicle.supplier_id == supplier_id)
    if availability:
        q = q.where(CustomerCabVehicle.availability == availability)
    if category:
        q = q.where(CustomerCabVehicle.category == category)
    if search and search.strip():
        norm = _SEPARATORS.sub("", search.strip().upper())
        q = q.where(or_(CustomerCabVehicle.registration_norm.ilike(f"%{norm}%"),
                        CustomerCabVehicle.registration_no.ilike(f"%{search.strip()}%")))
    rows = db.scalars(q.order_by(CustomerCabVehicle.registration_norm)).all()
    return [vehicle_dict(db, v) for v in rows]


def get_vehicle(db: Session, vehicle_id: int) -> CustomerCabVehicle:
    row = db.get(CustomerCabVehicle, vehicle_id)
    if row is None:
        raise _not_found("vehicle")
    return row


def _active_supplier(db: Session, supplier_id) -> CustomerCabSupplier:
    supplier = db.get(CustomerCabSupplier, supplier_id) if supplier_id else None
    if supplier is None:
        raise CabAdminError("invalid_supplier", "Choose an existing supplier.")
    if supplier.status != "active":
        raise CabAdminError("supplier_inactive", f"Supplier {supplier.name} is inactive.", 409)
    return supplier


def _vehicle_fields(db: Session, data: dict) -> dict:
    out: dict[str, Any] = {}
    if "registration_no" in data:
        out["registration_norm"], out["registration_no"] = normalise_registration(data["registration_no"])
    if data.get("model_code") is not None:
        code = (data["model_code"] or "").strip()
        model = db.scalar(select(CustomerCabModel).where(CustomerCabModel.code == code)) if code else None
        if code and model is None:
            raise CabAdminError("invalid_model", f"No car model {code!r}.")
        out["model_id"] = model.customer_cab_model_id if model else None
        if model is not None:
            out.setdefault("category", model.category)
            out.setdefault("seats", int(model.seats))
            out.setdefault("luggage", int(model.luggage))
    if data.get("category") is not None:
        out["category"] = _category(data["category"])
    if data.get("seats") is not None:
        if not 1 <= int(data["seats"]) <= 12:
            raise CabAdminError("invalid_seats", "Seats must be between 1 and 12.")
        out["seats"] = int(data["seats"])
    if data.get("luggage") is not None:
        if int(data["luggage"]) < 0:
            raise CabAdminError("invalid_luggage", "Luggage cannot be negative.")
        out["luggage"] = int(data["luggage"])
    if "has_ac" in data and data["has_ac"] is not None:
        out["has_ac"] = bool(data["has_ac"])
    for key, limit in (("fuel", 20), ("colour", 40)):
        if key in data:
            out[key] = _text(data[key], limit)
    if "notes" in data:
        out["notes"] = _text(data["notes"], 2000)
    if data.get("year") is not None:
        if not 1990 <= int(data["year"]) <= today_ist().year + 1:
            raise CabAdminError("invalid_year", "Enter the vehicle's year of manufacture.")
        out["year"] = int(data["year"])
    return out


def create_vehicle(db: Session, data: dict, user_id: int | None) -> CustomerCabVehicle:
    supplier = _active_supplier(db, data.get("supplier_id"))
    fields = _vehicle_fields(db, data)
    for key, label in (("registration_no", "Registration number"), ("category", "Category"), ("seats", "Seats")):
        if key not in fields:
            raise CabAdminError("required", f"{label} is required (or choose a car model).")
    _unique(db, CustomerCabVehicle.registration_norm, fields["registration_norm"],
            message=f"Vehicle {fields['registration_no']} is already registered.")
    row = CustomerCabVehicle(supplier_id=supplier.customer_cab_supplier_id, availability="available",
                             created_by_user_id=user_id, updated_by_user_id=user_id, **fields)
    db.add(row)
    db.flush()
    return row


def update_vehicle(db: Session, vehicle_id: int, data: dict, user_id: int | None):
    row = _lock(db, CustomerCabVehicle, vehicle_id, "vehicle")
    fields = _vehicle_fields(db, data)
    if data.get("supplier_id") is not None and int(data["supplier_id"]) != row.supplier_id:
        _active_supplier(db, data["supplier_id"])
        fields["supplier_id"] = int(data["supplier_id"])
    if "registration_norm" in fields:
        _unique(db, CustomerCabVehicle.registration_norm, fields["registration_norm"], exclude_pk=vehicle_id,
                pk_col=CustomerCabVehicle.customer_cab_vehicle_id,
                message=f"Vehicle {fields['registration_no']} is already registered.")
    risky = {k for k in ("supplier_id", "category", "seats", "model_id")
             if k in fields and fields[k] != getattr(row, k)}
    if risky:
        _refuse_if_committed(commitments(db, vehicle_id=vehicle_id),
                             f"Vehicle {row.registration_no} (changing {', '.join(sorted(risky))})")
    before, after = _diff(row, fields)
    if after:
        row.updated_by_user_id = user_id
    db.flush()
    return row, before, after


def set_vehicle_maintenance(db: Session, vehicle_id: int, on: bool, user_id: int | None):
    row = _lock(db, CustomerCabVehicle, vehicle_id, "vehicle")
    previous = row.availability
    if on:
        if previous == "maintenance":
            return row, previous
        if previous != "available":
            raise CabAdminError("wrong_state", f"A vehicle that is {previous.replace('_', ' ')} cannot go into "
                                "maintenance.", 409)
        _refuse_if_committed(commitments(db, vehicle_id=vehicle_id), f"Vehicle {row.registration_no}")
        row.availability = "maintenance"
    else:
        if previous != "maintenance":
            raise CabAdminError("wrong_state", "This vehicle is not in maintenance.", 409)
        row.availability = "available"
    row.updated_by_user_id = user_id
    db.flush()
    return row, previous


def set_vehicle_active(db: Session, vehicle_id: int, active: bool, user_id: int | None):
    row = _lock(db, CustomerCabVehicle, vehicle_id, "vehicle")
    previous = row.availability
    if active:
        if previous != "inactive":
            raise CabAdminError("wrong_state", "This vehicle is already active.", 409)
        _active_supplier(db, row.supplier_id)
        row.availability = "available"
    else:
        if previous == "inactive":
            return row, previous
        _refuse_if_committed(commitments(db, vehicle_id=vehicle_id), f"Vehicle {row.registration_no}")
        row.availability = "inactive"
    row.updated_by_user_id = user_id
    db.flush()
    return row, previous


# ===========================================================================
# Drivers
# ===========================================================================
def licence_state(d: CustomerCabDriver, *, within_days: int = 30) -> str:
    if d.licence_expiry is None:
        return "missing"
    left = (d.licence_expiry - today_ist()).days
    if left < 0:
        return "expired"
    return "expiring" if left <= within_days else "valid"


def driver_dict(db: Session, d: CustomerCabDriver, *, detail: bool = False) -> dict:
    supplier = db.get(CustomerCabSupplier, d.supplier_id)
    vehicle = db.get(CustomerCabVehicle, d.vehicle_id) if d.vehicle_id else None
    out = {
        "id": d.customer_cab_driver_id, "full_name": d.full_name, "phone": d.phone, "email": d.email,
        "licence_no": d.licence_no, "licence_expiry": d.licence_expiry, "licence_state": licence_state(d),
        "experience_years": d.experience_years, "languages": d.languages, "rating": _num(d.rating),
        "availability": d.availability,
        "supplier": {"id": d.supplier_id, "name": supplier.name if supplier else None,
                     "status": supplier.status if supplier else None},
        "default_vehicle": ({"id": vehicle.customer_cab_vehicle_id, "registration_no": vehicle.registration_no}
                            if vehicle else None),
        "notes": d.notes, "created_at": d.created_at, "updated_at": d.updated_at,
    }
    if detail:
        out["active_trips"] = commitments(db, driver_id=d.customer_cab_driver_id)
    return out


def list_drivers(db: Session, *, search: str | None = None, supplier_id: int | None = None,
                 availability: str | None = None, licence_expiring_within: int | None = None) -> list[dict]:
    q = select(CustomerCabDriver)
    if supplier_id:
        q = q.where(CustomerCabDriver.supplier_id == supplier_id)
    if availability:
        q = q.where(CustomerCabDriver.availability == availability)
    if licence_expiring_within is not None:
        q = q.where(CustomerCabDriver.licence_expiry <= today_ist() + dt.timedelta(days=licence_expiring_within))
    if search and search.strip():
        raw = search.strip()
        norm = _SEPARATORS.sub("", raw.upper())
        q = q.where(or_(CustomerCabDriver.full_name.ilike(f"%{raw}%"), CustomerCabDriver.phone.ilike(f"%{raw}%"),
                        CustomerCabDriver.licence_norm.ilike(f"%{norm}%")))
    rows = db.scalars(q.order_by(CustomerCabDriver.full_name)).all()
    return [driver_dict(db, d) for d in rows]


def get_driver(db: Session, driver_id: int) -> CustomerCabDriver:
    row = db.get(CustomerCabDriver, driver_id)
    if row is None:
        raise _not_found("driver")
    return row


def _driver_fields(db: Session, data: dict) -> dict:
    out: dict[str, Any] = {}
    if "full_name" in data:
        out["full_name"] = _text(data["full_name"], 120, required="Driver name")
    if "phone" in data:
        out["phone"] = normalise_phone(data["phone"])
    if "email" in data:
        out["email"] = _email(data["email"])
    if "licence_no" in data:
        out["licence_norm"], out["licence_no"] = normalise_licence(data["licence_no"])
    if "licence_expiry" in data:
        expiry = data["licence_expiry"]
        if expiry is None:
            raise CabAdminError("required", "Licence expiry date is required.")
        if expiry <= today_ist():
            raise CabAdminError("licence_expired", "The licence has expired; a driver needs a valid licence.")
        out["licence_expiry"] = expiry
    if data.get("experience_years") is not None:
        if not 0 <= int(data["experience_years"]) <= 60:
            raise CabAdminError("invalid_experience", "Experience must be between 0 and 60 years.")
        out["experience_years"] = int(data["experience_years"])
    if "languages" in data:
        out["languages"] = _text(data["languages"], 200)
    if data.get("rating") is not None:
        rating = Decimal(str(data["rating"]))
        if not Decimal(0) <= rating <= Decimal(5):
            raise CabAdminError("invalid_rating", "Rating must be between 0 and 5.")
        out["rating"] = rating
    if "notes" in data:
        out["notes"] = _text(data["notes"], 2000)
    return out


def _default_vehicle(db: Session, vehicle_id, supplier_id: int) -> int | None:
    if vehicle_id is None:
        return None
    vehicle = db.get(CustomerCabVehicle, vehicle_id)
    if vehicle is None:
        raise CabAdminError("invalid_vehicle", "Choose an existing vehicle.")
    if vehicle.supplier_id != supplier_id:
        raise CabAdminError("supplier_mismatch", "A driver's usual vehicle must belong to the same supplier.")
    if vehicle.availability == "inactive":
        raise CabAdminError("vehicle_inactive", f"Vehicle {vehicle.registration_no} is inactive.")
    return vehicle.customer_cab_vehicle_id


def create_driver(db: Session, data: dict, user_id: int | None) -> CustomerCabDriver:
    supplier = _active_supplier(db, data.get("supplier_id"))
    fields = _driver_fields(db, data)
    for key, label in (("full_name", "Driver name"), ("phone", "Phone"), ("licence_no", "Licence number"),
                       ("licence_expiry", "Licence expiry date")):
        if key not in fields:
            raise CabAdminError("required", f"{label} is required.")
    _unique(db, CustomerCabDriver.licence_norm, fields["licence_norm"],
            message=f"Licence {fields['licence_no']} is already registered to another driver.")
    fields["vehicle_id"] = _default_vehicle(db, data.get("vehicle_id"), supplier.customer_cab_supplier_id)
    row = CustomerCabDriver(supplier_id=supplier.customer_cab_supplier_id, availability="available",
                            created_by_user_id=user_id, updated_by_user_id=user_id, **fields)
    db.add(row)
    db.flush()
    return row


def update_driver(db: Session, driver_id: int, data: dict, user_id: int | None):
    row = _lock(db, CustomerCabDriver, driver_id, "driver")
    fields = _driver_fields(db, data)
    supplier_id = row.supplier_id
    if data.get("supplier_id") is not None and int(data["supplier_id"]) != row.supplier_id:
        _refuse_if_committed(commitments(db, driver_id=driver_id), f"Driver {row.full_name} (changing supplier)")
        supplier_id = _active_supplier(db, data["supplier_id"]).customer_cab_supplier_id
        fields["supplier_id"] = supplier_id
    if "vehicle_id" in data:
        fields["vehicle_id"] = _default_vehicle(db, data["vehicle_id"], supplier_id)
    elif "supplier_id" in fields and row.vehicle_id is not None:
        fields["vehicle_id"] = None  # the old usual vehicle belongs to the old supplier
    if "licence_norm" in fields:
        _unique(db, CustomerCabDriver.licence_norm, fields["licence_norm"], exclude_pk=driver_id,
                pk_col=CustomerCabDriver.customer_cab_driver_id,
                message=f"Licence {fields['licence_no']} is already registered to another driver.")
    if "licence_expiry" in fields:
        # A shorter licence must still cover every trip the driver is booked on.
        latest = db.scalar(select(func.max(CustomerCabBooking.pickup_at)).where(
            CustomerCabBooking.driver_id == driver_id, CustomerCabBooking.status.in_(ACTIVE_TRIP)))
        if latest is not None and fields["licence_expiry"] < pricing.to_ist(latest).date():
            raise CabAdminError("licence_expires_before_trip",
                                "The new expiry date is before a trip this driver is assigned to.", 409)
    before, after = _diff(row, fields)
    if after:
        row.updated_by_user_id = user_id
    db.flush()
    return row, before, after


def set_driver_availability(db: Session, driver_id: int, availability: str, user_id: int | None):
    """available <-> off_duty. ``on_trip`` is set by the trip itself; ``inactive``
    by deactivation."""
    if availability not in ("available", "off_duty"):
        raise CabAdminError("invalid_availability", "Set a driver available or off duty.")
    row = _lock(db, CustomerCabDriver, driver_id, "driver")
    previous = row.availability
    if previous in ("inactive", "on_trip"):
        raise CabAdminError("wrong_state", f"A driver who is {previous.replace('_', ' ')} cannot be set "
                            f"{availability.replace('_', ' ')} here.", 409)
    if availability == "off_duty" and previous != "off_duty":
        _refuse_if_committed(commitments(db, driver_id=driver_id), f"Driver {row.full_name}")
    if availability == "available" and licence_state(row) in ("expired", "missing"):
        raise CabAdminError("licence_expired", "This driver's licence has expired; update it first.", 409)
    row.availability = availability
    row.updated_by_user_id = user_id
    db.flush()
    return row, previous


def set_driver_active(db: Session, driver_id: int, active: bool, user_id: int | None):
    row = _lock(db, CustomerCabDriver, driver_id, "driver")
    previous = row.availability
    if active:
        if previous != "inactive":
            raise CabAdminError("wrong_state", "This driver is already active.", 409)
        _active_supplier(db, row.supplier_id)
        if licence_state(row) in ("expired", "missing"):
            raise CabAdminError("licence_expired", "This driver's licence has expired; update it first.", 409)
        row.availability = "available"
    else:
        if previous == "inactive":
            return row, previous
        _refuse_if_committed(commitments(db, driver_id=driver_id), f"Driver {row.full_name}")
        row.availability = "inactive"
    row.updated_by_user_id = user_id
    db.flush()
    return row, previous


# ===========================================================================
# Pricing
# ===========================================================================
_SETTINGS_FIELDS = ("airport_fee", "min_km_per_day", "gst_pct", "night_start_hour", "night_end_hour",
                    "free_cancel_hours", "partial_charge_pct", "no_refund_hours", "min_lead_minutes",
                    "max_advance_days")
_FARE_FIELDS = ("base_fare", "per_km", "driver_allowance", "night_charge", "toll_per_100km")


def _settings_dict(s: CustomerCabPricingSettings) -> dict:
    out = {k: _num(getattr(s, k)) for k in _SETTINGS_FIELDS}
    out["pricing_version"] = int(s.pricing_version)
    out["updated_at"] = s.updated_at
    return out


def pricing_overview(db: Session) -> dict:
    s = pricing.settings_row(db)
    rules = db.scalars(select(CustomerCabFareRule).order_by(CustomerCabFareRule.category)).all()
    packages = db.scalars(select(CustomerCabRentalPackage).order_by(
        CustomerCabRentalPackage.sort_order, CustomerCabRentalPackage.hours)).all()
    models = db.scalars(select(CustomerCabModel).order_by(
        CustomerCabModel.sort_order, CustomerCabModel.customer_cab_model_id)).all()
    return {
        "settings": _settings_dict(s),
        "fare_rules": [{"category": r.category, **{k: _num(getattr(r, k)) for k in _FARE_FIELDS},
                        "updated_at": r.updated_at} for r in rules],
        "rental_packages": [{"code": p.code, "hours": p.hours, "included_km": p.included_km,
                             "sort_order": p.sort_order, "is_active": bool(p.is_active)} for p in packages],
        "models": [{"code": m.code, "name": m.name, "category": m.category, "seats": m.seats,
                    "fare_multiplier": _num(m.fare_multiplier), "is_active": bool(m.is_active),
                    "sort_order": m.sort_order} for m in models],
    }


def _lock_version(db: Session, expected_version: int) -> CustomerCabPricingSettings:
    s = db.execute(
        select(CustomerCabPricingSettings).where(CustomerCabPricingSettings.customer_cab_pricing_settings_id == 1)
        .with_for_update().execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if s is None:
        raise CabAdminError("not_configured", "Cab pricing is not configured.", 409)
    if int(expected_version) != int(s.pricing_version):
        raise CabAdminError(
            "stale_version",
            f"Cab prices were changed by someone else (now version {s.pricing_version}, you edited "
            f"version {expected_version}). Reload and apply your change again.", 409,
        )
    return s


def _bump(s: CustomerCabPricingSettings, user_id: int | None) -> None:
    s.pricing_version = int(s.pricing_version) + 1
    s.updated_by_user_id = user_id
    s.updated_at = dt.datetime.now(dt.timezone.utc)


def _money(value, what: str, *, positive: bool = False) -> Decimal:
    v = Decimal(str(value))
    if v < 0 or (positive and v == 0) or v > Decimal("100000"):
        raise CabAdminError("invalid_amount", f"{what} must be {'more than' if positive else 'at least'} 0 "
                            "and at most 100000.")
    return v.quantize(Decimal("0.01"))


def update_fare_rule(db: Session, category: str, data: dict, expected_version: int, user_id: int | None):
    category = _category(category)
    s = _lock_version(db, expected_version)
    rule = db.scalar(select(CustomerCabFareRule).where(CustomerCabFareRule.category == category)
                     .with_for_update())
    if rule is None:
        raise _not_found("fare rule")
    fields = {}
    for key in _FARE_FIELDS:
        if data.get(key) is not None:
            fields[key] = _money(data[key], key.replace("_", " ").capitalize(), positive=key in ("base_fare", "per_km"))
    before, after = _diff(rule, fields)
    if after:
        rule.updated_by_user_id = user_id
        _bump(s, user_id)
    db.flush()
    return rule, before, after, int(s.pricing_version)


def update_settings(db: Session, data: dict, expected_version: int, user_id: int | None):
    s = _lock_version(db, expected_version)
    fields: dict[str, Any] = {}
    ints = {"min_km_per_day": (0, 1000), "night_start_hour": (0, 23), "night_end_hour": (0, 23),
            "free_cancel_hours": (0, 168), "no_refund_hours": (0, 168), "min_lead_minutes": (0, 10080),
            "max_advance_days": (1, 365)}
    for key, (lo, hi) in ints.items():
        if data.get(key) is not None:
            v = int(data[key])
            if not lo <= v <= hi:
                raise CabAdminError("invalid_setting", f"{key.replace('_', ' ')} must be between {lo} and {hi}.")
            fields[key] = v
    if data.get("airport_fee") is not None:
        fields["airport_fee"] = _money(data["airport_fee"], "Airport fee")
    if data.get("gst_pct") is not None:
        gst = _pct(data["gst_pct"], "GST")
        if gst > 28:
            raise CabAdminError("invalid_setting", "GST above 28% is not a valid Indian GST rate.")
        fields["gst_pct"] = gst
    if data.get("partial_charge_pct") is not None:
        fields["partial_charge_pct"] = _pct(data["partial_charge_pct"], "Partial cancellation charge")
    merged = {k: fields.get(k, getattr(s, k)) for k in _SETTINGS_FIELDS}
    if int(merged["night_start_hour"]) == int(merged["night_end_hour"]):
        raise CabAdminError("invalid_setting", "The night window must start and end at different hours.")
    if int(merged["free_cancel_hours"]) <= int(merged["no_refund_hours"]):
        raise CabAdminError("invalid_setting", "Free cancellation must end earlier before pickup than the "
                            "no-refund window starts (free-cancel hours > no-refund hours).")
    if int(merged["min_lead_minutes"]) >= int(merged["max_advance_days"]) * 1440:
        raise CabAdminError("invalid_setting", "The minimum lead time must be shorter than the booking window.")
    before, after = _diff(s, fields)
    if after:
        _bump(s, user_id)
    db.flush()
    return s, before, after


def _rental_fields(data: dict) -> dict:
    out: dict[str, Any] = {}
    if data.get("hours") is not None:
        if not 1 <= int(data["hours"]) <= 24:
            raise CabAdminError("invalid_package", "Rental hours must be between 1 and 24.")
        out["hours"] = int(data["hours"])
    if data.get("included_km") is not None:
        if not 1 <= int(data["included_km"]) <= 1000:
            raise CabAdminError("invalid_package", "Included km must be between 1 and 1000.")
        out["included_km"] = int(data["included_km"])
    if data.get("sort_order") is not None:
        out["sort_order"] = int(data["sort_order"])
    if data.get("is_active") is not None:
        out["is_active"] = bool(data["is_active"])
    return out


def create_rental_package(db: Session, data: dict, expected_version: int, user_id: int | None):
    s = _lock_version(db, expected_version)
    code = (data.get("code") or "").strip().lower()
    if not _RENTAL_CODE.fullmatch(code):
        raise CabAdminError("invalid_code", "Package code: 2-20 lower-case letters or digits, e.g. 6h60.")
    fields = _rental_fields({"sort_order": 0, "is_active": True, **data})
    if "hours" not in fields or "included_km" not in fields:
        raise CabAdminError("required", "Hours and included km are required.")
    _unique(db, CustomerCabRentalPackage.code, code, message=f"Rental package {code} already exists.")
    row = CustomerCabRentalPackage(code=code, **fields)
    db.add(row)
    _bump(s, user_id)
    db.flush()
    return row, int(s.pricing_version)


def update_rental_package(db: Session, code: str, data: dict, expected_version: int, user_id: int | None):
    s = _lock_version(db, expected_version)
    row = db.scalar(select(CustomerCabRentalPackage).where(CustomerCabRentalPackage.code == code)
                    .with_for_update())
    if row is None:
        raise _not_found("rental package")
    fields = _rental_fields(data)
    if fields.get("is_active") is False and row.is_active:
        others = db.scalar(select(func.count()).where(CustomerCabRentalPackage.is_active.is_(True),
                                                       CustomerCabRentalPackage.code != code))
        if not others:
            raise CabAdminError("last_package", "At least one rental package must stay on sale.", 409)
        if code == pricing.DEFAULT_RENTAL_PACKAGE:
            raise CabAdminError("default_package", f"{code} is the default rental package the booking form "
                                "falls back to, so it cannot be taken off sale.", 409)
    before, after = _diff(row, fields)
    if after:
        _bump(s, user_id)
    db.flush()
    return row, before, after, int(s.pricing_version)


def update_model(db: Session, code: str, data: dict, expected_version: int, user_id: int | None):
    s = _lock_version(db, expected_version)
    row = db.scalar(select(CustomerCabModel).where(CustomerCabModel.code == code).with_for_update())
    if row is None:
        raise _not_found("car model")
    fields: dict[str, Any] = {}
    if data.get("fare_multiplier") is not None:
        mult = Decimal(str(data["fare_multiplier"]))
        if not Decimal("0.5") <= mult <= Decimal("5"):
            raise CabAdminError("invalid_multiplier", "The fare multiplier must be between 0.5 and 5.")
        fields["fare_multiplier"] = mult.quantize(Decimal("0.01"))
    if data.get("is_active") is not None:
        fields["is_active"] = bool(data["is_active"])
    if data.get("sort_order") is not None:
        fields["sort_order"] = int(data["sort_order"])
    if fields.get("is_active") is False and row.is_active:
        others = db.scalar(select(func.count()).where(CustomerCabModel.is_active.is_(True),
                                                       CustomerCabModel.code != code))
        if not others:
            raise CabAdminError("last_model", "At least one car model must stay on sale.", 409)
    before, after = _diff(row, fields)
    if after:
        _bump(s, user_id)
    db.flush()
    return row, before, after, int(s.pricing_version)


def preview(db: Session, criteria: dict, model_code: str | None = None) -> dict:
    """The LIVE quote the customer would get right now, through the same
    ``customer_cab_pricing_service`` functions the customer search and booking
    run. Lead-time and booking-window rules apply as they do for a customer."""
    try:
        if model_code:
            q = pricing.price_trip(db, criteria, model_code, None)
            body = {"trip": pricing.trip_json(q["trip"]),
                    "results": [{**pricing.model_json(q["model"]), "fare": pricing.fare_json(q["fare"])}]}
        else:
            body = pricing.search(db, criteria)
    except pricing.CabPricingError as exc:
        raise CabAdminError("invalid_trip", str(exc), 422) from exc
    body["pricing_version"] = int(pricing.settings_row(db).pricing_version)
    return body
