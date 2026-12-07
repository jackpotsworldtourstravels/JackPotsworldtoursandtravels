-- =============================================================================
-- Production data safety audit for the Duffel / Hotelbeds / standalone
-- Razorpay removal (commit 60a7015).
--
-- READ-ONLY. SELECT statements only. Run it through a read-only connection:
--   PGOPTIONS="-c default_transaction_read_only=on" psql <url> -X -f this_file
--
-- Every query is self-contained and can be run on its own. No customer names,
-- emails, phone numbers or webhook payloads are selected; only booking
-- references, gateway ids, amounts, statuses and timestamps.
--
-- Money: payments hold rupees in numeric(12,2); refund attempts hold paise in
-- amount_minor. Still refundable = captured - succeeded - processing refunds.
-- Schema source: app/models_customer.py, app/models_supplier_log.py and
-- alembic 0053, 0062, 0072, 0086, 0089, 0094, 0105.
-- =============================================================================
\set ON_ERROR_STOP on
\pset pager off
\pset null '(null)'

\echo
\echo '=== Q0  Session and schema version (expect 0109_visa_callbacks, read_only on) ==='
SELECT current_database() AS database,
       current_setting('default_transaction_read_only') AS read_only_session,
       (SELECT version_num FROM alembic_version) AS alembic_version;

\echo
\echo '=== Q1  Payment providers per payment table ==='
SELECT 'flight' AS product, lower(coalesce(provider, '(none)')) AS provider,
       count(*) AS payments, sum(amount) AS amount_inr_total
  FROM customer_booking_payments GROUP BY 2
UNION ALL
SELECT 'hotel', lower(coalesce(provider, '(none)')), count(*), sum(amount)
  FROM customer_hotel_booking_payments GROUP BY 2
UNION ALL
SELECT 'package', lower(coalesce(provider, '(none)')), count(*), sum(amount)
  FROM customer_package_booking_payments GROUP BY 2
ORDER BY 1, 2;

\echo
\echo '=== Q2  Razorpay payments by product and status ==='
WITH pay AS (
  SELECT 'flight'::text AS product, 'customer_booking_payments'::text AS payment_table,
         p.customer_booking_payment_id AS payment_row_id, b.booking_ref, b.status::text AS booking_status,
         b.travel_date AS service_date, lower(coalesce(p.provider, '')) AS provider, p.status::text AS status,
         p.provider_status, p.amount, p.currency, p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_booking_payments p JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
  UNION ALL
  SELECT 'hotel', 'customer_hotel_booking_payments', p.customer_hotel_booking_payment_id, b.booking_ref, b.status::text,
         b.check_in_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_hotel_booking_payments p JOIN customer_hotel_bookings b ON b.customer_hotel_booking_id = p.hotel_booking_id
  UNION ALL
  SELECT 'package', 'customer_package_booking_payments', p.customer_package_booking_payment_id, b.booking_ref, b.status::text,
         b.departure_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_package_booking_payments p JOIN customer_package_bookings b ON b.customer_package_booking_id = p.package_booking_id
)
SELECT product, status, count(*) AS payments, sum(amount) AS amount_inr,
       min(created_at) AS first_created, max(created_at) AS last_created
  FROM pay WHERE provider = 'razorpay' GROUP BY 1, 2 ORDER BY 1, 2;

\echo
\echo '=== Q3  Razorpay payments still open: pending, processing, authorized (expect 0 rows) ==='
WITH pay AS (
  SELECT 'flight'::text AS product, 'customer_booking_payments'::text AS payment_table,
         p.customer_booking_payment_id AS payment_row_id, b.booking_ref, b.status::text AS booking_status,
         b.travel_date AS service_date, lower(coalesce(p.provider, '')) AS provider, p.status::text AS status,
         p.provider_status, p.amount, p.currency, p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_booking_payments p JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
  UNION ALL
  SELECT 'hotel', 'customer_hotel_booking_payments', p.customer_hotel_booking_payment_id, b.booking_ref, b.status::text,
         b.check_in_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_hotel_booking_payments p JOIN customer_hotel_bookings b ON b.customer_hotel_booking_id = p.hotel_booking_id
  UNION ALL
  SELECT 'package', 'customer_package_booking_payments', p.customer_package_booking_payment_id, b.booking_ref, b.status::text,
         b.departure_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_package_booking_payments p JOIN customer_package_bookings b ON b.customer_package_booking_id = p.package_booking_id
)
SELECT product, booking_ref, booking_status, status, provider_status, amount, currency,
       provider_order_id, provider_payment_id, created_at,
       round(extract(epoch FROM (now() - created_at)) / 3600) AS age_hours
  FROM pay
 WHERE provider = 'razorpay' AND status IN ('pending', 'processing', 'authorized')
 ORDER BY created_at;

