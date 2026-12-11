"""Translate TBO's vocabulary into ours, and never invent a value.

Two directions:

  * OUT: a :class:`TBOResult` from Search -> the internal flight object the rest
    of the app already speaks (the shape ``travel-data.js``'s ``normaliseFlight``
    produces, and the Duffel mapper also targets), plus the ``supplier_*``
    fields that carry TBO's own references and price untouched.

  * IN: our passenger inputs + the FareQuote FareBreakdown -> the ``Passengers``
    array that Book and Ticket want.

THE ONE RULE, carried from the Duffel mapper: what TBO does not state we show as
unknown (``None``), never a made-up default. Baggage is TBO's own label string
("15 KG"), copied verbatim; a fare TBO omits is ``None``, not 0.

THE OFFER HANDLE. A TBO flight is identified by a (TraceId, ResultIndex) PAIR,
not a single id — the TraceId scopes the search session (~15 min) and the
ResultIndex the option within it. We join them as ``"<TraceId>|<ResultIndex>"``
for the one opaque ``supplier_offer_id`` the booking tables carry, and split it
back before any FareQuote / Book call. This keeps the DB schema unchanged.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from app.integrations.tbo.schemas import (
    PAX_ADULT,
    PAX_CHILD,
    PAX_INFANT,
    TBOResult,
    TBOSegment,
)

SUPPLIER = "tbo"

_HANDLE_SEP = "|"


def offer_handle(trace_id: str, result_index: str) -> str:
    """Join the (TraceId, ResultIndex) pair into one opaque handle."""
    return f"{trace_id}{_HANDLE_SEP}{result_index}"


def parse_offer_handle(handle: str) -> tuple[str, str]:
    """Split a handle back into (TraceId, ResultIndex). Raises if malformed."""
    trace, sep, result_index = (handle or "").partition(_HANDLE_SEP)
    if not (sep and trace and result_index):
        raise ValueError(f"not a TBO offer handle: {handle!r}")
    return trace, result_index


def _time_of(iso: str | None) -> str | None:
    """``HH:MM`` from a TBO local timestamp, kept as wall-clock (not converted)."""
    if not iso or "T" not in iso:
        return None
    clock = iso.split("T", 1)[1]
    return clock[:5] if len(clock) >= 5 else None


def _date_of(iso: str | None) -> str | None:
    if not iso or "T" not in iso:
        return iso or None
    return iso.split("T", 1)[0]


def _duration_label(minutes: int | None) -> str | None:
    if minutes is None:
        return None
    return f"{minutes // 60}h {minutes % 60:02d}m"


def _parse_dt(iso: str | None):
    """A TBO local timestamp (``YYYY-MM-DDTHH:MM:SS``) into a naive datetime, or
    ``None`` when absent/unparseable. Kept as wall-clock — never shifted."""
    if not iso or "T" not in str(iso):
        return None
    import datetime as _dt

    text = str(iso).strip()[:19]
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return _dt.datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _journey_minutes(result, segs) -> int | None:
    """True end-to-end journey time in minutes, LAYOVERS INCLUDED.

    Preference order, so a connecting itinerary never reports a time shorter
    than reality (bug B3):

      1. TBO's own ``AccumulatedDuration`` (authoritative, layovers included).
      2. First segment departure → last segment arrival (wall-clock span).
      3. The sum of per-segment ``Duration`` — the old behaviour, kept only as a
         last resort when TBO gives us neither a total nor usable timestamps.

    Returns ``None`` when nothing is available, never a guess.
    """
    if result.accumulated_duration:
        return result.accumulated_duration
    first = segs[0] if segs else None
    last = segs[-1] if segs else None
    dep = _parse_dt(first.dep_time) if first else None
    arr = _parse_dt(last.arr_time) if last else None
    if dep and arr and arr >= dep:
        return int((arr - dep).total_seconds() // 60)
    total = sum((s.duration or 0) for s in segs)
    return total or None


def result_to_flight(result: TBOResult, trace_id: str | None) -> dict:
    """A :class:`TBOResult` into our internal flight object.

    Multi-segment results map their first/last segment into the summary; every
    segment is preserved under ``supplier_raw``. ``flight_key`` is the offer
    handle — what the booking path hands back to TBO via FareQuote/Book.
    """
    segs: Sequence[TBOSegment] = result.segments
    first = segs[0] if segs else None
    last = segs[-1] if segs else None

    carrier_code = first.airline_code if first else None
    carrier_name = first.airline_name if first else None
    number = first.flight_number if first else None
    flight_number = f"{carrier_code} {number}" if carrier_code and number else (carrier_code or number)
    flight_number_raw = f"{carrier_code}{number}" if carrier_code and number else (number or carrier_code)

    minutes = _journey_minutes(result, segs)
    stops = max(len(segs) - 1, 0)
    handle = offer_handle(trace_id, result.result_index) if (trace_id and result.result_index) else result.result_index

    # Seats left = the MINIMUM across legs (a connection can seat no more than
    # its tightest segment). None when no segment states it — never guessed.
    seat_counts = [s.no_of_seat_available for s in segs if s.no_of_seat_available is not None]
    seats_left = min(seat_counts) if seat_counts else None
    # "Operated by" only when a leg names a different operating carrier (codeshare).
    operating = first.operating_carrier if (first and first.operating_carrier
                                            and first.operating_carrier != first.airline_code) else None
    # Per-leg detail, so a connection shows every flight number, terminal, layover
    # and baggage rather than only the first hop.
    seg_details = [
        {
            "airlineCode": s.airline_code,
            "airline": s.airline_name,
            "flightNumber": (f"{s.airline_code} {s.flight_number}"
                             if s.airline_code and s.flight_number else (s.flight_number or s.airline_code)),
            "operatingCarrier": (s.operating_carrier if s.operating_carrier and s.operating_carrier != s.airline_code else None),
            "origin": {"code": s.origin.code, "city": s.origin.city_name, "terminal": s.origin.terminal},
            "destination": {"code": s.destination.code, "city": s.destination.city_name, "terminal": s.destination.terminal},
            "departure": _time_of(s.dep_time),
            "arrival": _time_of(s.arr_time),
            "date": _date_of(s.dep_time),
            "durationMinutes": s.duration,
            "baggage": {"cabin": s.cabin_baggage, "checkIn": s.baggage},
            "seatsLeft": s.no_of_seat_available,
        }
        for s in segs
    ]

    return {
        "id": handle,
        "flight_key": handle,
        "flightNumber": flight_number,
        "flightNumberRaw": flight_number_raw,
        "airline": carrier_name,
        "airlineCode": carrier_code,
        "origin": {
            "code": first.origin.code if first else None,
            "city": first.origin.city_name if first else None,
            "terminal": first.origin.terminal if first else None,
        },
        "destination": {
            "code": last.destination.code if last else None,
            "city": last.destination.city_name if last else None,
            "terminal": last.destination.terminal if last else None,
        },
        "date": _date_of(first.dep_time if first else None),
        "departure": _time_of(first.dep_time if first else None),
        "arrival": _time_of(last.arr_time if last else None),
        "durationMinutes": minutes,
        "durationLabel": _duration_label(minutes),
        "stops": stops,
        "nonStop": stops == 0,
        # Per-leg detail for connections (flight numbers, terminals, baggage).
        "segmentsDetail": seg_details,
        # "Operated by" for a codeshare; fare-family name; min seats across legs.
        "operatingCarrier": operating,
        "fareFamily": result.fare_family,
        "status": "Scheduled",
        # Money is TBO's, verbatim. OfferedFare is the net payable by the agency;
        # PublishedFare the gross before markup. We surface OfferedFare as the
        # bookable total and never convert currency here.
        "fare": result.fare.base_fare,
        "taxes": result.fare.tax,
        "total": result.fare.offered_fare if result.fare.offered_fare is not None else result.fare.published_fare,
        "currency": result.fare.currency,
        # NoOfSeatAvailable is per segment; the offer can seat no more than its
        # tightest leg, so we surface the MINIMUM across legs (None if TBO states
        # none — never guessed). "seatsLow" flags a nearly-full offer for the UI.
        "seatsLeft": seats_left,
        "seatsLow": (seats_left is not None and seats_left <= 5),
        # Tri-state — never coerced to False when TBO is silent.
        "refundable": result.is_refundable,
        "fareType": result.result_fare_type,
        # TBO states baggage as a label ("15 KG"), not a piece count — kept verbatim.
        "baggage": {
            "cabin": first.cabin_baggage if first else None,
            "checkIn": first.baggage if first else None,
        },
        # ---- supplier references (the new fields) ------------------------ #
        "supplier": SUPPLIER,
        "supplier_offer_id": handle,
        "supplier_source": result.source,
        "supplier_is_lcc": result.is_lcc,
        "supplier_total_amount": result.fare.offered_fare,
        "supplier_currency": result.fare.currency,
        "supplier_last_ticket_date": result.last_ticket_date,
    }


def results_to_flights(results: Sequence[TBOResult], trace_id: str | None) -> list[dict]:
    return [result_to_flight(r, trace_id) for r in results]


# --------------------------------------------------------------------------- #
# Booking direction
# --------------------------------------------------------------------------- #

_PAX_TYPE_MAP = {
    "adult": PAX_ADULT, "adt": PAX_ADULT, "": PAX_ADULT,
    "child": PAX_CHILD, "chd": PAX_CHILD,
    "infant": PAX_INFANT, "inf": PAX_INFANT, "infant_without_seat": PAX_INFANT,
}
_GENDER_MAP = {"male": 1, "m": 1, "female": 2, "f": 2}


def _pax_type(value: Any) -> int:
    if isinstance(value, int):
        return value if value in (PAX_ADULT, PAX_CHILD, PAX_INFANT) else PAX_ADULT
    return _PAX_TYPE_MAP.get((str(value) or "").strip().lower(), PAX_ADULT)


def _gender(value: Any) -> int | None:
    if isinstance(value, int):
        return value if value in (1, 2) else None
    return _GENDER_MAP.get((str(value) or "").strip().lower())


#: TBO's own title spellings. "Master" is not one of them: TBO writes "Mstr".
_TITLE_SPELLING = {"mr": "Mr", "mrs": "Mrs", "ms": "Ms", "miss": "Miss", "mstr": "Mstr", "master": "Mstr"}


def _title(value: Any, pax_type: int, gender: int | None) -> str | None:
    """The TBO ``Title`` for a passenger.

    TBO's Ticket doc allows only Mstr/Miss for a child or infant (Mr/Mrs/Ms/Miss
    for an adult), and its Sample Verification rules say the title must match
    the gender. So a child or infant with a known gender gets Mstr (male) or
    Miss (female) whatever the form said; everyone else keeps their own title,
    only re-spelled the way TBO writes it ("Master" -> "Mstr", "Mr." -> "Mr").
    """
    if pax_type in (PAX_CHILD, PAX_INFANT) and gender in (1, 2):
        return "Mstr" if gender == 1 else "Miss"
    if not value:
        return None
    raw = str(value).strip()
    return _TITLE_SPELLING.get(raw.rstrip(".").lower(), raw)


def _dob(value: Any) -> str | None:
    if not value:
        return None
    s = str(value)
    return s if "T" in s else f"{s}T00:00:00"


def _fare_for_pax_type(fare_breakdown: Sequence[Mapping[str, Any]], pax_type: int) -> dict | None:
    """The FareQuote FareBreakdown entry for this PaxType, copied verbatim.

    The spec is explicit: each passenger object in Book/Ticket carries the
    per-PaxType breakdown, NOT the whole-flight fare. Returns ``None`` when TBO
    sent no matching entry — the caller decides, we do not fabricate one.
    """
    for entry in fare_breakdown:
        if entry.get("PassengerType") == pax_type:
            return dict(entry)
    return None


#: The per-passenger ``Fare`` fields TBO's Book/Ticket contract lists
#: (audit doc section 5): BaseFare, Tax, YQTax, TransactionFee,
#: AdditionalTxnFee*, AirTransFee.
_PER_PAX_FARE_KEYS = (
    "BaseFare", "Tax", "YQTax", "TransactionFee",
    "AdditionalTxnFeeOfrd", "AdditionalTxnFeePub", "AirTransFee",
)


def per_passenger_fare(entry: Mapping[str, Any]) -> dict:
    """BUG B2 - the per-passenger Fare for Book/Ticket.

    TBO's Sample Verification page states it outright: take BaseFare and Tax
    from the FareQuote FareBreakdown and divide by the passenger count (its
    example: 1000 for 2 passengers = 500 each). The real UAT FareQuote (tbo_cert_logs/sample/*_FareQuote_response.json)
    shows each ``FareBreakdown`` entry is the TOTAL for ``PassengerCount``
    passengers of that type: for 2 adults + 1 child + 1 infant the per-type
    BaseFares 5816 + 2326 + 1666 sum exactly to the offer BaseFare 9808 (taxes
    1998 + 969 + 713 = 3680). The current mapping copies the whole entry onto
    each passenger, so two adults would each declare 5816.

    This divides the documented per-passenger amounts by ``PassengerCount``
    (2 decimal places; any paise remainder is NOT redistributed) and sends only
    the documented Fare keys. Still worth confirming with TBO: rounding when a
    total does not divide evenly.
    """
    try:
        count = int(entry.get("PassengerCount") or 1)
    except (TypeError, ValueError):
        count = 1
    out: dict[str, Any] = {k: entry[k] for k in ("Currency", "PassengerType") if k in entry}
    for k in _PER_PAX_FARE_KEYS:
        v = entry.get(k)
        if v is None:
            continue
        try:
            out[k] = round(float(v) / max(count, 1), 2)
        except (TypeError, ValueError):
            out[k] = v
    return out


def passengers_to_book(
    our_passengers: Sequence[Mapping[str, Any]],
    fare_breakdown: Sequence[Mapping[str, Any]],
    *,
    split_fare_per_passenger: bool = True,
) -> list[dict]:
    """Our travellers -> the TBO ``Passengers`` array for Book / Ticket (LCC).

    Field mapping is conservative: an unrecognised gender is sent as ``None``
    (omitted) rather than guessed, because a wrong guess on a real ticket is
    worse than an absent optional. Exactly one passenger is marked lead — the
    first — unless a traveller already carries ``is_lead``.
    """
    out: list[dict] = []
    lead_marked = any(p.get("is_lead") or p.get("IsLeadPax") for p in our_passengers)
    lead = next((p for p in our_passengers if p.get("is_lead") or p.get("IsLeadPax")),
                our_passengers[0] if our_passengers else {})
    # TBO's Book contract lists the address block as mandatory on every
    # passenger (whether only the lead's is checked is an open TBO question).
    # Our form collects it once, on the lead; a passenger with no address of
    # their own carries the lead's — the same thing the UAT sample passengers
    # (scripts/tbo_sample_passengers.json) send. Never an invented address.
    _ADDR = ("address_line1", "city", "country_code", "country_name")
    for i, p in enumerate(our_passengers):
        if not any(p.get(k) for k in _ADDR) and lead is not p:
            p = {**p, **{k: lead.get(k) for k in _ADDR if lead.get(k)}}
        pax_type = _pax_type(p.get("pax_type") or p.get("type") or p.get("PaxType"))
        is_lead = bool(p.get("is_lead") or p.get("IsLeadPax")) or (not lead_marked and i == 0)
        gender = _gender(p.get("gender") or p.get("Gender"))
        entry: dict[str, Any] = {
            "Title": _title(p.get("title") or p.get("Title"), pax_type, gender),
            "FirstName": p.get("first_name") or p.get("FirstName"),
            "LastName": p.get("last_name") or p.get("LastName"),
            "PaxType": pax_type,
            "DateOfBirth": _dob(p.get("date_of_birth") or p.get("DateOfBirth")),
            "Gender": gender,
            "AddressLine1": p.get("address_line1") or p.get("AddressLine1"),
            "City": p.get("city") or p.get("City"),
            "CountryCode": p.get("country_code") or p.get("CountryCode"),
            "CountryName": p.get("country_name") or p.get("CountryName"),
            "Nationality": p.get("nationality") or p.get("Nationality"),
            "ContactNo": p.get("mobile") or p.get("contact_no") or p.get("ContactNo"),
            "Email": p.get("email") or p.get("Email"),
            "IsLeadPax": is_lead,
            "PassportNo": p.get("passport_no") or p.get("PassportNo"),
            "PassportExpiry": p.get("passport_expiry") or p.get("PassportExpiry"),
            # Documented Book/Ticket passenger fields the audit found were
            # collected but never sent (doc §5). PAN is deliberately NOT sent:
            # no captured request or doc page read shows the Air Book field
            # name for it, and we do not guess one (see the QA report).
            "PassportIssueDate": _dob(p.get("passport_issue_date") or p.get("PassportIssueDate")),
            "FFAirlineCode": p.get("ff_airline_code") or p.get("FFAirlineCode"),
            "FFNumber": p.get("ff_number") or p.get("FFNumber"),
            # B2: each passenger carries ITS OWN share (per-type total divided
            # by PassengerCount), as TBO's Sample Verification rules require.
            # split_fare_per_passenger=False sends the raw per-type entry.
            "Fare": (per_passenger_fare(_fare_for_pax_type(fare_breakdown, pax_type) or {}) or None)
                    if split_fare_per_passenger else _fare_for_pax_type(fare_breakdown, pax_type),
        }
        # GST business-invoice details ride on the lead passenger (doc §5).
        if is_lead:
            gst = p.get("gst") or {}
            entry.update({
                "GSTNumber": gst.get("gst_number"),
                "GSTCompanyName": gst.get("company_name"),
                "GSTCompanyAddress": gst.get("company_address"),
                "GSTCompanyEmail": gst.get("company_email"),
                "GSTCompanyContactNumber": gst.get("company_contact"),
            })
        out.append({k: v for k, v in entry.items() if v is not None})
    return out


def attach_ssr(
    pax_entries: list[dict],
    our_passengers: Sequence[Mapping[str, Any]],
    ssr_raw: Mapping[str, Any],
    *,
    is_lcc: bool,
) -> list[dict]:
    """Put each passenger's chosen seat / meals / extra baggage into their
    Book/Ticket entry, following TBO's documented passenger contract:

      * LCC (Ticket): ``SeatDynamic``, ``MealDynamic`` and ``Baggage`` arrays of
        the selected SSR objects, echoed VERBATIM from the SSR response.
      * Non-LCC (Book): ``Meal`` / ``Seat`` objects, taken verbatim from the
        SSR's own ``Meal`` / ``SeatPreference`` lists when TBO returns them.
        (Our UAT capture is an LCC; the non-LCC branch is not UAT-verified.)

    ``our_passengers[i]`` carries ``seat_code`` and ``ssr_codes`` (meal and
    baggage codes); they align with ``pax_entries[i]``. A chosen item the SSR no
    longer offers raises :class:`TBOError` — a paid-for item is never dropped
    silently; the booking stays held for an operator instead.
    """
    from app.integrations.tbo import ssr as tbo_ssr
    from app.integrations.tbo.exceptions import TBOError

    seats = tbo_ssr.seats(ssr_raw)
    meals = tbo_ssr.meals(ssr_raw)
    bags = tbo_ssr.baggage(ssr_raw)
    nonlcc_meals = [m for m in (ssr_raw or {}).get("Meal") or [] if isinstance(m, Mapping)]
    nonlcc_seats = [s for s in (ssr_raw or {}).get("SeatPreference") or [] if isinstance(s, Mapping)]

    out = [dict(e) for e in pax_entries]
    for entry, ours in zip(out, our_passengers):
        seat_code = (ours.get("seat_code") or "").strip().upper()
        codes = [c for c in (ours.get("ssr_codes") or []) if c]
        if not (seat_code or codes):
            continue
        if is_lcc:
            if seat_code:
                seat = tbo_ssr.find(seats, seat_code)
                if seat is None:
                    raise TBOError(f"Selected seat {seat_code} is no longer offered.")
                entry["SeatDynamic"] = [seat]
            chosen_meals, chosen_bags = [], []
            for code in codes:
                m = tbo_ssr.find(meals, code)
                b = None if m else tbo_ssr.find(bags, code)
                if m:
                    chosen_meals.append(m)
                elif b:
                    chosen_bags.append(b)
                else:
                    raise TBOError(f"Selected item {code} is no longer offered.")
            if chosen_meals:
                entry["MealDynamic"] = chosen_meals
            if chosen_bags:
                entry["Baggage"] = chosen_bags
        else:
            for code in codes:
                m = tbo_ssr.find(nonlcc_meals, code)
                if m is None:
                    raise TBOError(f"Selected meal {code} is not offered on this fare.")
                entry["Meal"] = {"Code": m.get("Code"), "Description": m.get("Description")}
            if seat_code:
                s = tbo_ssr.find(nonlcc_seats, seat_code)
                if s is None:
                    raise TBOError(f"Seat preference {seat_code} is not offered on this fare.")
                entry["Seat"] = {"Code": s.get("Code"), "Description": s.get("Description")}
    return out
