"""Guard: a record type is ended, restored and commented on through the shared routes, never a route of its module.

The shared end-state routes (`routers.withdrawal`) and comment routes (`routers.record_comments`) serve every registered
type, so a module adds no `/archive`, `/unarchive` or per-kind `/comments` route of its own for a type they cover. The
few module routes that remain name the record they act on, each with the reason it is not covered.
"""

from __future__ import annotations

from fastapi.routing import APIRoute

from app.main import app

#: Module routes that end or restore something the shared routes do not cover, by path fragment, with the reason.
_OWN_END_ROUTES: dict[str, str] = {
    "/standards/": "a compliance standard is an organisation reference record with its own version lifecycle",
    "/requirement-mappings/": "a mapping between standard requirements is reference data, not a governed record",
    "/project-compliance/": "an assignment of a standard to a project is configuration, not a governed record",
    "/exceptions/": "a traceability exception moves through its own approval and review states",
}

#: Modules whose records use the shared comment routes only.
_SHARED_COMMENT_MODULES = ("architecture", "workflow_capture")


def _module_routes() -> list[tuple[str, str]]:
    """`(method, path)` of every route under a module's own path."""
    return [
        (method, route.path)
        for route in app.routes
        if isinstance(route, APIRoute) and "/modules/" in route.path
        for method in sorted(route.methods - {"HEAD", "OPTIONS"})
    ]


def test_a_module_ends_and_restores_a_record_only_through_the_shared_routes():
    own = [
        (method, path) for method, path in _module_routes()
        if path.rsplit("/", 1)[-1] in ("archive", "unarchive") and not any(f in path for f in _OWN_END_ROUTES)
    ]
    assert own == [], f"a module route ends or restores a record outside the shared end-state routes: {own}"


def test_every_remaining_own_end_route_is_still_needed():
    paths = [path for _method, path in _module_routes() if path.rsplit("/", 1)[-1] in ("archive", "unarchive")]
    for fragment, reason in _OWN_END_ROUTES.items():
        assert any(fragment in path for path in paths), f"{fragment!r} no longer has an own end route; remove it ({reason})"


def test_architecture_and_workflow_records_are_commented_on_through_the_shared_routes():
    own = [
        (method, path) for method, path in _module_routes()
        if path.endswith("/comments") and any(f"/modules/{key}/" in path for key in _SHARED_COMMENT_MODULES)
    ]
    assert own == [], f"a module route reads or adds comments outside the shared comment routes: {own}"
