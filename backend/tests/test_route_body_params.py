"""Every JSON body on a write route must be read as a body, never as a query parameter.

`from __future__ import annotations` in a router whose endpoints are wrapped by
``@limiter.limit`` turns the body annotation into a string that FastAPI 0.122
(the pinned version) resolves against slowapi's globals, not the router's. The
Pydantic model is then unresolvable and FastAPI silently treats the parameter as
a required query string: every request returns 422. This shipped once in the cab
router (search, quote, coupon check, booking, reconcile). Newer FastAPI versions
resolve the name correctly, so the bug only shows with the pinned requirements.
"""
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.main import app


def _routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif hasattr(route, "routes"):
            yield from _routes(route.routes)


def _query_params_typed_as_models(route):
    out = []
    for param in route.dependant.query_params:
        annotation = getattr(param.field_info, "annotation", None)
        if annotation is None or isinstance(annotation, str):
            out.append(param.name)
        elif isinstance(annotation, type) and issubclass(annotation, BaseModel):
            out.append(param.name)
    return out


def test_no_write_route_reads_its_json_body_from_the_query_string():
    bad = []
    for route in _routes(app.routes):
        if not route.methods & {"POST", "PUT", "PATCH"}:
            continue
        names = [n for n in _query_params_typed_as_models(route)]
        names += [p.name for p in route.dependant.query_params if p.name == "payload"]
        if names:
            bad.append(f"{sorted(route.methods)} {route.path}: {sorted(set(names))}")
    assert not bad, "body parameters parsed as query strings:\n" + "\n".join(bad)


def test_cab_write_routes_take_a_json_body():
    # Read the router itself: newer FastAPI nests included routers in app.routes.
    from app.routers.customer_cab_bookings import router as cab_router

    paths = {
        "/api/customer/cabs/search", "/api/customer/cabs/quote",
        "/api/customer/cabs/coupons/validate", "/api/customer/cab-bookings",
        "/api/customer/cab-bookings/{booking_ref}/reconcile",
    }
    seen = {}
    for route in _routes(cab_router.routes):
        if route.path in paths and "POST" in route.methods:
            seen[route.path] = [p.name for p in route.dependant.body_params]
    assert set(seen) == paths
    for path, body in seen.items():
        assert body == ["payload"], f"{path} body params: {body}"