\echo
\echo '=== Q4  Razorpay CAPTURED while the booking is pending or cancelled, with refund position ==='
\echo '    still_refundable_minor > 0 means the customer is owed money (expect 0 rows).'
WITH pay AS (
  SELECT 'flight'::text AS product, 'customer_booking_payments'::text AS payment_table,
         p.customer_booking_payment_id AS payment_row_id, b.booking_ref, b.status::text AS booking_status,
         b.travel_date AS service_date, lower(coalesce(p.provider, '')) AS provider, p.status::text AS status,
         p.provider_status, p.amount, p.currency, p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_booking_payments p JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
  UNION ALL
  SELECT 'hotel', 'customer_hotel_booking_payments', p.customer_hotel_booking_payment_id, b.booking_ref, b.status::text,
         b.check_in_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_hotel_booking_payments p JOIN customer_hotel_bookings b ON b.customer_hotel_booking_id = p.hotel_booking_id
  UNION ALL
  SELECT 'package', 'customer_package_booking_payments', p.customer_package_booking_payment_id, b.booking_ref, b.status::text,
         b.departure_date, lower(coalesce(p.provider, '')), p.status::text, p.provider_status, p.amount, p.currency,
         p.provider_order_id, p.provider_payment_id, p.paid_at, p.created_at
    FROM customer_package_booking_payments p JOIN customer_package_bookings b ON b.customer_package_booking_id = p.package_booking_id
),
rf AS (
  SELECT payment_table, payment_row_id,
         coalesce(sum(amount_minor) FILTER (WHERE status = 'succeeded'), 0)                      AS refunded_done_minor,
         coalesce(sum(amount_minor) FILTER (WHERE status = 'processing'), 0)                     AS refund_in_flight_minor,
         coalesce(sum(amount_minor) FILTER (WHERE status IN ('pending', 'manual_required')), 0)  AS refund_queued_minor
    FROM customer_refund_attempts GROUP BY 1, 2
)
SELECT p.product, p.booking_ref, p.booking_status, p.amount, p.currency, p.provider_order_id, p.provider_payment_id,
       p.paid_at,
       round(p.amount * 100)::bigint AS paid_minor,
       coalesce(r.refunded_done_minor, 0)    AS refunded_done_minor,
       coalesce(r.refund_in_flight_minor, 0) AS refund_in_flight_minor,
       coalesce(r.refund_queued_minor, 0)    AS refund_queued_minor,
       round(p.amount * 100)::bigint - coalesce(r.refunded_done_minor, 0) - coalesce(r.refund_in_flight_minor, 0)
         AS still_refundable_minor
  FROM pay p LEFT JOIN rf r ON r.payment_table = p.payment_table AND r.payment_row_id = p.payment_row_id
 WHERE p.provider = 'razorpay' AND p.status = 'captured' AND p.booking_status IN ('pending', 'cancelled')
 ORDER BY p.paid_at;

\echo
\echo '=== Q4b Razorpay CAPTURED on confirmed/completed bookings (upcoming = a later cancellation needs a manual refund) ==='
WITH pay AS (
  SELECT 'flight'::text AS product, b.status::text AS booking_status, b.travel_date AS service_date,
         lower(coalesce(p.provider, '')) AS provider, p.status::text AS status, p.amount
    FROM customer_booking_payments p JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
  UNION ALL
  SELECT 'hotel', b.status::text, b.check_in_date, lower(coalesce(p.provider, '')), p.status::text, p.amount
    FROM customer_hotel_booking_payments p JOIN customer_hotel_bookings b ON b.customer_hotel_booking_id = p.hotel_booking_id
  UNION ALL
  SELECT 'package', b.status::text, b.departure_date, lower(coalesce(p.provider, '')), p.status::text, p.amount
    FROM customer_package_booking_payments p JOIN customer_package_bookings b ON b.customer_package_booking_id = p.package_booking_id
)
SELECT product, booking_status, (service_date >= current_date) AS upcoming, count(*) AS payments,
       sum(amount) AS amount_inr, min(service_date) AS earliest_service_date, max(service_date) AS latest_service_date
  FROM pay
 WHERE provider = 'razorpay' AND status = 'captured' AND booking_status IN ('confirmed', 'completed')
 GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;

\echo
\echo '=== Q5  Refund attempts by provider and status (completed kept apart from in-flight) ==='
SELECT lower(provider) AS provider, status,
       CASE status WHEN 'succeeded'       THEN '1 completed'
                   WHEN 'processing'      THEN '2 in flight'
                   WHEN 'pending'         THEN '3 queued'
                   WHEN 'manual_required' THEN '4 needs a person'
                   ELSE '5 failed' END AS bucket,
       payment_table, is_manual, count(*) AS attempts, sum(amount_minor) / 100.0 AS amount_inr,
       min(created_at) AS oldest, max(created_at) AS newest
  FROM customer_refund_attempts
 GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 3, 4;

