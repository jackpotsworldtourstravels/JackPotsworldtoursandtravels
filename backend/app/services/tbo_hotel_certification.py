"""Run TBO's 8 hotel certification cases and bundle the evidence per case.

TBO certifies a hotel integration on eight booking scenarios (domestic and
international, one or two rooms, with and without children) and wants, for each
case SEPARATELY, the JSON request + response of every call from Search to
GetBookingDetail, plus the confirmation number. This module drives exactly the
production path for that — ``TBOHotelClient`` search, then
:func:`app.services.tbo_hotel_booking_service.reserve` (PreBook → validate →
Book → GetBookingDetail) — inside a :func:`app.integrations.tbo.capture.recording`
per case, so the logs TBO receives are the real wire traffic of our code.

SAFETY
  * DRY RUN BY DEFAULT. Without ``execute=True`` a case stops after PreBook:
    Search and PreBook are reads; nothing is booked.
  * ``execute=True`` makes REAL bookings on whatever TBO host the settings point
    at. Run it only with UAT credentials and UAT hosts.
  * Use test guests only. Names, e-mail and phone are written to the evidence
    files verbatim (TBO needs to see them); TokenId and Password never are.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from app.integrations.tbo import capture
from app.integrations.tbo_hotel import schemas
from app.integrations.tbo_hotel.client import TBOHotelClient
from app.services import tbo_hotel_booking_service as booking

logger = logging.getLogger(__name__)

#: TBO: a booking left "Pending" is resolved by GetBookingDetail after 120 s.
PENDING_RECHECK_SECONDS = 120

#: TBO recommends at most 100 hotel codes per Search request.
MAX_CODES_PER_SEARCH = 100


@dataclass(frozen=True)
class CertCase:
    number: int
    scope: str  # "domestic" | "international"
    #: One entry per room: (adults, child ages).
    rooms: tuple[tuple[int, tuple[int, ...]], ...]

    @property
    def label(self) -> str:
        parts = []
        for i, (adults, ages) in enumerate(self.rooms, 1):
            txt = f"Room {i}: {adults} adult{'s' if adults > 1 else ''}"
            if ages:
                txt += f" + {len(ages)} child{'ren' if len(ages) > 1 else ''}"
            parts.append(txt)
        return f"Case {self.number} ({self.scope}) — " + "; ".join(parts)


_KIDS = (6, 9)  # two children; ages inside TBO's child band

#: The eight cases from TBO's certification page, in TBO's numbering.
CASES: tuple[CertCase, ...] = tuple(
    CertCase(n + offset, scope, rooms)
    for offset, scope in ((0, "domestic"), (4, "international"))
    for n, rooms in (
        (1, ((1, ()),)),
        (2, ((2, _KIDS),)),
        (3, ((1, ()), (1, ()))),
        (4, ((1, _KIDS), (2, ()))),
    )
)


@dataclass
class CertConfig:
    out_dir: Path
    check_in: dt.date
    nights: int
    guest_nationality: str
    lead_email: str
    lead_phone: str
    domestic_hotel_codes: Sequence[str] = ()
    international_hotel_codes: Sequence[str] = ()
    domestic_city_code: str | None = None
    international_city_code: str | None = None
    execute: bool = False
    voucher: bool = True
    pan: str | None = None
    passport_no: str | None = None
    pending_recheck_seconds: int = PENDING_RECHECK_SECONDS


@dataclass
class CaseResult:
    case: int
    label: str
    directory: str
    executed: bool
    hotel_code: str | None = None
    booking_code: str | None = None
    room_name: str | None = None
    search_net_amount: float | None = None
    prebook_net_amount: float | None = None
    prebook_flags: Mapping[str, Any] = field(default_factory=dict)
    booking_id: str | None = None
    confirmation_no: str | None = None
    status: int | None = None
    status_label: str | None = None
    voucher_status: bool | None = None
    pending_rechecked: bool = False
    outcome: str = "not run"
    error: str | None = None
    files: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Guests
# --------------------------------------------------------------------------- #
# Letters only, 2-50 chars: TBO rejects special characters and digits in names.
_ADULT_FIRST = ("Arjun", "Meera", "Rohan", "Kavya", "Vikram", "Ananya")
_CHILD_FIRST = ("Ishaan", "Diya", "Kabir", "Saanvi")
_LAST = ("Sharma", "Verma", "Iyer", "Nair")


def guests_for(case: CertCase, cfg: CertConfig) -> list[list[dict]]:
    """Deterministic test guests per room; the lead of each room carries contact."""
    rooms: list[list[dict]] = []
    a = c = 0
    for r, (adults, ages) in enumerate(case.rooms):
        last = _LAST[r % len(_LAST)]
        guests: list[dict] = []
        for i in range(adults):
            first = _ADULT_FIRST[a % len(_ADULT_FIRST)]
            a += 1
            g: dict[str, Any] = {
                "title": "Mr" if first in ("Arjun", "Rohan", "Vikram") else "Ms",
                "first_name": first, "last_name": last, "pax_type": "adult",
            }
            if i == 0:
                g.update(is_lead=True, email=cfg.lead_email, mobile=cfg.lead_phone)
            if cfg.pan:
                g["pan"] = cfg.pan
            if cfg.passport_no:
                g["passport_no"] = cfg.passport_no
            guests.append(g)
        for age in ages:
            first = _CHILD_FIRST[c % len(_CHILD_FIRST)]
            c += 1
            g = {"title": "Mstr" if first in ("Ishaan", "Kabir") else "Miss",
                 "first_name": first, "last_name": last, "pax_type": "child", "age": age}
            if cfg.pan:
                g["pan"] = cfg.pan
            if cfg.passport_no:
                g["passport_no"] = cfg.passport_no
            guests.append(g)
        rooms.append(guests)
    return rooms


# --------------------------------------------------------------------------- #
# Static data → hotel codes
# --------------------------------------------------------------------------- #
def codes_from_code_list(payload: Mapping[str, Any]) -> list[str]:
    """HotelCodes out of a ``TBOHotelCodeList`` response (shape read defensively)."""
    rows = payload.get("Hotels") or payload.get("HotelCodes") or payload.get("HotelResult") or []
    out = []
    for row in rows:
        code = row.get("HotelCode") if isinstance(row, Mapping) else row
        if code not in (None, ""):
            out.append(str(code))
    return out


def resolve_codes(client: TBOHotelClient, codes: Sequence[str], city_code: str | None) -> list[str]:
    if codes:
        return [str(c) for c in codes][:MAX_CODES_PER_SEARCH]
    if not city_code:
        raise ValueError("give hotel codes or a TBO city code for this scope")
    found = codes_from_code_list(client.hotel_code_list(city_code))
    if not found:
        raise ValueError(f"TBOHotelCodeList returned no hotels for city {city_code}")
    return found[:MAX_CODES_PER_SEARCH]


# --------------------------------------------------------------------------- #
# One case
# --------------------------------------------------------------------------- #
def _pick_room(options: Sequence[schemas.TBOHotelOption]):
    """The cheapest bookable room across the results (hotel, room)."""
    best = None
    for opt in options:
        for room in opt.rooms:
            if not room.booking_code:
                continue
            price = room.net_amount if room.net_amount is not None else room.total_fare
            if price is None:
                continue
            if best is None or price < best[2]:
                best = (opt, room, price)
    return best


def _pending(res: booking.TBOHotelReservation) -> bool:
    return bool(res.booking_id) and not res.confirmed and res.status not in (
        schemas.STATUS_BOOK_FAILED, schemas.STATUS_CANCELLED,
    )


def run_case(
    case: CertCase,
    cfg: CertConfig,
    client: TBOHotelClient,
    codes: Sequence[str],
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> CaseResult:
    case_dir = cfg.out_dir / f"case-{case.number:02d}-{case.scope}"
    result = CaseResult(case=case.number, label=case.label, directory=str(case_dir), executed=cfg.execute)
    rooms_guests = guests_for(case, cfg)
    check_out = cfg.check_in + dt.timedelta(days=cfg.nights)
    with capture.recording(case_dir) as sink:
        try:
            options = client.search(
                check_in=cfg.check_in.isoformat(), check_out=check_out.isoformat(),
                hotel_codes=list(codes), guest_nationality=cfg.guest_nationality,
                pax_rooms=[{"adults": a, "children": len(ages), "children_ages": list(ages)}
                           for a, ages in case.rooms],
            )
            picked = _pick_room(options)
            if picked is None:
                result.outcome = "no availability"
                return result
            opt, room, price = picked
            result.hotel_code, result.booking_code = opt.hotel_code, room.booking_code
            result.room_name = ", ".join(room.name) or None
            result.search_net_amount = price

            if not cfg.execute:
                pb = booking.prebook(room.booking_code, client=client)
                result.prebook_net_amount = pb.net_amount
                result.prebook_flags = dict(pb.requirement_flags or {})
                booking.validate_booking(pb, rooms_guests)
                result.outcome = "dry run: searched + prebooked, not booked"
                return result

            res = booking.reserve(
                booking_code=room.booking_code,
                guest_nationality=cfg.guest_nationality,
                rooms_guests=rooms_guests,
                is_voucher_booking=cfg.voucher,
                # PreBook's NetAmount is authoritative and never matches Search to the
                # paisa (live 2026-12-10: every case moved, by ~Rs 1 up to Rs 877).
                # There is no customer here to re-confirm a price, so book at
                # PreBook's price; Search's is kept in the summary for comparison.
                shown_net_amount=None,
                client=client,
            )
            if _pending(res) and cfg.pending_recheck_seconds > 0:
                logger.info("Case %s pending — rechecking in %ss", case.number, cfg.pending_recheck_seconds)
                sleep(cfg.pending_recheck_seconds)
                res = booking.reconcile_booking(res.booking_id, client=client)
                result.pending_rechecked = True
            result.booking_id, result.confirmation_no = res.booking_id, res.confirmation_no
            result.status, result.status_label = res.status, res.status_label
            result.voucher_status = res.voucher_status
            result.prebook_net_amount = res.net_amount
            result.outcome = "confirmed" if res.confirmed else f"not confirmed ({res.status_label or res.status})"
        except Exception as exc:  # each case is independent evidence
            result.error = f"{type(exc).__name__}: {exc}"
            result.outcome = "error"
        finally:
            result.files = [p.name for p in sink.files]
            case_dir.mkdir(parents=True, exist_ok=True)
            (case_dir / "summary.json").write_text(
                json.dumps(asdict(result), indent=2, default=str), encoding="utf-8"
            )
    return result


def run(
    cfg: CertConfig,
    *,
    case_numbers: Sequence[int] | None = None,
    client: TBOHotelClient | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> list[CaseResult]:
    """Run the chosen cases (default all 8) and write an index next to them."""
    c = client or TBOHotelClient()
    chosen = [k for k in CASES if not case_numbers or k.number in case_numbers]
    cfg.out_dir.mkdir(parents=True, exist_ok=True)

    # One Authenticate for the whole run (TBO: one TokenId per day), kept as its
    # own evidence so each case folder starts at Search.
    with capture.recording(cfg.out_dir / "authenticate"):
        c.authenticate()

    codes: dict[str, list[str]] = {}
    with capture.recording(cfg.out_dir / "static-data"):
        for scope, given, city in (
            ("domestic", cfg.domestic_hotel_codes, cfg.domestic_city_code),
            ("international", cfg.international_hotel_codes, cfg.international_city_code),
        ):
            if any(k.scope == scope for k in chosen):
                codes[scope] = resolve_codes(c, given, city)

    results = [run_case(k, cfg, c, codes[k.scope], sleep=sleep) for k in chosen]
    (cfg.out_dir / "INDEX.md").write_text(render_index(cfg, results), encoding="utf-8")
    return results


def render_index(cfg: CertConfig, results: Sequence[CaseResult]) -> str:
    lines = [
        "# TBO hotel certification evidence",
        "",
        f"- Generated (UTC): {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}",
        f"- Mode: {'EXECUTED (real bookings)' if cfg.execute else 'DRY RUN (Search + PreBook only)'}",
        f"- Check-in {cfg.check_in.isoformat()}, {cfg.nights} night(s), nationality {cfg.guest_nationality}, "
        f"{'voucher' if cfg.voucher else 'hold'} booking",
        "- TokenId and Password are masked in every file.",
        "",
        "| Case | Scenario | Outcome | BookingId | ConfirmationNo | Folder |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.case} | {r.label.split(' — ', 1)[-1]} | {r.outcome}"
            f"{' — ' + r.error if r.error else ''} | {r.booking_id or ''} | {r.confirmation_no or ''} "
            f"| {Path(r.directory).name} |"
        )
    lines += ["", "Send each case folder to TBO separately, as their certification page asks.", ""]
    return "\n".join(lines)
