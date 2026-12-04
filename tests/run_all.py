"""Run the whole verification suite, in order, against a live backend.

    python tests/run_all.py

Order matters: the broad API sweep runs first because a failure there explains
most milestone failures downstream, and a milestone script is only meaningful
once the surface it builds on is known good.

Each script is a separate process. One failing script does **not** stop the run —
a partial picture of what broke is more useful than the first error, and the
exit code is non-zero if any script failed.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

#: (filename, what it covers). Add a milestone's script here when it lands.
#: ASCII only — the Windows console this is run on renders an em dash as a
#: replacement character, which makes the section headers unreadable.
SUITE = [
    # First because it needs no server: if the storage layer under the document
    # endpoints is broken, every document failure downstream is a symptom.
    ("verify_storage.py", "Storage: local and S3 backends, key validation"),
    ("verify_storage_s3.py", "Storage: the S3 backend against real boto3 (needs moto)"),
    # Also serverless, and before the HTTP scripts: it tests the startup hook
    # that every one of those scripts needs to have already succeeded.
    ("verify_seed_race.py", "Startup: concurrent admin seeding across gunicorn workers"),
    # Also serverless — CR-4a is a migration, a ledger table and the service that
    # writes it, with no endpoint of its own. It runs before the HTTP scripts
    # because a wallet whose ledger does not reconcile explains every money
    # failure downstream.
    ("verify_cr4a.py", "CR-4a: wallet ledger, locking, credit limit, backfill"),
    # Also serverless. Runs early because it guards the suite itself: it fails
    # if any verify_*.py on disk is missing from this list, which is how M6, M7
    # and M8 sat green and unrun. It also asserts the schema guarantees the
    # money paths rest on, so a dropped index is caught before anything spends.
    ("verify_m9.py", "M9: suite completeness, migration chain, schema guarantees, no money drift"),
    # Serverless: a changed asset whose ?v= tag was not refreshed keeps running old
    # code in browsers that cached the old URL.
    ("verify_asset_versions.py", "Assets: every ?v= cache tag matches its file"),
    # Mostly serverless, and early for the same reason as CR-4a: if the fare on
    # the results card is not the fare the quote returns, every price further
    # down the booking flow is a symptom of it. Its last check wants an API and
    # skips politely without one.
    ("verify_fare_seed.py",
     "Fares: the advertised fare and the quoted fare hash the same flight number"),
    # Also serverless - TrustBrick is replaced by a stub that verifies our
    # signature the way the real service does, so nothing here opens an order
    # or moves money. Before the HTTP scripts because a signing or callback
    # bug is cheaper to read here than as an integration that mysteriously
    # 401s halfway through a payment suite.
    ("verify_trustbrick_payments.py",
     "TrustBrick: canonical signing, nonce reuse, callback verification, provider selection"),
    ("verify_api.py", "Phases 1-3: enquiry, booking, documents, admin verification"),
    # Onboarding, which precedes everything a merchant then does: it creates a
    # company and signs its first user in, so a failure here explains a failure
    # in any of the merchant scripts below rather than the other way round.
    ("verify_merchant_no_approval.py",
     "Merchant onboarding: saved is active, no approval step, suspension still bites"),
    ("verify_m1.py", "M1: queue, assignment, references, internal notes"),
    ("verify_m1_concurrency.py", "M1: simultaneous assignment and note writes"),
    ("verify_m2.py", "M2: ticket upload, invoice/confirmation PDFs, delivery"),
    ("verify_m3.py", "M3: cancellation & reschedule, money bounds, cross-tenant, concurrency"),
    # After M3: it builds on the same change requests and asserts the stage that
    # now sits in front of every one of them.
    ("verify_manager_approval.py", "Manager approval: the merchant's sign-off before ours"),
    ("verify_m4.py", "M4: ledger arithmetic, wallet, credit limit, refunds, payment concurrency"),
    ("verify_cr5.py", "CR-5: binding quotation on the enquiry answer, form rules, credit gates"),
    ("verify_cr2.py", "CR-2: manager approval, payment bypass, ticket delivery, RBAC, concurrency"),
    # Directly after CR-2, because it changes where the track CR-2 defines
    # STOPS: issuance now ends at Ticket Issued and Completed arrives on a timer
    # once the journey is behind us. It runs before the analytics and history
    # scripts, which read the status counts this decides.
    ("verify_booking_completion.py",
     "Completion: Ticket Issued is not Completed, the travel-date sweep, no manual completion"),
    # Straight after CR-2 and CR-5, because it is the second way onto the track
    # those two define: a booking raised with no enquiry in front of it. It
    # fails for a different reason than either of them — the completeness rules
    # and the Manager queue now key off a track marker rather than a parent row,
    # and a direct booking has no parent at all.
    ("verify_direct_booking.py",
     "Book Directly: unquoted booking, inherited validators, submit rules, manager queue, fare at issuance"),
    # Immediately after it, because it builds its fixtures with direct bookings.
    # Mostly a tenant-isolation script: the lookup answers a guessable key with
    # a named person's date of birth, so "scoped to the caller's merchant" is
    # the whole endpoint and is asserted against a second real merchant.
    ("verify_passenger_lookup.py",
     "Passenger auto-fill: passport lookup, newest record wins, writes nothing, cross-tenant scope"),
    # The desk's own version of the same booking, raised without a quotation.
    ("verify_manual_booking_unquoted.py",
     "Manual booking: unquoted fare, desk-raised enquiry, received date, delete guard"),
    # Straight after the direct booking script, because a group booking IS a
    # direct or enquiry-led booking whose passengers arrived as a spreadsheet —
    # if that path is broken, every failure here is a symptom of it. It also
    # re-asserts the One Way / Round Trip return-leg rules, which 0042 rewrote.
    ("verify_group_booking.py",
     "Group Booking: Excel template, row-level validation, partial imports cannot book, admin manifest"),
    ("verify_cr3.py", "CR-3: merchant approves its own bookings, scoping, self-approval, concurrency"),
    ("verify_cr4b.py", "CR-4b: wallet debit at Ticket Issued, credit limit, refunds, credit notes"),
    ("verify_cr4c.py", "CR-4c: merchant wallet screen, ledger, top-ups, payment accounts, proofs"),
    ("verify_m5.py", "M5: email + in-app delivery, opt-out, msg_logs status, failure surfacing"),
    ("verify_cr4d.py", "CR-4d: payment accounts, top-up verification, wallet credit, reconciliation"),
    # Immediately after CR-4d: it reuses that desk's approve/reject endpoints
    # for the other direction (0041), so a failure there explains a failure here.
    ("verify_payment_requests.py",
     "Payment requests: admin-initiated bank/cash/crypto, settlement, approval credits once"),
    # Last of the money-and-workflow scripts: M6 re-derives their figures from
    # its own SQL, so it is only meaningful once they are known good.
    ("verify_m6.py", "M6: analytics against direct SQL, export/summary parity, ops metrics, scope"),
    ("verify_m7.py", "M7: booking history filters/pagination/search, downloads, staff-only absence, cross-tenant"),
    # After the document scripts: the Support Center reuses document_service's
    # upload path, so a failure there explains an attachment failure here.
    ("verify_support_center.py",
     "Support Center: categories, priority, attachments, search, receipts, notes, triage, reopen"),
    # Immediately after the Support Center, which is where it escalates to. It
    # asserts the wall between intent classification and the data: the endpoint
    # answers with an intent name and never a figure, so a change that starts
    # returning a balance fails here rather than in front of a merchant.
    ("verify_assistant.py",
     "Partner Assistant: intents, references, refusals, injection, and no business data in the reply"),
    # After every screen it probes. This one asserts that a Manager and a Data
    # Operator get the SAME answer from all of them, so it can only be read as
    # "the portal is one UI" once each of those endpoints is independently known
    # good — otherwise a matched pair of failures would pass as parity.
    ("verify_merchant_ui_parity.py",
     "Merchant Portal: one UI for every role — read floor, action-only sub-roles, screen parity"),
    # After the booking scripts: this issues real tickets to build its totals,
    # so a broken issuance path explains a provider failure rather than the
    # other way round.
    ("verify_providers.py",
     "Providers: codes, people, derived totals, issuance attribution, exports, no-login guarantee"),
    # Passport OCR (CR-8). After the booking scripts because it attaches scans
    # to real bookings, and before the rate-limit-heavy pair below. It needs no
    # provider to be useful: with OCR_PROVIDER=none it asserts the unavailable
    # contract -- availability says so, the endpoint answers 503, and a booking
    # still submits -- rather than skipping. Set OCR_PROVIDER on the server
    # under test to exercise real extraction.
    ("verify_passport_ocr.py",
     "Passport OCR: availability, scope, 503 contract, private scan proxy, edit audit"),
    # Customer Portal V1 (0044). Late, because its central assertion is that a
    # merchant/admin/manager/super-admin token and their credentials are ALL
    # refused by the customer API — so it signs each of them in, and a failure
    # in those portals' own scripts above explains a failure here rather than
    # the other way round. It signs in five times, so it must stay ahead of
    # verify_m8, which spends what is left of the rate-limit budget.
    ("verify_customer_portal.py",
     "Customer Portal V1: B2C/B2B isolation both ways, CUS- sequence, signup/login/OTP/reset"),
    # Immediately after it: a guest session is an anonymous CUSTOMER session,
    # so a failure in the portal's own identity rules above explains a failure
    # here rather than the other way round. It ends by signing a real account
    # in, which is why it sits after the script that proves signing in works.
    ("verify_guest_session.py",
     "Continue as guest: server-issued session, every profile screen, isolation between guests, migration on sign-in"),
    # The tour-package catalogue: public, read-only, and needs no identity at
    # all — it runs here because a package's booking flow is tested further
    # down, and a failure in the shelf it is chosen from should be seen first.
    ("verify_package_catalogue.py",
     "Tour packages: three shelves with live counts, filters the database applies, and a page per trip"),
    # The landing page's assistant, which is open to guests and so needs no
    # identity from the script above — but reads the same destinations
    # catalogue, so it runs after the portal that proves the catalogue serves.
    ("verify_travel_assistant_routing.py",
     "Travel Assistant: what a spoken sentence means, which screen it opens, and no fares in the reply"),
    # Immediately after the Customer Portal, which is the module it takes money
    # for: if B2C identity or booking is broken, every payment failure here is a
    # symptom of it. It mints its customer token directly rather than signing
    # in, so it spends no rate-limit budget and does not disturb the two scripts
    # below. Needs a configured provider - PAYMENT_PROVIDER=mock with
    # PAYMENT_ENVIRONMENT=test is what the suite expects.
    ("verify_payments.py",
     "B2C payments: server-side amount, signed webhooks, dedupe, capture/confirm, refund flag"),
    # The only script that opens a browser, and the only one asserting anything
    # about layout. It signs in three times, so it sits after the API scripts
    # (their failures explain its failures, never the reverse) and before M8,
    # which spends what is left of the rate-limit budget. Skips with exit 0
    # when Playwright or a served frontend is absent.
    ("verify_responsive.py",
     "Responsive: every portal screen at phone sizes - no sideways scroll, no iOS-zoom inputs"),
    # Static, no server, no browser - it reads the files on disk, so it could
    # sit anywhere. It sits next to verify_responsive.py because the two are the
    # only checks on the customer-facing frontend, and a reader looking for
    # "what covers the website" should find both in one place.
    ("verify_footer.py",
     "Footer: both copies identical, every link resolves, no placeholder or withdrawn service"),
    # Next to verify_footer.py for the same reason: it is the other static,
    # server-free check on the customer-facing frontend. It reads sitemap.xml
    # and asserts each indexable page carries exactly one self-referencing
    # canonical, then reads a few back out of a served HTTP response.
    ("verify_canonical.py",
     "SEO: exactly one self-referencing rel=canonical per indexable page"),
    # The other three static, server-free frontend checks, grouped here with
    # verify_footer/verify_canonical: each reads the files on disk (and, where
    # relevant, the served HTML) and makes no writes, so they can run anywhere in
    # the order. Registered so verify_m9's "every verify_*.py is in the suite"
    # completeness check holds (they existed on disk but were unregistered).
    ("verify_image_assets.py",
     "Image assets: manifests vs disk, real WebP, case-exact names, code references"),
    ("verify_open_graph.py",
     "SEO: complete Open Graph + Twitter card metadata on every indexable page"),
    ("verify_structured_data.py",
     "SEO: valid schema.org JSON-LD on every indexable page"),
    # Serverless like verify_cr4a.py - it drives customer_chat_service directly,
    # because CR-9 slice 1 has no HTTP surface yet. Three of its sections run
    # real threads against real sessions: the conversation, the message and the
    # claim each have a race that only a concurrent test can prove closed.
    # Skips with exit 0 when 0064 is not applied.
    ("verify_live_chat.py",
     "CR-9: one conversation per customer, idempotent sends, single-winner claim, internal notes"),
    # AFTER verify_live_chat.py, because it reuses the same conversation
    # machinery and a failure there would produce confusing failures here.
    # Drives two real sockets and follows every signalling frame from one to the
    # other — the only way to tell a working call from one whose offer went to
    # the wrong socket, since both look like "Calling…" from outside.
    # Skips with exit 0 when 0066 is not applied.
    ("verify_voice_calls.py",
     "CR-10: call state machine, SDP/ICE relay, agent-channel ring, stranger refused"),
    # After the signalling script: this one is about what happens to a call once
    # two people are on it - ownership, hold, transfer outcomes - so a failure
    # here only means something once the relay underneath it is known good.
    ("verify_call_management.py",
     "CR-10: single owner, busy agents, hold accounting, transfer outcomes"),
    # Travel Insurance: website checkout, policy PDF access, the admin desk flow
    # and its permission. Cleans up every row it creates. Skips when 0106 is absent.
    ("verify_insurance.py",
     "Insurance: checkout, PDF access by token/owner, desk flow in order, b2c.insurance scopes, customer emails"),
    # LAST, always. Section 9 exhausts the auth rate-limit budget on purpose,
    # so any script running after it would fail on login rather than on its
    # own subject — the failure would look like a regression and would not be one.
    ("verify_m8.py", "M8: headers, uploads, sessions, cross-tenant probe, EXPLAIN, rate limits"),
]


#: Scripts that build B2C bookings and open provider checkouts. They guard
#: themselves at import, so this list is not what makes them safe -- it is what
#: lets the runner say so ONCE, up front, instead of printing the same refusal
#: per script and burying it among real results.
PAYMENT_FIXTURE_SCRIPTS = frozenset({"verify_payments.py"})

#: Result markers for a script that did not run. Strings, so they can never be mistaken
#: for an exit code (0 passes, anything else fails).
SKIPPED = "skipped"
MISSING = "missing"


def _payment_env_problems():
    """Why the payment fixtures must not run here, or an empty list."""
    sys.path.insert(0, HERE)
    try:
        from payment_safety import problems
        from config import BASE
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "backend"))
        import app.config as C
        return problems(BASE, getattr(C.settings, "payment_provider", None))
    except Exception as exc:                                   # noqa: BLE001
        # Could not establish that this environment is safe, so it is not
        # treated as safe. Refusing on an unreadable configuration is the only
        # answer that cannot open an order by accident.
        return [f"could not read the payment configuration ({exc})"]


def main() -> int:
    results = []
    skip_payments = _payment_env_problems()
    if skip_payments:
        print("\n!! SKIPPING the B2C payment fixtures - this environment can take real money:")
        for line in skip_payments:
            print(f"     - {line}")
        print("   Run them against a local server with PAYMENT_PROVIDER=mock.\n")

    for script, description in SUITE:
        if script in PAYMENT_FIXTURE_SCRIPTS and skip_payments:
            # SKIPPED, NOT FAILED. The suite is being run correctly; it is the
            # environment that is wrong for these two, and marking it a failure
            # would train people to ignore a red run.
            # But it is labelled SKIPPED, never MISSING and never PASS: a QA report once
            # read this line as "the file does not exist" (it does), and the summary used
            # to count it as passed.
            results.append((script, SKIPPED))
            continue
        path = os.path.join(HERE, script)
        if not os.path.exists(path):
            print(f"\n!! {script} is listed in SUITE but does not exist")
            results.append((script, MISSING))
            continue

        print(f"\n{'=' * 72}\n{script}  -  {description}\n{'=' * 72}")
        # Flushed, or this header is still sitting in the parent's buffer while
        # the child writes straight to the terminal — every banner then lands
        # at the end of the run, attached to the wrong script.
        sys.stdout.flush()
        # Force UTF-8 stdout in every child. A verify_* script that prints a
        # server response containing a non-ASCII character (e.g. a "->" the API
        # rendered as U+2192) otherwise dies with UnicodeEncodeError on a Windows
        # console whose code page is cp1252 — a crash of the harness, not a real
        # assertion failure. Linux/CI already default to UTF-8, so this only
        # makes a Windows local run behave the same; it changes no test outcome.
        child_env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        code = subprocess.call([sys.executable, path], cwd=HERE, env=child_env)
        results.append((script, code))

    print(f"\n{'=' * 72}\nSUITE SUMMARY\n{'=' * 72}")
    passed = failed = skipped = missing = 0
    for script, code in results:
        if code == SKIPPED:
            label = "SKIPPED (guard)"
            skipped += 1
        elif code == MISSING:
            label = "MISSING FILE"
            missing += 1
        elif code == 0:
            label = "PASS"
            passed += 1
        else:
            label = f"FAIL (exit {code})"
            failed += 1
        print(f"  {label:<16} {script}")

    # Only scripts that actually ran and exited 0 are "passed". Skipped and missing
    # ones are reported on their own line; the old "N/M passed" counted them as passes.
    print(f"\n{passed}/{len(results)} scripts passed; {failed} failed; "
          f"{skipped} skipped by the payment-safety guard; {missing} listed but missing")
    if skipped:
        print("   NOT everything ran: the skipped scripts are payment tests. Run them against a local\n"
              "   server with PAYMENT_PROVIDER=mock (see tests/payment_safety.py) before calling the suite green.")
    failed += missing                                         # a listed file that is absent is a failure

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