\echo
\echo '=== Q5b Razorpay refund attempts that are NOT completed (expect 0 rows) ==='
SELECT cancellation_ref, attempt_number, payment_table, payment_row_id, status, provider_status,
       provider_refund_id, amount_minor, is_manual, failure_reason, created_at, updated_at,
       round(extract(epoch FROM (now() - created_at)) / 3600) AS age_hours
  FROM customer_refund_attempts
 WHERE lower(provider) = 'razorpay' AND status <> 'succeeded'
 ORDER BY created_at;

\echo
\echo '=== Q5c Open cancellations whose booking has a Razorpay payment (expect 0 rows) ==='
SELECT c.product, c.cancellation_ref, c.booking_ref, c.status, c.refund_amount, c.created_at, c.updated_at
  FROM customer_cancellation_requests c
 WHERE c.status IN ('requested', 'approved', 'refund_processing')
   AND (   (c.product = 'flight' AND c.booking_ref IN (
              SELECT b.booking_ref FROM customer_booking_payments p
                JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
               WHERE lower(p.provider) = 'razorpay'))
        OR (c.product = 'hotel' AND c.booking_ref IN (
              SELECT b.booking_ref FROM customer_hotel_booking_payments p
                JOIN customer_hotel_bookings b ON b.customer_hotel_booking_id = p.hotel_booking_id
               WHERE lower(p.provider) = 'razorpay'))
        OR (c.product = 'package' AND c.booking_ref IN (
              SELECT b.booking_ref FROM customer_package_booking_payments p
                JOIN customer_package_bookings b ON b.customer_package_booking_id = p.package_booking_id
               WHERE lower(p.provider) = 'razorpay')) )
 ORDER BY c.created_at;

\echo
\echo '=== Q6  Razorpay webhook events not fully processed: summary (expect 0 rows) ==='
SELECT processing_status, event_type, count(*) AS events, min(received_at) AS oldest, max(received_at) AS newest
  FROM payment_provider_events
 WHERE lower(provider) = 'razorpay' AND processing_status IN ('received', 'deferred', 'failed')
 GROUP BY 1, 2 ORDER BY 1, 2;

\echo
\echo '=== Q6b Razorpay webhook events not fully processed: detail (payload is NOT selected) ==='
SELECT provider_event_id, event_type, provider_payment_id, provider_order_id, processing_status,
       processing_note, received_at, processed_at
  FROM payment_provider_events
 WHERE lower(provider) = 'razorpay' AND processing_status IN ('received', 'deferred', 'failed')
 ORDER BY received_at;

\echo
\echo '=== Q7  Every column named *supplier* (discovery) ==='
-- Reads pg_catalog (not information_schema) so every column is listed whatever
-- the connected role may access; information_schema hides columns the role
-- has no privilege on, which would make this discovery incomplete.
SELECT c.relname AS table_name, a.attname AS column_name
  FROM pg_catalog.pg_attribute a
  JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
  JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')
   AND a.attnum > 0 AND NOT a.attisdropped
   AND a.attname ILIKE '%supplier%'
 ORDER BY 1, 2;

\echo
\echo '=== Q7a Supplier values by table ==='
SELECT 'customer_bookings' AS source_table, lower(coalesce(supplier, '(none)')) AS supplier, count(*) AS rows_found
  FROM customer_bookings GROUP BY 2
UNION ALL
SELECT 'customer_hotel_bookings', lower(coalesce(supplier, '(none)')), count(*)
  FROM customer_hotel_bookings GROUP BY 2
UNION ALL
SELECT 'supplier_markups', lower(supplier), count(*)
  FROM supplier_markups GROUP BY 2
UNION ALL
SELECT 'supplier_api_calls', lower(supplier), count(*)
  FROM supplier_api_calls GROUP BY 2
ORDER BY 1, 2;

\echo
\echo '=== Q7b Duffel flight bookings by booking status and supplier status ==='
SELECT status::text AS booking_status, coalesce(supplier_status, '(none)') AS supplier_status,
       coalesce(supplier_order_type, '(none)') AS order_type, count(*) AS bookings,
       sum(total_amount) AS total_inr, min(created_at) AS oldest, max(created_at) AS newest
  FROM customer_bookings
 WHERE lower(supplier) = 'duffel'
 GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;

\echo
\echo '=== Q7c Duffel bookings needing a decision: pending, held, or reservation_missing (expect 0 rows) ==='
SELECT booking_ref, status::text AS booking_status, pnr, supplier_status, supplier_order_type,
       supplier_order_id, supplier_total_amount, supplier_currency, supplier_payment_required_by,
       total_amount, created_at, cancelled_at
  FROM customer_bookings
 WHERE lower(supplier) = 'duffel'
   AND (   status::text = 'pending'
        OR supplier_status = 'reservation_missing'
        OR (supplier_order_type = 'hold' AND supplier_payment_required_by > now()))
 ORDER BY created_at;

