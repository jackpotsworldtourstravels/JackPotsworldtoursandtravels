"""Emails the Travel Insurance desk sends to a customer.

Four moments reach the customer's inbox: a website purchase (confirmation,
PDF attached), a quotation, a message the admin writes on the email channel,
and a policy the desk issues (PDF attached). Each goes
through ``email_service._send`` — the same SMTP account every other customer
email uses — and never raises: the caller records the outcome on the
enquiry's timeline, so the desk shows what really happened.

WhatsApp and SMS have no provider connected; ``not_connected`` gives the
timeline line for those, so nothing claims a message went out when it did not.
"""
import datetime as dt
import html
from decimal import Decimal

from app.config import settings
from app.services import email_service

BRAND = "JackPots World Tours & Travels"
NAVY = "#0A2540"


def _inr(v) -> str:
    v = Decimal(v or 0)
    whole, frac = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    if head:
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return f"₹{whole}.{frac}"


def _date(d) -> str:
    return d.strftime("%d %b %Y") if isinstance(d, (dt.date, dt.datetime)) else "—"


def _first(name: str) -> str:
    return (name or "there").split()[0]


def _wrap(title: str, inner: str) -> str:
    return f"""<div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;color:{NAVY};">
  <div style="background:{NAVY};color:#fff;padding:18px 24px;border-radius:12px 12px 0 0;">
    <div style="font-size:13px;opacity:.8;">{html.escape(BRAND)}</div>
    <div style="font-size:20px;font-weight:bold;margin-top:4px;">{html.escape(title)}</div>
  </div>
  <div style="border:1px solid #e6e9ef;border-top:none;border-radius:0 0 12px 12px;padding:22px 24px;">
    {inner}
    <hr style="border:none;border-top:1px solid #eee;margin:24px 0 12px;">
    <p style="font-size:12px;color:#888;margin:0;">{html.escape(BRAND)} · Travel Insurance desk.
    Reply to this email and our team will get back to you.</p>
  </div>
</div>"""


def _rows(pairs: list[tuple[str, str]], *, bold_last: bool = False) -> str:
    out = []
    for i, (k, v) in enumerate(pairs):
        strong = bold_last and i == len(pairs) - 1
        style = "font-weight:bold;font-size:16px;border-top:1px solid #e6e9ef;" if strong else ""
        out.append(
            f'<tr><td style="padding:6px 0;color:#5b6b7f;{style}">{html.escape(k)}</td>'
            f'<td style="padding:6px 0;text-align:right;{style}">{html.escape(v)}</td></tr>')
    return f'<table style="width:100%;border-collapse:collapse;font-size:14px;margin:8px 0 16px;">{"".join(out)}</table>'


def _trip(row) -> list[tuple[str, str]]:
    n = row.number_of_travellers or 1
    return [
        ("Enquiry", row.enquiry_reference),
        ("Destination", row.destination or "—"),
        ("Travel dates", f"{_date(row.start_date)} – {_date(row.end_date)}"),
        ("Travellers", f"{n} traveller{'s' if n != 1 else ''}"),
    ]


def send_quotation(row, quote) -> bool:
    subject = f"Your travel insurance quotation {row.enquiry_reference} — {quote.insurer} {quote.plan_name}"
    plan = [("Insurer", quote.insurer), ("Plan", quote.plan_name)]
    if quote.sum_insured:
        plan.append(("Sum insured", quote.sum_insured))
    money = [("Premium", _inr(quote.premium))]
    if Decimal(quote.discount or 0):
        money.append(("Discount", "− " + _inr(quote.discount)))
    money += [("GST (18%)", _inr(quote.gst)), ("Total payable", _inr(quote.total))]
    valid = _date(quote.valid_until)
    note = (f'<p style="background:#f6f8fb;border-radius:8px;padding:12px 14px;white-space:pre-wrap;">'
            f'{html.escape(quote.note)}</p>') if quote.note else ""
    inner = (
        f"<p>Hi {html.escape(_first(row.customer_name))},</p>"
        f"<p>Thank you for your enquiry. Here is the travel insurance quotation our team has prepared for you.</p>"
        f"{_rows(_trip(row))}{_rows(plan)}{_rows(money, bold_last=True)}{note}"
        f"<p>This price is held until <b>{html.escape(valid)}</b>. To go ahead, reply to this email "
        f"and we will share the payment details. Your policy is issued once the payment is received.</p>"
    )
    text = "\n".join([
        f"Hi {_first(row.customer_name)},", "",
        "Here is the travel insurance quotation our team has prepared for you.", "",
        *[f"{k}: {v}" for k, v in _trip(row) + plan + money], "",
        *( [quote.note, ""] if quote.note else [] ),
        f"This price is held until {valid}. To go ahead, reply to this email and we will share "
        "the payment details. Your policy is issued once the payment is received.", "",
        f"— {BRAND}",
    ])
    return email_service._send(row.email, subject, text, _wrap("Your travel insurance quotation", inner))


def send_message(row, body: str) -> bool:
    subject = f"About your travel insurance enquiry {row.enquiry_reference}"
    inner = (f"<p>Hi {html.escape(_first(row.customer_name))},</p>"
             f'<div style="white-space:pre-wrap;line-height:1.5;">{html.escape(body)}</div>')
    text = f"Hi {_first(row.customer_name)},\n\n{body}\n\n— {BRAND}\nEnquiry {row.enquiry_reference}"
    return email_service._send(row.email, subject, text, _wrap(f"Enquiry {row.enquiry_reference}", inner))


