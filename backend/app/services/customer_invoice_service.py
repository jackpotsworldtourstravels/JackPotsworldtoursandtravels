"""B2C customer invoice — a downloadable PDF for one of the customer's own
flight bookings.

This is the customer-facing counterpart to ``invoice_service`` (which bills
the B2B ticketing desk against a ``ServiceRequest``). It renders directly from
a ``CustomerBooking`` and the money the customer actually paid, so the two never
share a data model.

HONESTY RULES (the same ones ``invoice_layout`` documents, kept here so this
file stands on its own):

* An invoice is a tax document. We never print an identifier we do not hold.
  The ``GSTIN:`` label prints, but only with the number the traveller supplied
  on ``gst_number``; when they supplied none, the label is simply absent — never
  a placeholder that could be mistaken for a real registration.
* There is no tax engine and no configured CGST/SGST/IGST rates, so taxes are
  shown as the single real figure the booking carries (``taxes``), never split
  into invented components.
* The invoice exists only once money was genuinely captured — see
  ``eligibility`` — so the amounts on it describe a real transaction.
"""
from __future__ import annotations

import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models_customer import CustomerPaymentStatus

#: Matches the portals' navy/orange so a printed invoice looks like the product.
NAVY = colors.HexColor("#0A2E52")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#5A6B80")


# ---------------------------------------------------------------------------
# Eligibility — an invoice documents money that was really captured
# ---------------------------------------------------------------------------
def _enum_value(v) -> str:
    return v.value if hasattr(v, "value") else str(v)


def _captured_total(booking) -> Decimal | None:
    """The captured amount that matches the booking's own total, or ``None``.

    Reads only our own payment rows — never a client status or webhook body —
    exactly as ``eticket_service`` does. A captured payment whose amount and
    currency match the booking total is the one honest basis for an invoice.
    """
    want = Decimal(booking.total_amount or 0)
    if want <= 0:
        return None
    for p in booking.payments or []:
        if _enum_value(p.status) != CustomerPaymentStatus.CAPTURED.value:
            continue
        if (p.currency or "") != (booking.currency or ""):
            continue
        if Decimal(p.amount or 0) == want:
            return want
    return None


def eligibility(booking) -> tuple[bool, str]:
    """``(eligible, reason)``. Eligible only when a matching capture exists.

    ``reason`` is ``eligible`` or ``unpaid``. There is deliberately no invoice
    for a booking that was never paid: there is no transaction to document.
    """
    if _captured_total(booking) is None:
        return False, "unpaid"
    return True, "eligible"


def is_eligible(booking) -> bool:
    return eligibility(booking)[0]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Heading1"], fontSize=18, textColor=NAVY, spaceAfter=2),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=9, textColor=MUTED),
        "h": ParagraphStyle("h", parent=base["Heading2"], fontSize=11, textColor=NAVY, spaceBefore=10, spaceAfter=4),
        "n": ParagraphStyle("n", parent=base["Normal"], fontSize=9),
        "small": ParagraphStyle("sm", parent=base["Normal"], fontSize=7.5, textColor=MUTED),
    }


def _money(value, currency: str) -> str:
    """A real figure with its currency. Only a real Decimal reaches here."""
    return f"{currency} {Decimal(value or 0):,.2f}"


def _kv(rows: list[tuple[str, str]], widths=(40 * mm, 70 * mm)) -> Table:
    t = Table([[k, v or ""] for k, v in rows], colWidths=widths)
    t.setStyle(
        TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("TEXTCOLOR", (0, 0), (0, -1), MUTED),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("LEFTPADDING", (0, 0), (0, -1), 0),
        ])
    )
    return t


def _route(booking) -> str:
    o = booking.origin_city or booking.origin_code or ""
    d = booking.destination_city or booking.destination_code or ""
    return f"{o} → {d}".strip(" →")


def _fare_rows(booking) -> list[tuple[str, Decimal]]:
    """Only the charges that are actually non-zero on this booking, plus the
    total. A line printed at 0.00 would assert a charge was levied and came to
    nothing; omitting it says, truthfully, that it did not apply."""
    candidates = [
        ("Base fare", booking.base_fare),
        ("Taxes & surcharges", booking.taxes),
        ("Seat charges", booking.seat_charges),
        ("Baggage", booking.baggage_total),
        ("Meals", booking.meal_total),
        ("Service charges", booking.service_total),
    ]
    rows = [(label, Decimal(val or 0)) for label, val in candidates if Decimal(val or 0) != 0]
    discount = Decimal(booking.discount or 0)
    if discount != 0:
        rows.append(("Discount", -discount))
    return rows


