"""A MOCK TripJack cab supplier — real wire shape, no network, no credentials.

The cab analogue of ``tbo_hotel.mock``. ``CAB_SUPPLIER=mock`` exercises the
full customer -> API -> adapter path for a second supplier while TripJack
stays credential-blocked. It returns the SAME envelope shape
(``{success, message, data}``) the live host answers with, so
``schemas.parse_quotes`` / ``parse_places`` / ``parse_booking`` parse a mock
response identically to a real one.

IT IS CLEARLY MOCK. No real vendor is named, fares are synthetic, and it MUST
NOT be selected in production (``config.py`` refuses it when ``DEPLOYED=true``,
the same guard as the flight/hotel mocks).
"""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Mapping

_VENDORS = (3, 4, 7, 9)
_VEHICLES = (
    ("Sedan", "Standard", "Swift Dzire or similar", 4, 2),
    ("SUV", "Premium", "Innova Crysta or similar", 6, 3),
    ("Hatchback", "Economy", "Wagon R or similar", 4, 1),
)
#: Real city names only — a fixed, non-exhaustive list a query is matched
#: against (substring, case-insensitive), so the dropdown reads like a real
#: place picker ("Hyderabad", "Mumbai") rather than an invented combination
#: of whatever was typed plus a made-up suffix. The real TripJack API covers
#: outstation cab routes across most of India, not just a handful of cities,
#: so this mock's own list is broad (every state/UT's major cities) rather
#: than narrowly Andhra/Telangana-biased — still synthetic data, never a
#: real TripJack places response.
_CITIES = (
    # Andhra Pradesh / Telangana
    "Hyderabad", "Secunderabad", "Visakhapatnam", "Vijayawada", "Warangal", "Tirupati",
    "Guntur", "Nellore", "Kurnool", "Rajahmundry", "Kakinada", "Kadapa", "Anantapur",
    "Karimnagar", "Nizamabad", "Khammam", "Ongole", "Eluru", "Chittoor", "Vizianagaram",
    # Karnataka
    "Bengaluru", "Mysuru", "Mangaluru", "Hubballi", "Belagavi", "Shivamogga", "Davanagere",
    # Tamil Nadu
    "Chennai", "Coimbatore", "Madurai", "Tiruchirappalli", "Salem", "Tirunelveli", "Vellore",
    # Kerala
    "Kochi", "Thiruvananthapuram", "Kozhikode", "Kannur", "Thrissur", "Kottayam",
    # Maharashtra
    "Mumbai", "Pune", "Nagpur", "Nashik", "Aurangabad", "Thane", "Solapur", "Kolhapur",
    # Delhi NCR / North
    "Delhi", "New Delhi", "Gurugram", "Noida", "Faridabad", "Ghaziabad", "Chandigarh",
    # Gujarat
    "Ahmedabad", "Surat", "Vadodara", "Rajkot", "Gandhinagar", "Bhavnagar",
    # Rajasthan
    "Jaipur", "Jodhpur", "Udaipur", "Kota", "Ajmer", "Bikaner",
    # West Bengal / East
    "Kolkata", "Howrah", "Siliguri", "Durgapur", "Bhubaneswar", "Cuttack", "Ranchi", "Patna",
    # Madhya Pradesh / Chhattisgarh
    "Bhopal", "Indore", "Gwalior", "Jabalpur", "Raipur", "Bilaspur",
    # Uttar Pradesh
    "Lucknow", "Kanpur", "Agra", "Varanasi", "Allahabad", "Meerut", "Gorakhpur",
    # Punjab / Haryana / J&K
    "Amritsar", "Ludhiana", "Jalandhar", "Patiala", "Shimla", "Jammu", "Srinagar",
    # Northeast
    "Guwahati", "Shillong", "Imphal", "Agartala",
    # Goa & hill/tourist towns
    "Panaji", "Goa", "Manali", "Dehradun", "Rishikesh", "Haridwar", "Nainital", "Darjeeling",
)


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.lower().encode()).hexdigest()[:8], 16)


def search_places(query: str) -> dict:
    q = (query or "").strip().lower()
    matches = [c for c in _CITIES if q and q in c.lower()][:6]
    places = [
        {
            "id": f"MOCKPLACE-{_seed(name) % 100000:05d}",
            "displayLabel": name, "name": name,
            "value": f"MOCKPLACE-{_seed(name) % 100000:05d}",
            "order": i + 1,
        }
        for i, name in enumerate(matches)
    ]
    return {"success": True, "message": "Successfully fetched Google Places (mock)", "data": {"places": places}}


def get_lat_long(place_id: str) -> dict:
    rng = _seed(place_id or "place")
    lat = 12.0 + (rng % 1000) / 100.0
    lng = 77.0 + (rng % 700) / 100.0
    return {
        "success": True, "message": "Successfully fetched Google Places (mock)",
        "data": {"location": {"lat": round(lat, 6), "lng": round(lng, 6)},
                  "address": {"city": "Mock City", "country": "India", "postalCode": "500001"}},
    }


