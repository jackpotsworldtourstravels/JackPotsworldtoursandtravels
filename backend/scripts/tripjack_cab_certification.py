"""Run TripJack's cab certification cases and save per-case JSON evidence.

DRY RUN BY DEFAULT: Quotes only, nothing booked. Add --execute to make REAL
bookings (and a real wallet payment) — only ever with CAB_SUPPLIER=tripjack
pointed at TripJack's UAT host. Add --cancel on top to also run the
amendment/cancellation pair.

Set CAB_SUPPLIER=mock (the default-safe choice) to dry-run the EVIDENCE
PIPELINE itself with no credentials and no network — useful for checking the
folder layout before ever touching TripJack's UAT host.

Examples, from backend/:

    CAB_SUPPLIER=mock python scripts/tripjack_cab_certification.py \\
        --name "Jack Jerry" --email you@example.com --phone 9999999999

    CAB_SUPPLIER=tripjack python scripts/tripjack_cab_certification.py \\
        --name "Jack Jerry" --email you@example.com --phone 9999999999 \\
        --agent-email agent@jackpotsworldtours.com --agent-phone 9999999998 \\
        --agent-id 617306 --pay-user-id 617306 --execute --cancel

Evidence goes to ../tripjack-certification/<timestamp>/case-<ID>/ (one JSON
file per request/response) plus summary.json and an INDEX.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services import tripjack_cab_certification as cert  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cases", help="comma-separated case ids, e.g. AT-01,OS-02 (default: all)")
    p.add_argument("--name", required=True, help="a real passenger name (TripJack rejects Test/TBA)")
    p.add_argument("--email", required=True)
    p.add_argument("--phone", required=True)
    p.add_argument("--agent-email")
    p.add_argument("--agent-phone")
    p.add_argument("--agent-id")
    p.add_argument("--pay-user-id", help="TripJack payUserId — required with --execute")
    p.add_argument("--execute", action="store_true", help="make REAL bookings + payment (UAT only)")
    p.add_argument("--cancel", action="store_true", help="also run amendment charges + cancellation")
    p.add_argument("--out", help="output folder (default: ../tripjack-certification/<timestamp>)")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT.parent / "tripjack-certification" / stamp
    case_ids = [c.strip().upper() for c in (args.cases or "").split(",") if c.strip()] or None

    if args.execute and not args.pay_user_id:
        p.error("--execute needs --pay-user-id (the TripJack wallet to debit)")

    cfg = cert.CertConfig(
        out_dir=out, lead_name=args.name, lead_email=args.email, lead_phone=args.phone,
        execute=args.execute, cancel=args.cancel,
        agent_email=args.agent_email, agent_phone=args.agent_phone, agent_id=args.agent_id,
        pay_user_id=args.pay_user_id,
    )
    if args.execute:
        print("EXECUTE MODE: real TripJack bookings and a real wallet payment will be made.")
    results = cert.run(cfg, case_ids=case_ids)
    print((out / "INDEX.md").read_text(encoding="utf-8"))
    print(f"Evidence: {out}")
    return 0 if all(r.outcome != "error" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
