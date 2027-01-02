"""
Module: modules.context_strategy.tests.test_context_strategy_record_rights

What the page of a Strategy, Guiding Principle, Pain Point or Open Question is told the reader may do, held against what the
routes then allow, in a project and for the organisation's own records.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.rights_helpers import FILE, RightsWorld

MODULE = "context_strategy"
NONE: frozenset[str] = frozenset()


@pytest.fixture
def world(client, admin_token) -> RightsWorld:
    """An organisation and project with Context & Strategy on."""
    return RightsWorld(client, admin_token, MODULE)


def _versioned(collection: str, content: dict[str, Any]):
    """The requests each right of a Strategy or Guiding Principle allows."""

    def operations(record_id: str):
        base = f"/modules/{MODULE}/{collection}/{record_id}"
        return {
            "edit": (("PUT", base, content), ("POST", f"{base}/files", FILE)),
            "submit": (("POST", f"{base}/propose", {}),),
            "approve": (("POST", f"{base}/approve", {}), ("POST", f"{base}/send-back", {"comment": "Say more"}), ("POST", f"{base}/retire", {})),
        }

    return operations


STRATEGY = ("strategies", {"title": "Grow", "objective": "More customers"})
PRINCIPLE = ("guiding-principles", {"name": "Simple first", "principle_statement": "Prefer the simple design.", "priority": "medium"})


@pytest.mark.parametrize(("artefact_type", "kind", "prefix"), [
    ("strategy", STRATEGY, "strategy"), ("guiding_principle", PRINCIPLE, "guiding_principle"),
])
def test_the_rights_on_a_versioned_record_are_what_its_routes_allow(world, artefact_type, kind, prefix):
    people = {
        "member": (world.person()[1], NONE),
        "owner": (world.person((MODULE, f"{prefix}_owner"))[1], frozenset({"edit", "submit"})),
        "approver": (world.person((MODULE, f"{prefix}_approver"))[1], frozenset({"approve"})),
    }
    world.check(artefact_type, lambda: world.record(artefact_type), _versioned(*kind), people)


@pytest.mark.parametrize(("artefact_type", "kind"), [("strategy", STRATEGY), ("guiding_principle", PRINCIPLE)])
def test_the_creator_may_submit_what_they_may_not_edit(world, artefact_type, kind):
    collection, content = kind
    _, token = world.person()
    world.check(
        artefact_type,
        lambda: world.ok(world.send("POST", world.project_path(f"/modules/{MODULE}/{collection}"), content, token))["id"],
        _versioned(collection, content), {"creator": (token, frozenset({"submit"}))},
    )


@pytest.mark.parametrize(("artefact_type", "kind", "prefix"), [
    ("strategy", STRATEGY, "strategy"), ("guiding_principle", PRINCIPLE, "guiding_principle"),
])
def test_the_rights_on_an_organisations_record_come_from_the_organisation(world, artefact_type, kind, prefix):
    collection, content = kind
    people = {
        "member": (world.person()[1], NONE),
        "project owner": (world.person((MODULE, f"{prefix}_owner"))[1], NONE),
        "owner": (world.person(org_roles=((MODULE, f"org_{prefix}_owner"),))[1], frozenset({"edit", "submit"})),
        "approver": (world.person(org_roles=((MODULE, f"org_{prefix}_approver"),))[1], frozenset({"approve"})),
    }
    world.check(
        artefact_type,
        lambda: world.ok(world.send("POST", world.org_path(f"/modules/{MODULE}/{collection}"), content, world.token))["id"],
        _versioned(collection, content), people, organization=True,
    )


def test_the_rights_on_a_pain_point_are_what_its_routes_allow(world):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/pain-points/{record_id}"
        types = world.ok(world.send("GET", world.project_path(f"/modules/{MODULE}/pain-point-types"), None, world.token))
        content = {"pain_point_type_id": types[0]["id"], "title": "Slow reports", "priority": "high"}
        return {
            "edit": (("PUT", base, content), ("PUT", f"{base}/scores", {"scores": []})),
            "decide": (("POST", f"{base}/close", {}), ("POST", f"{base}/reject", {"comment": "Not ours"})),
            "accept": (("POST", f"{base}/accept", {}),),
        }

    world.check("pain_point", lambda: world.record("pain_point"), operations, {
        "member": (world.person()[1], NONE),
        "manager": (world.person((MODULE, "pain_point_manager"))[1], frozenset({"edit", "decide", "accept"})),
        "decider": (world.person(permissions=(("pain_point", "approve_baseline"),))[1], frozenset({"decide", "accept"})),
    })


def test_the_rights_on_an_open_question_are_what_its_routes_allow(world):
    def operations(record_id: str):
        base = f"/modules/{MODULE}/open-questions/{record_id}"
        return {
            "edit": (("PUT", base, {"question": "Which region?", "priority": "high"}), ("POST", f"{base}/investigate", {})),
            "resolve": (("POST", f"{base}/resolve", {"resolution": "Sydney"}),),
        }

    world.check("open_question", lambda: world.record("open_question"), operations, {
        "member": (world.person()[1], NONE),
        "owner": (world.person((MODULE, "open_question_owner"))[1], frozenset({"edit"})),
        "resolver": (world.person((MODULE, "open_question_resolver"))[1], frozenset({"resolve"})),
    })