\echo
\echo '=== Q8  Open Duffel cancellations (expect 0 rows) ==='
SELECT c.cancellation_ref, c.booking_ref, c.status, c.refund_amount, c.created_at
  FROM customer_cancellation_requests c
  JOIN customer_bookings b ON b.booking_ref = c.booking_ref
 WHERE c.product = 'flight' AND lower(b.supplier) = 'duffel'
   AND c.status IN ('requested', 'approved', 'refund_processing')
 ORDER BY c.created_at;

\echo
\echo '=== Q8b Duffel booking refunds not completed (expect 0 rows) ==='
SELECT a.cancellation_ref, a.attempt_number, a.provider, a.status, a.amount_minor, a.provider_refund_id,
       a.failure_reason, a.created_at
  FROM customer_refund_attempts a
  JOIN customer_booking_payments p
    ON a.payment_table = 'customer_booking_payments' AND a.payment_row_id = p.customer_booking_payment_id
  JOIN customer_bookings b ON b.customer_booking_id = p.customer_booking_id
 WHERE lower(b.supplier) = 'duffel' AND a.status <> 'succeeded'
 ORDER BY a.created_at;

\echo
\echo '=== Q9a Hotelbeds: hotels by provenance ==='
SELECT source, count(*) AS hotels, count(*) FILTER (WHERE is_active) AS active,
       count(*) FILTER (WHERE hotelbeds_code IS NOT NULL) AS with_hotelbeds_code,
       count(*) FILTER (WHERE coalesce(array_length(images, 1), 0) > 0) AS with_images,
       max(last_synced_at) AS last_synced
  FROM customer_hotels
 GROUP BY 1 ORDER BY 1;

\echo
\echo '=== Q9b Hotels carrying supplier-shaped image paths (hotels, not image strings) ==='
SELECT source, count(*) AS hotels_with_supplier_shaped_images
  FROM customer_hotels h
 WHERE EXISTS (SELECT 1 FROM unnest(h.images) AS img WHERE img ~ '(/|\.jpe?g$)')
 GROUP BY 1 ORDER BY 1;

\echo
\echo '=== Q9b2 First 25 hotels with supplier identity (hotel data only) ==='
SELECT customer_hotel_id, source, hotelbeds_code, is_active, images[1] AS first_image,
       array_length(images, 1) AS image_count
  FROM customer_hotels
 WHERE source <> 'seed' OR hotelbeds_code IS NOT NULL
 ORDER BY customer_hotel_id
 LIMIT 25;

\echo
\echo '=== Q9c Destination and zone mapping columns ==='
SELECT 'destinations' AS kind, count(*) AS total,
       count(*) FILTER (WHERE hotelbeds_destination_code IS NOT NULL) AS with_code
  FROM customer_destinations
UNION ALL
SELECT 'locations', count(*), count(*) FILTER (WHERE hotelbeds_zone_code IS NOT NULL)
  FROM customer_locations;

\echo
\echo '=== Q9d Hotel bookings that point at supplier-identified hotels, by booking status ==='
SELECT b.status::text AS booking_status, count(*) AS hotel_bookings
  FROM customer_hotel_bookings b
  JOIN customer_hotels h ON h.customer_hotel_id = b.hotel_id
 WHERE h.source <> 'seed' OR h.hotelbeds_code IS NOT NULL
 GROUP BY 1 ORDER BY 1;

\echo
\echo '=== Q9d2 Wishlist entries for supplier-identified hotels ==='
SELECT count(*) AS wishlist_entries_for_supplier_hotels
  FROM customer_wishlist w
  JOIN customer_hotels h ON h.customer_hotel_id = w.item_id
 WHERE w.item_type::text = 'hotel' AND (h.source <> 'seed' OR h.hotelbeds_code IS NOT NULL);

\echo
\echo '=== Q9e Verdict: is the stored-photo code needed, and would migration 0110 pass its guard? ==='
SELECT
  EXISTS (SELECT 1 FROM customer_hotels WHERE source <> 'seed' OR hotelbeds_code IS NOT NULL)
    AS stored_photo_code_still_needed,
  (NOT EXISTS (SELECT 1 FROM customer_hotels WHERE source <> 'seed' OR hotelbeds_code IS NOT NULL)
   AND NOT EXISTS (SELECT 1 FROM customer_destinations WHERE hotelbeds_destination_code IS NOT NULL)
   AND NOT EXISTS (SELECT 1 FROM customer_locations WHERE hotelbeds_zone_code IS NOT NULL))
    AS migration_0110_would_pass_its_guard;

\echo
\echo '=== End of audit. Nothing was modified. ==='
