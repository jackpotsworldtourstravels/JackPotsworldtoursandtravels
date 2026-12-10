"""Run TBO's hotel certification cases and save per-case JSON evidence.

DRY RUN BY DEFAULT: Search + PreBook only, nothing booked. Add --execute to make
REAL bookings — only ever against TBO's UAT hosts with UAT credentials.

Needs the usual TBO settings (TBO_CLIENT_ID, TBO_USERNAME, TBO_PASSWORD,
TBO_END_USER_IP and the hotel host URLs) in backend/.env or the environment.

Examples, from backend/:

    python scripts/tbo_hotel_certification.py --domestic-city <TBO city code> --international-city <TBO city code> \\
        --email you@example.com --phone 9999999999

    python scripts/tbo_hotel_certification.py --cases 1,5 --domestic-codes <hotel code> \\
        --international-codes <hotel code> --email you@example.com --phone 9999999999 --execute

Evidence goes to ../tbo-certification/<timestamp>/case-NN-<scope>/ (one JSON
file per call, TokenId/Password masked) plus summary.json and an INDEX.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services import tbo_hotel_certification as cert  # noqa: E402


def _codes(text: str | None) -> list[str]:
    return [c.strip() for c in (text or "").split(",") if c.strip()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", help="comma-separated case numbers 1-8 (default: all)")
    p.add_argument("--domestic-codes", help="comma-separated TBO hotel codes for cases 1-4")
    p.add_argument("--international-codes", help="comma-separated TBO hotel codes for cases 5-8")
    p.add_argument("--domestic-city", help="TBO city code for cases 1-4 (resolved via TBOHotelCodeList)")
    p.add_argument("--international-city", help="TBO city code for cases 5-8")
    p.add_argument("--check-in", help="YYYY-MM-DD (default: 30 days from today)")
    p.add_argument("--nights", type=int, default=2)
    p.add_argument("--nationality", default="IN", help="guest nationality, ISO-2 (default IN)")
    p.add_argument("--email", required=True, help="lead-guest e-mail (a test inbox)")
    p.add_argument("--phone", required=True, help="lead-guest phone")
    p.add_argument("--pan", help="test PAN, sent only if given (needed when PreBook says PanMandatory)")
    p.add_argument("--passport", help="test passport number, sent only if given")
    p.add_argument("--hold", action="store_true", help="IsVoucherBooking=false (hold) instead of voucher")
    p.add_argument("--execute", action="store_true", help="make REAL bookings (UAT only)")
    p.add_argument("--no-pending-wait", action="store_true", help="skip the 120 s Pending recheck")
    p.add_argument("--out", help="output folder (default: ../tbo-certification/<timestamp>)")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT.parent / "tbo-certification" / stamp
    check_in = dt.date.fromisoformat(args.check_in) if args.check_in else dt.date.today() + dt.timedelta(days=30)
    cases = [int(c) for c in _codes(args.cases)] or None
    if cases and any(c not in range(1, 9) for c in cases):
        p.error("--cases must be numbers 1-8")

    cfg = cert.CertConfig(
        out_dir=out, check_in=check_in, nights=args.nights, guest_nationality=args.nationality.upper(),
        lead_email=args.email, lead_phone=args.phone,
        domestic_hotel_codes=_codes(args.domestic_codes),
        international_hotel_codes=_codes(args.international_codes),
        domestic_city_code=args.domestic_city, international_city_code=args.international_city,
        execute=args.execute, voucher=not args.hold, pan=args.pan, passport_no=args.passport,
        pending_recheck_seconds=0 if args.no_pending_wait else cert.PENDING_RECHECK_SECONDS,
    )
    if args.execute:
        print("EXECUTE MODE: real TBO bookings will be made on the configured hosts.")
    results = cert.run(cfg, case_numbers=cases)
    print((out / "INDEX.md").read_text(encoding="utf-8"))
    print(f"Evidence: {out}")
    return 0 if all(r.outcome not in ("error",) for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
