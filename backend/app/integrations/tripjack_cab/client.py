"""The HTTP client for the TripJack Cabs API.

Far simpler than the TBO clients: ONE host, ONE header (``apiKey``), no
session/TokenId to refresh. ``apikey`` is attached to every request; there is
no shared-auth step to call first (see ``introduction.authentication`` in the
spec: "If API-Key is already generated use the same to access APIs").

WRITE SAFETY. ``create_booking``, ``create_payment`` and
``amendment_cancellation`` are single-shot and never retried here — a blind
retry after a timeout could create a second vendor booking or debit the
wallet twice. A write timeout leaves the outcome UNKNOWN; resolve it with
``get_booking_details``, as the TBO adapters do for their own writes.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Mapping

import requests

from app.config import settings
from app.integrations.tripjack_cab import schemas
from app.integrations.tripjack_cab.exceptions import (
    TripJackAPIError,
    TripJackNotConfigured,
    TripJackTimeout,
    TripJackTransportError,
)

logger = logging.getLogger(__name__)


class TripJackCabClient:
    """A typed wrapper over the TripJack cab endpoints we use."""

    def __init__(self, *, api_key: str | None = None, base_url: str | None = None, timeout: float | None = None) -> None:
        self._api_key = (api_key if api_key is not None else settings.tripjack_cab_api_key) or ""
        self._api_key = self._api_key.strip()
        self._base = (base_url or self._default_base_url()).rstrip("/")
        self._timeout = timeout or settings.tripjack_cab_timeout_seconds

    @staticmethod
    def _default_base_url() -> str:
        env = (settings.tripjack_cab_env or "uat").strip().lower()
        return settings.tripjack_cab_prod_base_url if env == "production" else settings.tripjack_cab_uat_base_url

    @staticmethod
    def is_configured() -> bool:
        return bool((settings.tripjack_cab_api_key or "").strip())

    def _require_configured(self) -> None:
        if not self._api_key:
            raise TripJackNotConfigured("TRIPJACK_CAB_API_KEY is not set.")

    # -- transport ----------------------------------------------------------
    def _post(self, path: str, body: Mapping[str, Any]) -> dict:
        self._require_configured()
        url = f"{self._base}{path}"
        started = time.monotonic()
        try:
            resp = requests.post(
                url, json=body, headers={"apikey": self._api_key, "Content-Type": "application/json"},
                timeout=self._timeout,
            )
        except requests.Timeout as exc:
            raise TripJackTimeout(f"{path} timed out after {self._timeout}s") from exc
        except requests.RequestException as exc:
            raise TripJackTransportError(f"{path}: {exc}") from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info("supplier=tripjack_cab op=%s status=%s duration_ms=%s", path, resp.status_code, duration_ms)
        return self._decode(resp, path)

    def _get(self, path: str, params: Mapping[str, Any]) -> dict:
        self._require_configured()
        url = f"{self._base}{path}"
        started = time.monotonic()
        try:
            resp = requests.get(url, params=params, headers={"apikey": self._api_key}, timeout=self._timeout)
        except requests.Timeout as exc:
            raise TripJackTimeout(f"{path} timed out after {self._timeout}s") from exc
        except requests.RequestException as exc:
            raise TripJackTransportError(f"{path}: {exc}") from exc
        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info("supplier=tripjack_cab op=%s status=%s duration_ms=%s", path, resp.status_code, duration_ms)
        return self._decode(resp, path)

    @staticmethod
    def _decode(resp: "requests.Response", path: str) -> dict:
        try:
            payload = resp.json()
        except ValueError as exc:
            raise TripJackAPIError(f"{path}: non-JSON response", status=resp.status_code) from exc
        if resp.status_code >= 400 and not isinstance(payload, Mapping):
            raise TripJackAPIError(f"{path}: HTTP {resp.status_code}", status=resp.status_code)
        if isinstance(payload, Mapping) and resp.status_code >= 400 and payload.get("success") is not False:
            # An HTTP error without TripJack's own {success:false} envelope
            # (e.g. the 401 JWT_INVALID shape) — surface the status and body.
            detail = payload.get("message") or payload.get("error") or f"HTTP {resp.status_code}"
            raise TripJackAPIError(str(detail), status=resp.status_code)
        return payload

    # -- reads (safe to retry) ----------------------------------------------
    def search_places(self, query: str) -> tuple[schemas.PlaceOption, ...]:
        """``/cabs/v1/google-places`` — location autocomplete."""
        return schemas.parse_places(self._post("/cabs/v1/google-places", schemas.location_search_body(query)))

    def get_lat_long(self, place_id: str) -> schemas.LatLong:
        """``/cabs/v1/get-lat-long`` — resolve a Google Place ID to coordinates."""
        return schemas.parse_lat_long(self._post("/cabs/v1/get-lat-long", schemas.lat_long_body(place_id)))

    def quotes(self, **kwargs: Any) -> schemas.QuotesResult:
        """``/cabs/v2/quotes`` — available cab plans and pricing for a trip."""
        return schemas.parse_quotes(self._post("/cabs/v2/quotes", schemas.quotes_body(**kwargs)))

    def get_booking_details(self, booking_ids: str) -> tuple[Mapping[str, Any], ...]:
        """``/cabs/v1/booking/details`` — the reconciliation authority."""
        return schemas.parse_booking_details(self._get("/cabs/v1/booking/details", {"bookingIds": booking_ids}))

    def get_amendment_charges(self, booking_id: str, *, amend_type: str = "CANCELLATION") -> schemas.AmendmentQuote:
        """``/cabs/v1/amendment`` (GET) — what cancelling now would charge/refund."""
        return schemas.parse_amendment(
            self._get("/cabs/v1/amendment", {"bookingId": booking_id, "type": amend_type})
        )

    # -- writes (single-shot, never retried here) ---------------------------
    def create_booking(self, **kwargs: Any) -> schemas.CabBooking:
        """``/cabs/v2/booking`` — WRITE. Creates the vendor-side booking."""
        return schemas.parse_booking(self._post("/cabs/v2/booking", schemas.booking_body(**kwargs)))

    def create_payment(self, **kwargs: Any) -> dict:
        """``/cabs/v1/payment/create`` — WRITE. Debits the agent's TripJack wallet."""
        return self._post("/cabs/v1/payment/create", schemas.payment_body(**kwargs))

    def amendment_cancellation(self, booking_id: str) -> schemas.AmendmentQuote:
        """``/cabs/v1/amendment`` (POST) — WRITE. The only amendment the docs allow."""
        return schemas.parse_amendment(self._post("/cabs/v1/amendment", schemas.amendment_cancel_body(booking_id)))

    # -- raw access, for certification evidence capture only ----------------
    # The certification process needs the EXACT request/response JSON per
    # call, which the parsed dataclasses above deliberately discard. These
    # two skip parsing but keep the same transport, timeout and apiKey
    # handling — see ``app.services.tripjack_cab_certification``.
    def raw_post(self, path: str, body: Mapping[str, Any]) -> dict:
        return self._post(path, body)

    def raw_get(self, path: str, params: Mapping[str, Any]) -> dict:
        return self._get(path, params)
