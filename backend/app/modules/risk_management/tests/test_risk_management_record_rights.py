"""
Module: modules.risk_management.tests.test_risk_management_record_rights

What the page of a Risk is told the reader may do, held against what the routes then allow.
"""

from __future__ import annotations

import uuid

from tests.rights_helpers import FILE, RightsWorld

MODULE = "risk_management"


def test_the_rights_on_a_risk_are_what_its_routes_allow(client, admin_token):
    world = RightsWorld(client, admin_token, MODULE)
    owner_id, owner = world.person()

    def make() -> str:
        """A risk owned by the plain member."""
        record_id = world.record("risk")
        path = world.project_path(f"/modules/{MODULE}/risks/{record_id}")
        stored = world.ok(world.send("GET", path, None, world.token))
        world.ok(world.send("PUT", path, {**stored, "owner": {"type": "user", "id": owner_id}}, world.token))
        return record_id

    def operations(record_id: str):
        base = f"/modules/{MODULE}/risks/{record_id}"
        stored = world.ok(world.send("GET", world.project_path(base), None, world.token))
        return {
            "edit": (("PUT", base, stored), ("POST", f"{base}/files", FILE), ("POST", f"{base}/transition", {"status": "assessed"})),
            "accept": (("POST", f"{base}/transition", {"status": "accepted"}),),
            "assess": (("PUT", f"{base}/treatments/{uuid.uuid4()}", {"status": "effective", "rationale": "Works"}),),
            "review": (("POST", f"{base}/reviews", {"outcome": "confirmed", "notes": "Read", "next_review_date": None}),),
        }

    world.check("risk", make, operations, {
        "member": (world.person()[1], frozenset()),
        "owner": (owner, frozenset({"assess", "review"})),
        "manager": (world.person((MODULE, "risk_manager"))[1], frozenset({"edit", "assess", "review"})),
        "acceptor": (world.person((MODULE, "risk_acceptor"))[1], frozenset({"accept"})),
    })
