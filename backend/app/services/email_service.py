import datetime
import html
import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

logger = logging.getLogger("jackpots.email")


def smtp_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from_email)


def _send(to_email: str, subject: str, text_body: str, html_body: str, *,
          attachments: list[tuple[str, bytes]] | None = None) -> bool:
    """Sends one email over SMTP. Returns True on success, False on any failure —
    callers must never let email delivery problems block the request itself
    (e.g. password reset still has to respond generically either way).

    ``attachments`` is a list of ``(filename, pdf_bytes)``; only PDFs are sent."""
    if not smtp_configured():
        logger.warning("SMTP not configured (smtp_host/smtp_from_email unset) — skipping email to %s.", to_email)
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    message["To"] = to_email
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    for filename, data in attachments or ():
        message.add_attachment(data, maintype="application", subtype="pdf", filename=filename)

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except Exception:
        logger.exception("Failed to send email to %s.", to_email)
        return False


def send_password_reset_email(to_email: str, reset_link: str, expire_minutes: int) -> bool:
    subject = "Reset your JackPots World Tours & Travels password"
    text_body = (
        f"We received a request to reset your password.\n\n"
        f"Reset it here: {reset_link}\n\n"
        f"This link expires in {expire_minutes} minutes and can only be used once. "
        f"If you didn't request this, you can safely ignore this email."
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:480px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">Reset your password</h2>
      <p>We received a request to reset your JackPots World Tours &amp; Travels password.</p>
      <p style="margin:28px 0;">
        <a href="{reset_link}" style="background:#FF4D4D; color:#fff; padding:12px 24px; border-radius:100px; text-decoration:none; font-weight:bold;">
          Reset Password
        </a>
      </p>
      <p style="font-size:13px; color:#666;">
        This link expires in {expire_minutes} minutes and can only be used once.
        If you didn't request this, you can safely ignore this email.
      </p>
    </div>
    """
    return _send(to_email, subject, text_body, html_body)


def send_admin_customer_email(to_email: str, subject: str, body: str) -> bool:
    """An admin-composed message to ONE customer (Stage 3 M2.2).

    Reuses ``_send`` — no second SMTP path. The admin's plain-text ``body`` is
    sent as the text part and HTML-escaped into a minimal wrapper for the HTML
    part. Returns True on delivery, False on any SMTP failure (``_send`` never
    raises), so the caller maps a False to a 502 and audits the failure."""
    safe = html.escape(body).replace("\n", "<br>")
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <div style="white-space:pre-wrap;">{safe}</div>
      <hr style="border:none; border-top:1px solid #eee; margin:24px 0;">
      <p style="font-size:12px; color:#888;">JackPots World Tours &amp; Travels</p>
    </div>
    """
    return _send(to_email, subject, body, html_body)


#: Where a landing-page contact form submission is delivered. Not a Settings
#: field because it is not an operator-configurable deployment knob like
#: smtp_host — it is the one fixed inbox this business reads enquiries from.
CONTACT_FORM_RECIPIENT = "jackpotsworldtours.travels@gmail.com"


def send_contact_form_email(name: str, from_email: str, subject: str | None, message: str) -> bool:
    """Relays a landing-page "Contact us" submission to the business inbox.

    `reply_to` is set to the visitor's own address so replying from the inbox
    goes straight back to them, without exposing that address as the
    envelope/From (which some receiving servers would flag as spoofing)."""
    mail_subject = f"Website enquiry: {subject}" if subject else f"Website enquiry from {name}"
    text_body = (
        f"New message from the website contact form.\n\n"
        f"Name: {name}\n"
        f"Email: {from_email}\n"
        f"Subject: {subject or '(none)'}\n\n"
        f"Message:\n{message}"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">New website enquiry</h2>
      <p><strong>Name:</strong> {html.escape(name)}</p>
      <p><strong>Email:</strong> {html.escape(from_email)}</p>
      <p><strong>Subject:</strong> {html.escape(subject) if subject else '(none)'}</p>
      <p style="white-space:pre-wrap; border-left:3px solid #FF4D4D; padding-left:12px; margin-top:20px;">
        {html.escape(message)}
      </p>
    </div>
    """
    return _send_with_reply_to(CONTACT_FORM_RECIPIENT, mail_subject, text_body, html_body, reply_to=from_email)


def send_newsletter_signup_email(subscriber_email: str) -> bool:
    """Relays a landing-page newsletter signup to the business inbox.

    There is no subscriber-list table yet, so this is the record of the
    signup for now — same as the contact form, `reply_to` is the visitor's
    own address."""
    subject = "New newsletter subscriber"
    text_body = f"{subscriber_email} subscribed to the newsletter from the website."
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">New newsletter subscriber</h2>
      <p><strong>{html.escape(subscriber_email)}</strong> subscribed from the website footer.</p>
    </div>
    """
    return _send_with_reply_to(CONTACT_FORM_RECIPIENT, subject, text_body, html_body, reply_to=subscriber_email)


def send_hotel_group_enquiry_email(enquiry) -> bool:
    """Relays a landing-page Group Deals enquiry to the business inbox.

    Takes the validated schema object rather than a dozen arguments: every
    field on it belongs in the mail, so a signature listing them again would
    be a second place to forget one."""
    subject = f"Group hotel enquiry: {enquiry.destination} ({enquiry.rooms} rooms)"
    nights = (enquiry.check_out - enquiry.check_in).days
    lines = [
        f"Destination: {enquiry.destination}",
        f"Check-in: {enquiry.check_in}",
        f"Check-out: {enquiry.check_out}  ({nights} night{'s' if nights != 1 else ''})",
        f"Rooms: {enquiry.rooms}",
        f"Expected guests: {enquiry.guests}",
        "",
        f"Name: {enquiry.name}",
        f"Email: {enquiry.email}",
        f"Phone: {enquiry.phone}",
        f"Company: {enquiry.company or '(none)'}",
        "",
        f"Special requests:\n{enquiry.notes or '(none)'}",
    ]
    text_body = "New group hotel enquiry from the website.\n\n" + "\n".join(lines)

    def row(label, value):
        return (f'<tr><td style="padding:4px 14px 4px 0; color:#666;">{html.escape(label)}</td>'
                f'<td style="padding:4px 0;"><strong>{html.escape(str(value))}</strong></td></tr>')

    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">New group hotel enquiry</h2>
      <table style="border-collapse:collapse; font-size:14px;">
        {row('Destination', enquiry.destination)}
        {row('Check-in', enquiry.check_in)}
        {row('Check-out', f"{enquiry.check_out} ({nights} night{'s' if nights != 1 else ''})")}
        {row('Rooms', enquiry.rooms)}
        {row('Expected guests', enquiry.guests)}
      </table>
      <h3 style="margin-top:24px; color:#0A2540;">Contact</h3>
      <table style="border-collapse:collapse; font-size:14px;">
        {row('Name', enquiry.name)}
        {row('Email', enquiry.email)}
        {row('Phone', enquiry.phone)}
        {row('Company', enquiry.company or '(none)')}
      </table>
      <h3 style="margin-top:24px; color:#0A2540;">Special requests</h3>
      <p style="white-space:pre-wrap; border-left:3px solid #FF4D4D; padding-left:12px;">
        {html.escape(enquiry.notes) if enquiry.notes else '(none)'}
      </p>
    </div>
    """
    return _send_with_reply_to(CONTACT_FORM_RECIPIENT, subject, text_body, html_body,
                               reply_to=str(enquiry.email))


def send_gaming_tour_enquiry_email(reference: str, enquiry) -> bool:
    """A heads-up to the business inbox when a Gaming Tour enquiry lands.

    UNLIKE `send_hotel_group_enquiry_email`, this is not the enquiry's only
    record — gaming_tour_enquiry_service.create() has already committed the
    row before this is called, so a failed send (SMTP down, rate-limited)
    never loses the enquiry. The Admin queue and its dashboard badge are the
    reliable notification; this is a courtesy on top of them, which is why
    the router does not fail the request over its return value."""
    subject = f"New gaming tour enquiry: {reference} ({enquiry.from_airport} → {enquiry.to_airport})"
    lines = [
        f"Reference: {reference}",
        f"Route: {enquiry.from_airport} -> {enquiry.to_airport}",
        f"Travel date/time: {enquiry.travel_datetime}",
        f"Nights: {enquiry.number_of_nights}",
        f"Casino preference: {enquiry.casino_type}",
        "",
        f"Name: {enquiry.name}",
        f"Email: {enquiry.email}",
        f"Mobile: {enquiry.mobile}",
    ]
    text_body = "New gaming tour enquiry from the website.\n\n" + "\n".join(lines)

    def row(label, value):
        return (f'<tr><td style="padding:4px 14px 4px 0; color:#666;">{html.escape(label)}</td>'
                f'<td style="padding:4px 0;"><strong>{html.escape(str(value))}</strong></td></tr>')

    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">New gaming tour enquiry — {html.escape(reference)}</h2>
      <table style="border-collapse:collapse; font-size:14px;">
        {row('Route', f"{enquiry.from_airport} → {enquiry.to_airport}")}
        {row('Travel date/time', enquiry.travel_datetime)}
        {row('Nights', enquiry.number_of_nights)}
        {row('Casino preference', enquiry.casino_type)}
      </table>
      <h3 style="margin-top:24px; color:#0A2540;">Contact</h3>
      <table style="border-collapse:collapse; font-size:14px;">
        {row('Name', enquiry.name)}
        {row('Email', enquiry.email)}
        {row('Mobile', enquiry.mobile)}
      </table>
    </div>
    """
    return _send_with_reply_to(CONTACT_FORM_RECIPIENT, subject, text_body, html_body,
                               reply_to=str(enquiry.email))


def send_tour_package_enquiry_email(reference: str, enquiry) -> bool:
    """A heads-up to the business inbox when a Tour Package enquiry lands.

    UNLIKE `send_hotel_group_enquiry_email`, this is not the enquiry's only
    record — tour_package_enquiry_service.create() has already committed the
    row before this is called, so a failed send never loses the enquiry. The
    stored row is the reliable copy; this is a courtesy on top of it, which is
    why the router does not fail the request over its return value."""
    subject = f"New Tour Package Enquiry – {enquiry.package_name}"
    date_str = enquiry.preferred_travel_date.isoformat() if enquiry.preferred_travel_date else "not decided yet"
    travellers = str(enquiry.number_of_travellers) if enquiry.number_of_travellers else "not specified"
    lines = [
        "NEW TOUR PACKAGE ENQUIRY",
        "-" * 32,
        "",
        f"Customer Name: {enquiry.name}",
        f"Email: {enquiry.email}",
        f"Mobile: {enquiry.mobile}",
        "",
        f"Tour Package: {enquiry.package_name}",
        f"Preferred Travel Date: {date_str}",
        f"Number of Travellers: {travellers}",
        "",
        "Customer Message:",
        enquiry.message,
        "",
        "-" * 32,
        "Source: B2C Website",
        "Enquiry Type: Tour Package – Enquire About Dates",
        f"Reference: {reference}",
        f"Received At: {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "Please contact the customer regarding availability, pricing and booking details.",
    ]
    text_body = "\n".join(lines)

    def row(label, value):
        return (f'<tr><td style="padding:4px 14px 4px 0; color:#666;">{html.escape(label)}</td>'
                f'<td style="padding:4px 0;"><strong>{html.escape(str(value))}</strong></td></tr>')

    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">New Tour Package Enquiry — {html.escape(reference)}</h2>
      <table style="border-collapse:collapse; font-size:14px;">
        {row('Tour Package', enquiry.package_name)}
        {row('Preferred Travel Date', date_str)}
        {row('Number of Travellers', travellers)}
        {row('Name', enquiry.name)}
        {row('Email', enquiry.email)}
        {row('Mobile', enquiry.mobile)}
      </table>
      <p style="white-space:pre-wrap; border-left:3px solid #FF4D4D; padding-left:12px; margin-top:20px;">
        {html.escape(enquiry.message)}
      </p>
      <p style="color:#666; font-size:12px; margin-top:20px;">Source: B2C Website &middot; Enquiry Type: Tour Package</p>
    </div>
    """
    return _send_with_reply_to(CONTACT_FORM_RECIPIENT, subject, text_body, html_body,
                               reply_to=str(enquiry.email))


def _send_with_reply_to(to_email: str, subject: str, text_body: str, html_body: str, reply_to: str) -> bool:
    if not settings.smtp_host or not settings.smtp_from_email:
        logger.warning("SMTP not configured (smtp_host/smtp_from_email unset) — skipping email to %s.", to_email)
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{settings.smtp_from_name} <{settings.smtp_from_email}>"
    message["To"] = to_email
    message["Reply-To"] = reply_to
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            if settings.smtp_use_tls:
                server.starttls()
            if settings.smtp_username and settings.smtp_password:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except Exception:
        logger.exception("Failed to send email to %s.", to_email)
        return False


def send_otp_email(to_email: str, otp_code: str, expire_minutes: int) -> bool:
    subject = "Your JackPots Partner Portal verification code"
    text_body = (
        f"Your verification code is: {otp_code}\n\n"
        f"This code expires in {expire_minutes} minutes. "
        f"If you didn't request this, you can safely ignore this email."
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:480px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">Your verification code</h2>
      <p>Use this code to continue signing in to the JackPots Partner Portal.</p>
      <p style="margin:28px 0; font-size:32px; font-weight:800; letter-spacing:.15em; color:#0A2540;">
        {otp_code}
      </p>
      <p style="font-size:13px; color:#666;">
        This code expires in {expire_minutes} minutes.
        If you didn't request this, you can safely ignore this email.
      </p>
    </div>
    """
    return _send(to_email, subject, text_body, html_body)


# ---------------------------------------------------------------------------
# Visa Service (manual enquiry desk). Both kinds of message are courtesies on
# top of rows that are already committed — a failed send never loses an
# enquiry, a status change or an upload, so callers never fail on the result.
# ---------------------------------------------------------------------------
def _visa_desk_inbox() -> str:
    return settings.visa_desk_email or CONTACT_FORM_RECIPIENT


def _visa_rows_html(rows: list[tuple[str, str]]) -> str:
    return "".join(
        f'<tr><td style="padding:4px 14px 4px 0; color:#666;">{html.escape(k)}</td>'
        f'<td style="padding:4px 0;"><strong>{html.escape(str(v))}</strong></td></tr>'
        for k, v in rows
    )


def send_visa_desk_alert(subject: str, heading: str, rows: list[tuple[str, str]],
                         *, reply_to: str | None = None, admin_link: str | None = None) -> bool:
    """Tell the visa desk something arrived (a new enquiry, or a customer upload).

    Carries contact and trip facts only — never passport numbers or files; the
    desk opens the enquiry in the Admin Portal for those."""
    text_body = "\n".join([heading.upper(), "-" * 32, ""] + [f"{k}: {v}" for k, v in rows]
                          + ([""] + [f"Open in the Admin Portal: {admin_link}"] if admin_link else []))
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <h2 style="color:#0A2540;">{html.escape(heading)}</h2>
      <table style="border-collapse:collapse; font-size:14px;">{_visa_rows_html(rows)}</table>
      {f'<p style="margin-top:18px;"><a href="{html.escape(admin_link)}">Open in the Admin Portal</a></p>' if admin_link else ''}
      <p style="color:#666; font-size:12px; margin-top:20px;">Visa Service &middot; manual review desk</p>
    </div>
    """
    if reply_to:
        return _send_with_reply_to(_visa_desk_inbox(), subject, text_body, html_body, reply_to=reply_to)
    return _send(_visa_desk_inbox(), subject, text_body, html_body)


def send_visa_customer_update(to_email: str, full_name: str, reference: str, headline: str,
                              message: str, track_link: str) -> bool:
    """Tell a customer their visa enquiry changed (status, or documents asked for)."""
    subject = f"Your visa enquiry {reference} — {headline}"
    text_body = "\n".join([
        f"Dear {full_name},", "",
        f"Update on your visa enquiry {reference}: {headline}.", "",
        *( [message, ""] if message else [] ),
        f"Track your enquiry and upload documents: {track_link}", "",
        "JackpotsWorld Tours & Travels helps you prepare your application; visa decisions are made "
        "by the destination country's authorities.",
    ])
    html_body = f"""
    <div style="font-family:Arial,sans-serif; max-width:560px; margin:0 auto; color:#0A2540;">
      <p>Dear {html.escape(full_name)},</p>
      <p>Update on your visa enquiry <strong>{html.escape(reference)}</strong>: <strong>{html.escape(headline)}</strong>.</p>
      {f'<p style="white-space:pre-wrap; border-left:3px solid #FF4D4D; padding-left:12px;">{html.escape(message)}</p>' if message else ''}
      <p><a href="{html.escape(track_link)}">Track your enquiry and upload documents</a></p>
      <p style="color:#666; font-size:12px; margin-top:20px;">JackpotsWorld Tours &amp; Travels helps you prepare your
        application; visa decisions are made by the destination country's authorities.</p>
    </div>
    """
    return _send_with_reply_to(to_email, subject, text_body, html_body, reply_to=_visa_desk_inbox())