def _distance_km(origin: Mapping[str, Any], destination: Mapping[str, Any]) -> float:
    try:
        lat1, lng1 = float(origin.get("lat") or 0), float(origin.get("long") or 0)
        lat2, lng2 = float(destination.get("lat") or 0), float(destination.get("long") or 0)
    except (TypeError, ValueError):
        return 15.0
    rough = ((lat1 - lat2) ** 2 + (lng1 - lng2) ** 2) ** 0.5 * 111
    return max(5.0, round(rough, 1))


def quotes(body: Mapping[str, Any]) -> dict:
    origin = body.get("origin") or {}
    destination = body.get("destination") or {}
    km = _distance_km(origin, destination)
    rng = _seed(f"{origin.get('displayAddress')}|{destination.get('displayAddress')}")
    is_round = body.get("tripType") == "roundtrip"

    groups = []
    for gi, (vtype, vcat, model, pax, lug) in enumerate(_VEHICLES):
        per_km = 12 + gi * 4
        onward = round(km * per_km, 2)
        backward = round(onward, 2) if is_round else 0.0
        onward_tax = round(onward * 0.05, 2)
        backward_tax = round(backward * 0.05, 2)
        total = round(onward + backward + onward_tax + backward_tax, 2)
        quote = {
            "vendorId": _VENDORS[(rng + gi) % len(_VENDORS)],
            "vehicleCategoryId": vcat, "vehicleTypeId": vtype,
            "quotationId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"mock-quote-{rng}-{gi}")),
            "quoteChildId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"mock-child-{rng}-{gi}")),
            "fareBreakup": {
                "onwardFare": onward, "backwardFare": backward, "totalFare": total,
                "onwardTax": onward_tax, "backwardTax": backward_tax, "totalTax": onward_tax + backward_tax,
            },
            "benefits": [], "policies": {
                "amendmentPolicy": "Free amendment up to 2 hours before pickup (mock)",
                "cancellationPolicy": [{"minHours": 4, "refundPercentage": 100, "description": "Mock policy"}],
                "inclusions": ["Fuel charges", "Driver allowance"], "exclusions": ["Tolls", "Parking"],
                "baggagePolicy": [f"Up to {lug} bags"], "waitingTime": "30 minutes free",
                "termsAndPolicies": [], "meetAndGreet": [],
            },
            "paxCount": pax, "luggageCount": lug,
        }
        groups.append({
            "vehicleType": vtype, "vehicleCategory": vcat, "label": f"{vcat} {vtype}",
            "modelName": model, "paxCapacity": pax, "luggageCapacity": lug,
            "vehicleImages": [], "similarType": model, "quotes": [quote],
        })

    return {
        "success": True, "message": "Successfully fetched quotes (mock)",
        "data": {
            "journeyInfo": {
                "journeyType": body.get("journeyType"), "tripType": body.get("tripType"),
                "pickupDateTime": body.get("pickupDate"), "returnDateTime": body.get("returnDate"),
                "distance": f"{km} Km", "duration": int(km / 0.6),
            },
            "routeDetails": {"isDomestic": True, "origin": origin, "destination": destination},
            "quotesInfo": groups,
        },
    }


def create_booking(body: Mapping[str, Any]) -> dict:
    rng = _seed(str(body.get("quotationInfo", {}).get("quoteId") or "booking"))
    booking_id = f"MOCKJS{rng % 100000000:08d}"
    pricing = body.get("pricingInfo") or {}
    return {
        "success": True, "message": "Successfully created booking (mock)",
        "data": {
            "id": booking_id, "status": "PAYMENT_PENDING",
            "totalPrice": float(pricing.get("grossAmount") or 0), "currency": "INR",
            "paymentStatus": "PENDING",
            "passenger": body.get("passengerDetail") or {},
            "bookingVehicle": {}, "journey": body.get("journeyInfo") or {},
            "priceBreakup": {}, "trackingLink": f"https://tripjack.mock/track/{booking_id}",
            "rideStatus": "NOT_STARTED", "amendmentAllowed": True,
        },
    }


def create_payment(body: Mapping[str, Any]) -> dict:
    return {
        "success": True, "message": "Payment successful (mock)",
        "data": {"bookingId": body.get("bookingId"), "status": "SUCCESS",
                  "amount": body.get("amount"), "transactionId": f"MOCKTXN{_seed(str(body)) % 10**10:010d}"},
    }


def get_amendment_charges(booking_id: str) -> dict:
    return {
        "success": True, "message": "Successfully fetched amendment charges (mock)",
        "data": {"amendment": {
            "bookingId": booking_id, "amendType": "CANCELLATION",
            "description": "100% refund till 4 hours before departure (mock)",
            "tjAmendmentCharge": 0, "tjManagementFee": 0, "refundAmount": 0, "amountPayable": 0,
        }},
    }


def amendment_cancellation(booking_id: str) -> dict:
    return {
        "success": True, "message": "Success fully processed amendment (mock)",
        "data": {"id": f"MOCKJSA{_seed(booking_id) % 10**8:08d}", "bookingId": booking_id,
                  "amendType": "CANCELLATION", "amendStatus": "SUCCESS",
                  "description": "Cancelled (mock)", "refundAmount": 0},
    }