def bill_to_rows(booking) -> list[tuple[str, str]]:
    """The billed-to lines for the invoice.

    GSTIN appears ONLY when the traveller supplied one, and then exactly as
    supplied — never a placeholder, an "N/A" or an invented registration.
    Exposed at module level so this honesty invariant is directly testable
    without parsing the rendered PDF."""
    gst = booking.gst
    if not gst:
        return [("GST invoice", "Not requested for this booking")]
    rows: list[tuple[str, str]] = []
    if gst.get("company_name"):
        rows.append(("Company", gst["company_name"]))
    rows.append(("GSTIN", gst["gst_number"]))
    if gst.get("company_address"):
        rows.append(("Address", gst["company_address"]))
    if gst.get("company_email"):
        rows.append(("Email", gst["company_email"]))
    if gst.get("company_contact"):
        rows.append(("Contact", gst["company_contact"]))
    return rows


def build_invoice(booking) -> tuple[bytes, str]:
    """Render the customer invoice PDF. Returns ``(bytes, filename)``.

    The caller has already confirmed ownership and ``eligibility``; this only
    renders. GST details print only when the traveller supplied them.
    """
    st = _styles()
    cur = booking.currency or "INR"
    story: list = []

    story.append(Paragraph("Tax Invoice", st["title"]))
    story.append(Paragraph("JackPots World · Tours &amp; Travels", st["sub"]))
    story.append(Spacer(1, 8))

    pnr = (booking.pnr or "").strip()
    meta = [
        ("Booking reference", booking.booking_ref),
        ("PNR", pnr or "To be issued on ticketing"),
        ("Booking date", booking.created_at.strftime("%d %b %Y") if booking.created_at else ""),
        ("Status", _enum_value(booking.status).title()),
    ]
    story.append(_kv(meta))
    story.append(Spacer(1, 6))

    # Bill-to — the traveller's own GST details, only if they supplied them.
    gst = booking.gst  # model property: None unless gst_number present
    story.append(Paragraph("Billed to", st["h"]))
    story.append(_kv(bill_to_rows(booking)))
    story.append(Spacer(1, 6))

    # Journey
    story.append(Paragraph("Journey", st["h"]))
    jrows = [
        ("Route", _route(booking)),
        ("Airline / flight", " ".join(x for x in [booking.airline, booking.flight_number] if x)),
        ("Travel date", booking.travel_date.strftime("%d %b %Y") if booking.travel_date else ""),
        ("Cabin", (booking.cabin_class or "").title()),
    ]
    story.append(_kv(jrows))
    story.append(Spacer(1, 8))

    # Fare breakdown
    story.append(Paragraph("Fare breakdown", st["h"]))
    body = [[label, _money(amt, cur)] for label, amt in _fare_rows(booking)]
    body.append(["Total paid", _money(booking.total_amount, cur)])
    tbl = Table([["Charge", "Amount"]] + body, colWidths=(110 * mm, 50 * mm))
    tbl.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#F4F6FA")]),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EEF2F8")),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(tbl)
    story.append(Spacer(1, 6))

    # Payment line — the real capture that makes this an invoice.
    captured = _captured_total(booking)
    pay = next(
        (p for p in (booking.payments or [])
         if _enum_value(p.status) == CustomerPaymentStatus.CAPTURED.value),
        None,
    )
    if pay is not None:
        prow = [
            ("Payment method", (getattr(pay, "method", "") or "").upper()),
            ("Paid on", pay.created_at.strftime("%d %b %Y, %I:%M %p") if getattr(pay, "created_at", None) else ""),
            ("Amount captured", _money(captured, cur)),
            ("Reference", getattr(pay, "provider_reference", "") or ""),
        ]
        story.append(Paragraph("Payment", st["h"]))
        story.append(_kv(prow))
        story.append(Spacer(1, 8))

    if not gst:
        story.append(Paragraph(
            "No GST registration was supplied for this booking, so no GSTIN or "
            "tax-component breakup is shown. Taxes &amp; surcharges are the "
            "consolidated statutory charges collected by the airline.",
            st["small"],
        ))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, title=f"Invoice {booking.booking_ref}", pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
    )
    doc.build(story)
    return buf.getvalue(), f"invoice-{booking.booking_ref}.pdf"