def send_policy(row, pdf: bytes, filename: str) -> bool:
    subject = f"Your travel insurance policy {row.policy_number} is issued"
    details = [("Policy number", row.policy_number), ("Insurer", row.insurer or "—"),
               ("Plan", row.plan_name or "—")] + _trip(row)[1:]
    if row.total_premium is not None:
        details.append(("Premium paid", _inr(row.total_premium)))
    inner = (
        f"<p>Hi {html.escape(_first(row.customer_name))},</p>"
        f"<p>Your travel insurance policy is issued. The policy document is attached to this email "
        f"as a PDF — keep it with you while you travel.</p>{_rows(details)}"
        f"<p>For a claim or emergency assistance abroad, use the 24×7 helpline printed on your "
        f"{html.escape(row.insurer or 'insurer')} policy schedule.</p>"
    )
    text = "\n".join([
        f"Hi {_first(row.customer_name)},", "",
        "Your travel insurance policy is issued. The policy document is attached as a PDF.", "",
        *[f"{k}: {v}" for k, v in details], "",
        f"For a claim or emergency assistance abroad, use the 24x7 helpline printed on your "
        f"{row.insurer or 'insurer'} policy schedule.", "", f"— {BRAND}",
    ])
    return email_service._send(row.email, subject, text, _wrap("Your policy is issued", inner),
                               attachments=[(filename, pdf)])


def send_purchase(row, pdf: bytes, filename: str, *, specimen: bool) -> bool:
    """Confirmation for a policy bought on the website, policy PDF attached."""
    subject = f"Your travel insurance is confirmed — booking {row.booking_reference}"
    n = len(row.travellers) or row.number_of_travellers or 1
    details = [("Booking ID", row.booking_reference), ("Policy number", row.policy_number or "—"),
               ("Insurer", row.insurer or "—"), ("Plan", row.plan_name or "—")]
    if row.sum_insured:
        details.append(("Sum insured", row.sum_insured))
    details += [("Destination", row.destination or "—"),
                ("Cover", f"{_date(row.start_date)} – {_date(row.end_date)}"),
                ("Insured", ", ".join(t.full_name for t in row.travellers) or f"{n} traveller{'s' if n != 1 else ''}")]
    money = [("Premium", _inr(row.base_premium))]
    if Decimal(row.discount or 0):
        money.append(("Discount" + (f" ({row.promo_code})" if row.promo_code else ""), "− " + _inr(row.discount)))
    money += [("GST (18%)", _inr(row.gst)), ("Total paid", _inr(row.total_premium))]
    trips = f"{(settings.frontend_base_url or '').rstrip('/')}/my-bookings.html"
    warn_text = ("IMPORTANT: this was a demo booking. The attached document is a SPECIMEN — "
                 "it is not valid for travel, claims or a visa application.")
    warn = (f'<p style="background:#fdecec;border:1px solid #f5b5b5;color:#9b1c1c;border-radius:8px;padding:12px 14px;">'
            f"<b>Demo booking.</b> The attached document is a <b>SPECIMEN</b> — it is not valid for travel, "
            f"claims or a visa application.</p>") if specimen else ""
    inner = (
        f"<p>Hi {html.escape(_first(row.customer_name))},</p>"
        f"<p>Thank you for buying travel insurance with us. Your policy document is attached to this email as a PDF.</p>"
        f"{warn}{_rows(details)}{_rows(money, bold_last=True)}"
        f'<p>You can also download it any time from <a href="{html.escape(trips)}">My Trips</a> when signed in '
        f"with this email address.</p>"
        f"<p>For a claim or emergency assistance abroad, use the 24×7 helpline printed on your "
        f"{html.escape(row.insurer or 'insurer')} policy schedule.</p>"
    )
    text = "\n".join([
        f"Hi {_first(row.customer_name)},", "",
        "Thank you for buying travel insurance with us. Your policy document is attached as a PDF.", "",
        *([warn_text, ""] if specimen else []),
        *[f"{k}: {v}" for k, v in details + money], "",
        f"Download it any time from My Trips: {trips}", "",
        f"For a claim or emergency assistance abroad, use the 24x7 helpline printed on your "
        f"{row.insurer or 'insurer'} policy schedule.", "", f"— {BRAND}",
    ])
    return email_service._send(row.email, subject, text, _wrap("Your travel insurance is confirmed", inner),
                               attachments=[(filename, pdf)])


def outcome(ok: bool, what: str, to: str) -> str:
    """The timeline line for one email attempt."""
    if ok:
        return f"Email delivered to {to}: {what}"
    if not email_service.smtp_configured():
        return f"Email not sent to {to}: {what} — email is not set up on this server (SMTP settings missing)"
    return f"Email not sent to {to}: {what} — the mail server refused or could not be reached (see server log)"


def not_connected(channel: str, what: str) -> str:
    name = {"whatsapp": "WhatsApp", "sms": "SMS"}.get(channel, channel)
    return f"{name} not sent: {what} — {name} is not connected yet"
