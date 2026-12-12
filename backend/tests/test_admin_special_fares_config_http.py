"""Admin Special Fares (Product D) configuration endpoint over HTTP.

``PUT /api/admin/flight-products/special_fares`` is served by the generic
flight-products ``{code}`` config route (``app/routers/admin_flight_products.py``):
it enforces ``b2c.flight_products.manage``, runs ``special_fares_service.validate_config``
(fail-closed on unknown category / invalid commercial values), persists into the
single ``FlightProductConfig`` store (no separate config table) and writes a
``CustomerAdminAuditLog`` row. Enabling the product does NOT turn on live supplier
mode — the demo/live gate stays demo. These tests pin that contract for the
``special_fares`` code. They reuse the price-lock admin HTTP harness (``h``).
"""
from __future__ import annotations

from app.models_customer import CustomerAdminAuditLog
from app.services import flight_products_service as products
from tests.test_flight_price_lock_http import h, MANAGE, VIEW  # noqa: F401  (fixture + scopes by name)

SF = "/api/admin/flight-products/special_fares"
GOOD = {"enabled": True, "settings": {"categories": {
    "student": {"enabled": True, "min_age": 12, "max_age": 30, "demo_discount_pct": 15}}}}


def test_manage_scope_updates_special_fares(h):
    h.as_admin([MANAGE])
    r = h.client.put(SF, json=GOOD)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["product"] == "special_fares" and b["enabled"] is True
    assert b["settings"]["categories"]["student"]["demo_discount_pct"] == 15


def test_missing_authentication_rejected(h):
    # No get_current_user override and no bearer token -> not authenticated.
    assert h.client.put(SF, json={"enabled": True}).status_code in (401, 403)


def test_view_only_admin_cannot_mutate(h):
    h.as_admin([VIEW])
    assert h.client.put(SF, json={"enabled": True}).status_code == 403


def test_unknown_category_rejected(h):
    h.as_admin([MANAGE])
    r = h.client.put(SF, json={"settings": {"categories": {"bogus": {"enabled": True}}}})
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "unknown_category"


def test_invalid_value_rejected(h):
    h.as_admin([MANAGE])
    r = h.client.put(SF, json={"settings": {"categories": {"student": {"min_age": 200}}}})
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "invalid_config"


def test_successful_update_writes_audit_with_actor(h):
    admin = h.as_admin([MANAGE])
    assert h.client.put(SF, json=GOOD).status_code == 200
    with h.read() as s:
        rows = s.query(CustomerAdminAuditLog).filter_by(
            entity_type="flight_product_config", entity_id="special_fares").all()
    assert len(rows) == 1, "exactly one audit row for the config change"
    row = rows[0]
    assert row.action == "flight_product.update"
    assert row.admin_user_id == admin.user_id            # actor recorded
    assert row.created_at is not None                     # timestamp recorded


def test_partial_update_preserves_existing_settings(h):
    h.as_admin([MANAGE])
    assert h.client.put(SF, json=GOOD).status_code == 200
    # A later update sending only `enabled` must NOT wipe the stored categories.
    r = h.client.put(SF, json={"enabled": False})
    assert r.status_code == 200, r.text
    with h.read() as s:
        cfg = products.get_config(s, "special_fares")
    assert cfg.enabled is False
    assert cfg.settings["categories"]["student"]["demo_discount_pct"] == 15


def test_enabling_does_not_enable_live_mode(h):
    h.as_admin([MANAGE])
    b = h.client.put(SF, json={"enabled": True}).json()
    assert b["enabled"] is True
    # The demo/live gate must stay demo: enabling never flips to live supplier mode.
    assert b["capability"]["mode"] == "demo"
