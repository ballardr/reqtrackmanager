"""
Module: modules.compliance.tests.test_compliance_record_rights

What the page of compliance evidence is told the reader may do, held against what the routes then allow: a grant over evidence
changes its content and nothing else, the Compliance Officer everything.
"""

from __future__ import annotations

from tests.rights_helpers import FILE, RightsWorld

MODULE = "compliance"


def test_the_rights_on_evidence_are_what_its_routes_allow(client, admin_token):
    world = RightsWorld(client, admin_token, MODULE)

    def operations(record_id: str):
        base = f"/modules/{MODULE}/evidence/{record_id}"
        return {
            "edit": (("PATCH", base, {"title": "Certificate"}),),
            "officer": (("POST", f"{base}/revalidate", {"justification": "Still valid"}), ("POST", f"{base}/files", FILE)),
        }

    world.check("compliance_evidence", lambda: world.record("compliance_evidence"), operations, {
        "member": (world.person()[1], frozenset()),
        "grant": (world.person(permissions=(("compliance_evidence", "manage"),))[1], frozenset({"edit"})),
        "officer": (world.person((MODULE, "compliance_officer"))[1], frozenset({"edit", "officer"})),
    })
