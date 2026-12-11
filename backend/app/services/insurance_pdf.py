"""The travel-insurance policy summary PDF — one A4 page built from an enquiry row.

WHAT THIS DOCUMENT IS, AND IS NOT
It is JackPots World's summary of a policy it arranged: who is insured, for
which trip, under which insurer's plan, and what was paid. The insurer's own
policy schedule and wording are the legal documents, and the page says so.

When the desk has uploaded the insurer's PDF, customers and admins get THAT
file instead (see ``insurance_service.policy_pdf``); this summary is what a
website purchase gets while no insurer API is connected.

SPECIMEN WATERMARK
A purchase paid through the demo checkout (``payment_reference`` starting with
``pay_demo_``) took no money and has no policy with any insurer. Its summary is
stamped SPECIMEN on every page, with a line saying it is not valid for travel
or a visa application. The stamp disappears by itself once real payments are
taken, because their references will not carry that prefix.

Nothing here invents a fact: no helpline numbers, no policy wording, no
insurer registration numbers. Absent values print as a dash.
"""
from __future__ import annotations

import io
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.config import settings
from app.models_v2 import InsuranceEnquiry

INK = colors.HexColor("#1A1A1A")
MUTED = colors.HexColor("#5A5A5A")
GOLD = colors.HexColor("#B8892B")
LINE = colors.HexColor("#D0D0D0")
HEAD_BG = colors.HexColor("#F4F4F4")
RED = colors.HexColor("#B42318")
USABLE = 186 * mm
LOGO = (Path(__file__).resolve().parents[3]
        / "frontend" / "assets" / "images" / "jackpots-logo-full.png")

METHODS = {"upi": "UPI", "card": "Card", "netbanking": "Net banking", "wallet": "Wallet",
           "bank_transfer": "Bank transfer", "cash": "Cash", "payment_link": "Payment link"}
GENDERS = {"M": "Male", "F": "Female", "Other": "Other"}


def is_specimen(row: InsuranceEnquiry) -> bool:
    return (row.payment_reference or "").startswith("pay_demo_")


def _e(v) -> str:
    """Escape for reportlab's mini-markup; blank values print as a dash."""
    if v is None or v == "":
        return "—"
    return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _inr(v) -> str:
    if v is None:
        return "—"
    return "Rs. " + f"{Decimal(v):,.2f}"


def _d(v) -> str:
    return v.strftime("%d %b %Y") if v else "—"


def _styles() -> dict:
    base = getSampleStyleSheet()
    mk = lambda name, **kw: ParagraphStyle(name, parent=base["Normal"], **kw)  # noqa: E731
    return {
        "title": mk("title", fontName="Helvetica-Bold", fontSize=16, textColor=INK, leading=20),
        "sub": mk("sub", fontSize=8.5, textColor=MUTED, leading=11),
        "h": mk("h", fontName="Helvetica-Bold", fontSize=10, textColor=INK, leading=13, spaceAfter=2),
        "label": mk("label", fontSize=8, textColor=MUTED, leading=10.5),
        "value": mk("value", fontName="Helvetica-Bold", fontSize=9, textColor=INK, leading=12),
        "cell": mk("cell", fontSize=8, textColor=INK, leading=10),
        "cellh": mk("cellh", fontName="Helvetica-Bold", fontSize=7.6, textColor=INK, leading=10),
        "body": mk("body", fontSize=8, textColor=INK, leading=11),
        "warn": mk("warn", fontName="Helvetica-Bold", fontSize=8.5, textColor=RED, leading=11, alignment=1),
        "num": mk("num", fontSize=8, textColor=INK, leading=11, alignment=2),
        "right": mk("right", fontName="Helvetica-Bold", fontSize=9, textColor=INK, leading=12, alignment=2),
    }


def _rule(color=GOLD, thickness=0.9, before=3, after=6):
    return HRFlowable(width="100%", thickness=thickness, color=color, spaceBefore=before, spaceAfter=after)


def _facts(st, pairs, cols=3) -> Table:
    """Label-over-value cells, ``cols`` to a row."""
    cells = [[Paragraph(_e(label).upper(), st["label"]), Paragraph(_e(value), st["value"])] if label else ["", ""]
             for label, value in pairs]
    rows = []
    for i in range(0, len(cells), cols):
        chunk = cells[i:i + cols]
        chunk += [["", ""]] * (cols - len(chunk))
        rows.append([_stack(c) for c in chunk])
    t = Table(rows, colWidths=[USABLE / cols] * cols)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _stack(pair) -> Table:
    t = Table([[pair[0]], [pair[1]]])
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return t


def _section(st, title: str, body) -> KeepTogether:
    return KeepTogether([Paragraph(title, st["h"]), _rule(before=0, after=5), body, Spacer(1, 8)])


def _header(st, row: InsuranceEnquiry) -> list:
    logo = (Image(str(LOGO), width=30 * mm, height=30 * mm, kind="proportional")
            if LOGO.exists() else Paragraph(_e(settings.company_legal_name or "JackPots World Tours & Travels"), st["h"]))
    title = [Paragraph("Travel Insurance — Policy Summary", st["title"]),
             Paragraph("Issued by JackPots World Tours &amp; Travels for the policy arranged below.", st["sub"])]
    top = Table([[logo, title]], colWidths=(36 * mm, USABLE - 36 * mm))
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    band = Table([[
        Paragraph(f"Policy No: {_e(row.policy_number)}", st["value"]),
        Paragraph(f"Booking ID: {_e(row.booking_reference or row.enquiry_reference)}", st["value"]),
        Paragraph(f"Issued: {_d(row.issued_at)}", st["right"]),
    ]], colWidths=(USABLE * 0.42, USABLE * 0.34, USABLE * 0.24))
    band.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    out = [top, _rule(thickness=1.1, before=4, after=3), band, _rule(color=LINE, thickness=0.7, before=3, after=8)]
    if is_specimen(row):
        box = Table([[Paragraph(
            "SPECIMEN — demo booking. No premium was collected and no policy exists with the insurer. "
            "Not valid for travel, claims or a visa application.", st["warn"])]], colWidths=(USABLE,))
        box.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, RED), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        out += [box, Spacer(1, 10)]
    return out


