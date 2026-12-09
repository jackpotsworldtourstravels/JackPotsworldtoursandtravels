"""TBO certification sample case: DEL-BOM return, 2 Adult + 1 Child + 1 Infant.

Flow: Authenticate -> Search -> FareRule -> FareQuote -> SSR -> Book -> Ticket
-> GetBookingDetails. Full request/response JSON (Password/TokenId masked) is
written to the capture directory for emailing to TBO.

Usage (from backend/, with TBO_* set in .env and sandbox base URLs):
    python scripts/tbo_sample_case.py --depart 2026-12-20 --return 2026-12-25            # search..SSR only
    python scripts/tbo_sample_case.py --depart ... --return ... --book --ticket          # also book/ticket (UAT only!)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--depart", required=True)
    ap.add_argument("--return", dest="ret", required=True)
    ap.add_argument("--out", default="tbo_cert_logs/sample")
    ap.add_argument("--book", action="store_true", help="call Book (Non-LCC) / prepare passengers")
    ap.add_argument("--ticket", action="store_true", help="call Ticket + GetBookingDetails")
    a = ap.parse_args()
    import shutil
    shutil.rmtree(a.out, ignore_errors=True)  # a clean folder per run
    os.environ["TBO_CAPTURE_DIR"] = a.out

    from app.integrations.tbo.client import TBOFlightClient
    from app.integrations.tbo import mapper

    if not TBOFlightClient.is_configured():
        print("TBO not configured: set TBO_CLIENT_ID, TBO_USERNAME, TBO_PASSWORD, TBO_END_USER_IP in backend/.env")
        return 2
    c = TBOFlightClient()
    res = c.search(
        segments=[{"origin": "DEL", "destination": "BOM", "departure_date": a.depart},
                  {"origin": "BOM", "destination": "DEL", "departure_date": a.ret}],
        adults=2, children=1, infants=1, journey_type="2",
    )
    # A return search yields two legs: ResultIndex prefixes OB (outbound) / IB
    # (inbound). Each leg is quoted, and booked/ticketed, on its own index.
    trace = res.trace_id
    flat = list(res.results)
    legs = []
    for prefix in ("OB", "IB"):
        pick = next((r for r in flat if (r.result_index or "").startswith(prefix)), None)
        if pick is None:
            print(f"no {prefix} result"); return 1
        legs.append(pick)
    print("TraceId", trace, "| options:", len(flat))

    quotes = []
    for leg in legs:
        ri = leg.result_index
        print("leg", ri[:3], "offered fare", getattr(leg.fare, "offered_fare", "?"))
        c.fare_rule(trace, ri)
        fq = c.fare_quote(trace, ri)
        print("  fare quote IsLCC:", fq.is_lcc, "price changed:", fq.is_price_changed)
        c.ssr(trace, ri)
        quotes.append((ri, fq))
    if not (a.book or a.ticket):
        print(f"done (no booking). Logs in {a.out}"); return 0

    pax = json.loads(Path(__file__).with_name("tbo_sample_passengers.json").read_text("utf-8"))
    for ri, fq in quotes:
        body = mapper.passengers_to_book(pax, fq.fare_breakdown or [])
        if fq.is_lcc:
            it = c.ticket_lcc(trace_id=trace, result_index=ri, passengers=body)
        else:
            it = c.book(trace_id=trace, result_index=ri, passengers=body)
            if a.ticket:
                it = c.ticket_non_lcc(trace_id=trace, pnr=it.pnr, booking_id=it.booking_id)
        c.get_booking_details(booking_id=it.booking_id, pnr=it.pnr)
    print(f"done. Logs in {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
