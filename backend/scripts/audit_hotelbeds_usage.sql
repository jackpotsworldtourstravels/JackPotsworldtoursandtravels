-- READ-ONLY audit. Run against the target database BEFORE migration 0110 and
-- before deploying the removal of Hotelbeds provider photographs.
-- Every count below must be 0. Anything else means hotels there still carry
-- supplier identity/photographs that the new code will no longer display.
SELECT 'hotels with hotelbeds_code'        AS check, count(*) FROM customer_hotels       WHERE hotelbeds_code IS NOT NULL
UNION ALL SELECT 'hotels with source<>seed',          count(*) FROM customer_hotels       WHERE source <> 'seed'
UNION ALL SELECT 'destinations with hb code',         count(*) FROM customer_destinations WHERE hotelbeds_destination_code IS NOT NULL
UNION ALL SELECT 'locations with hb zone code',       count(*) FROM customer_locations    WHERE hotelbeds_zone_code IS NOT NULL
UNION ALL SELECT 'hotel images that look like supplier paths (contain "/" or ".jpg")',
                count(*) FROM customer_hotels h, unnest(h.images) AS img WHERE img ~ '(/|\.jpe?g$)';