def _travellers(st, row: InsuranceEnquiry) -> Table:
    head = ["#", "Insured person", "Date of birth", "Gender", "Passport", "Nominee", "Pre-existing condition"]
    data = [[Paragraph(h, st["cellh"]) for h in head]]
    for i, t in enumerate(row.travellers, 1):
        nominee = t.nominee_name and f"{t.nominee_name}{f' ({t.nominee_relation})' if t.nominee_relation else ''}"
        data.append([Paragraph(str(i), st["cell"]), Paragraph(_e(t.full_name), st["cell"]),
                     Paragraph(_d(t.date_of_birth), st["cell"]), Paragraph(_e(GENDERS.get(t.gender, t.gender)), st["cell"]),
                     Paragraph(_e(t.passport_number), st["cell"]), Paragraph(_e(nominee), st["cell"]),
                     Paragraph("Declared" if t.pre_existing_condition else "None declared", st["cell"])])
    if len(data) == 1:
        data.append([Paragraph("Traveller details have not been recorded.", st["cell"])] + [""] * 6)
    w = USABLE
    t = Table(data, colWidths=(w * .05, w * .22, w * .13, w * .09, w * .12, w * .22, w * .17), repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG), ("GRID", (0, 0), (-1, -1), 0.5, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _premium(st, row: InsuranceEnquiry) -> Table:
    lines = [("Premium", _inr(row.base_premium))]
    if row.discount:
        lines.append((f"Discount{f' ({row.promo_code})' if row.promo_code else ''}", "- " + _inr(row.discount)))
    lines += [("GST (18%)", _inr(row.gst)), ("Total paid", _inr(row.total_premium))]
    data = [[Paragraph(_e(a), st["value"] if i == len(lines) - 1 else st["body"]),
             Paragraph(_e(b), st["right"] if i == len(lines) - 1 else st["num"])]
            for i, (a, b) in enumerate(lines)]
    t = Table(data, colWidths=(USABLE * 0.5, USABLE * 0.5))
    t.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEABOVE", (0, -1), (-1, -1), 0.7, LINE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def _watermark(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica-Bold", 72)
    canvas.setFillColor(colors.Color(0.71, 0.14, 0.09, alpha=0.08))
    canvas.translate(A4[0] / 2, A4[1] / 2)
    canvas.rotate(35)
    canvas.drawCentredString(0, 0, "SPECIMEN")
    canvas.restoreState()


def _footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(MUTED)
    canvas.drawString(12 * mm, 8 * mm, "Computer-generated summary. The insurer's policy schedule and wording govern the cover.")
    canvas.drawRightString(A4[0] - 12 * mm, 8 * mm, f"Page {doc.page}")
    canvas.restoreState()


def render(row: InsuranceEnquiry) -> bytes:
    """The summary PDF for an enquiry that has a policy number."""
    st = _styles()
    days = (row.end_date - row.start_date).days + 1
    story = _header(st, row)
    story.append(_section(st, "Plan", _facts(st, [
        ("Insurer", row.insurer), ("Plan", row.plan_name), ("Medical cover", row.sum_insured),
        ("Trip type", "Annual multi-trip" if row.trip_type == "annual" else "Single trip"),
        ("Plan type", "Student" if row.plan_type == "student" else "Regular"), ("Status", row.status.title()),
    ])))
    story.append(_section(st, "Trip", _facts(st, [
        ("Destination", row.destination), ("Cover starts", _d(row.start_date)), ("Cover ends", _d(row.end_date)),
        ("Duration", f"{days} day{'s' if days != 1 else ''}"), ("Travellers", row.number_of_travellers), ("", ""),
    ])))
    story.append(_section(st, "Insured persons", _travellers(st, row)))
    story.append(_section(st, "Premium", _premium(st, row)))
    story.append(_section(st, "Payment and contact", _facts(st, [
        ("Paid by", METHODS.get(row.payment_method, row.payment_method)), ("Payment reference", row.payment_reference),
        ("Paid on", _d(row.paid_at)), ("Policyholder", row.customer_name), ("Email", row.email), ("Mobile", row.mobile_number),
    ])))
    story.append(_section(st, "Good to know", Paragraph(
        "Carry this summary and the insurer's policy schedule when you travel. In a medical emergency abroad, "
        "call the 24x7 assistance number printed on the insurer's policy schedule or e-card before going to "
        "hospital where you can, and keep every bill and report for the claim. For changes or cancellation, "
        "contact JackPots World Tours &amp; Travels with your Booking ID.", st["body"])))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=16 * mm, title=f"Policy summary {row.policy_number or row.enquiry_reference}",
                            author="JackPots World Tours & Travels")
    specimen = is_specimen(row)

    def on_page(canvas, d):
        if specimen:
            _watermark(canvas, d)
        _footer(canvas, d)

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
