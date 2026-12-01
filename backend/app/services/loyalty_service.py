"""Loyalty & Rewards — DEMO points programme (Feature 3).

Everything here deals in DEMO points. Points are never money, never a redeemable
balance, and this module never reads or writes a price, a payment or a refund.
``redemption_preview`` is exactly that — a preview — there is no function that
converts points into money or a discount applied to a real booking.

The tier is DERIVED from lifetime points (:func:`tier_for`), so it is always
consistent with the points and there is no second column to keep in step.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models_customer import Customer, LoyaltyLedgerEntry, LoyaltyMember


#: (name, lifetime-points threshold) ascending. Demo thresholds.
TIERS: list[tuple[str, int]] = [
    ("Silver", 0),
    ("Gold", 10_000),
    ("Platinum", 30_000),
]

#: Demo earn rate: points per ₹100 of an eligible demo booking.
EARN_PER_100 = 5
#: The one-time demo welcome bonus on joining.
WELCOME_BONUS = 500

#: Demo redemption options shown as a PREVIEW only — no redemption moves money.
REWARDS = [
    ("₹500 off your next stay", 1_000),
    ("Complimentary breakfast", 600),
    ("Late checkout until 2 PM", 300),
    ("Room upgrade (subject to availability)", 1_500),
]


def tier_for(lifetime_points: int) -> dict:
    """Derive the tier, the next tier and progress toward it from lifetime points."""
    lp = max(0, int(lifetime_points or 0))
    current = TIERS[0]
    nxt = None
    for i, (name, thr) in enumerate(TIERS):
        if lp >= thr:
            current = (name, thr)
            nxt = TIERS[i + 1] if i + 1 < len(TIERS) else None
    if nxt is None:
        return {"tier": current[0], "next_tier": None,
                "points_to_next": 0, "progress_pct": 100}
    span = nxt[1] - current[1]
    done = lp - current[1]
    pct = int(round(100 * done / span)) if span else 100
    return {"tier": current[0], "next_tier": nxt[0],
            "points_to_next": max(0, nxt[1] - lp), "progress_pct": max(0, min(100, pct))}


def _append(db: Session, member: LoyaltyMember, delta: int, kind: str,
            description: str, reference: str | None) -> LoyaltyLedgerEntry:
    """Apply a demo points change and record the running balance truthfully."""
    member.points_balance = max(0, member.points_balance + delta)
    if delta > 0:
        member.lifetime_points += delta
    entry = LoyaltyLedgerEntry(
        member=member, delta=delta, kind=kind, description=description,
        reference=reference, balance_after=member.points_balance,
    )
    db.add(entry)
    return entry


def get_member(db: Session, customer_id: int) -> LoyaltyMember | None:
    return db.execute(
        select(LoyaltyMember).where(LoyaltyMember.customer_id == customer_id)
    ).scalar_one_or_none()


def provision(db: Session, customer: Customer) -> LoyaltyMember:
    """Get the customer's membership, creating a DEMO one on first visit.

    A brand-new member starts with a demo welcome bonus and two sample demo
    earn entries (a past demo stay and a demo flight), so the Rewards screen is
    populated and clearly shows "points earned on eligible demo bookings" — all
    simulated, none tied to a real booking or payment.
    """
    member = get_member(db, customer.customer_id)
    if member is not None:
        return member
    member = LoyaltyMember(customer_id=customer.customer_id, points_balance=0, lifetime_points=0)
    db.add(member)
    try:
        db.flush()  # assign member_id for the ledger FK; may hit uq_loyalty_member_customer
        _append(db, member, WELCOME_BONUS, "welcome", "Welcome bonus (demo)", None)
        _append(db, member, 625, "earn", "Demo stay — Taj Palace, Hyderabad", "DEMO-STAY-1001")
        _append(db, member, 410, "earn", "Demo flight — HYD → GOA", "DEMO-FLT-2002")
        db.commit()
    except IntegrityError:
        # A concurrent first-visit request won the race and created the one
        # membership. Roll our half-built member back and return theirs, so the
        # welcome bonus is awarded exactly once — never duplicated.
        db.rollback()
        existing = get_member(db, customer.customer_id)
        if existing is None:
            raise
        return existing
    db.refresh(member)
    return member


def history(db: Session, member: LoyaltyMember, limit: int = 50) -> list[LoyaltyLedgerEntry]:
    return list(db.execute(
        select(LoyaltyLedgerEntry)
        .where(LoyaltyLedgerEntry.member_id == member.member_id)
        .order_by(LoyaltyLedgerEntry.entry_id.desc())
        .limit(limit)
    ).scalars())


def _entry_by_reference(db: Session, member_id: int, reference: str) -> LoyaltyLedgerEntry | None:
    """The member's existing ledger entry for this reference, if any."""
    return db.execute(
        select(LoyaltyLedgerEntry).where(
            LoyaltyLedgerEntry.member_id == member_id,
            LoyaltyLedgerEntry.reference == reference,
        )
    ).scalar_one_or_none()


def simulate_earn(db: Session, member: LoyaltyMember, amount_inr: int,
                  reference: str | None = None) -> LoyaltyLedgerEntry:
    """DEMO: award points for a hypothetical eligible booking amount.

    This is a simulation for the demo — it is NOT wired to any real booking,
    payment or refund, and it moves no money. ``amount_inr`` is a plain integer
    the demo UI supplies; points = (amount // 100) * EARN_PER_100.
    """
    amt = max(0, min(int(amount_inr or 0), 10_000_000))
    pts = (amt // 100) * EARN_PER_100
    desc = f"Demo earn on ₹{amt:,} booking"
    # Idempotent on the (optional) reference: a retried or duplicated request
    # carrying the same reference must not earn twice. The pre-check handles the
    # ordinary sequential retry; the unique index uq_loyalty_ledger_member_ref is
    # the database-level guard for a true race — on a conflict we roll back our
    # entry and return the one the winner wrote. A reference-less call (reference
    # is None) is a plain demo action with no idempotency key and may repeat.
    if reference:
        existing = _entry_by_reference(db, member.member_id, reference)
        if existing is not None:
            return existing
    entry = _append(db, member, pts, "earn", desc, reference)
    if reference:
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            db.refresh(member)
            existing = _entry_by_reference(db, member.member_id, reference)
            if existing is not None:
                return existing
            raise
    return entry


def redemption_preview(balance: int) -> list[dict]:
    """A PREVIEW of what demo points could unlock — never an actual redemption."""
    return [
        {"title": title, "points": pts, "can_redeem": balance >= pts}
        for (title, pts) in REWARDS
    ]


def summary(db: Session, customer: Customer) -> dict:
    member = provision(db, customer)
    t = tier_for(member.lifetime_points)
    return {
        "is_demo": True,
        "member_since": member.joined_at,
        "points_balance": member.points_balance,
        "lifetime_points": member.lifetime_points,
        **t,
        "earn_per_100": EARN_PER_100,
        "rewards": redemption_preview(member.points_balance),
    }
