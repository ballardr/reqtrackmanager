"""
Module: tests.test_ended_filter

Holds every record list and list export to one rule for ended records (`services.ended_filter.shows_ended`): they are left out
by default and included when the Status filter names their state, without the Show ended filter.

Responsibilities:
- For each probed type with an ended state, create a record through its scaling probe, end it, and read its list and its export.

Design decisions:
- The types come from the registry, so a new type is covered with no edit here.
- A list endpoint that takes no `status` or `include_archived` parameter is filtered in the browser and is left to the page's own story; its export
  always takes the filter, so it is always checked.

Dependencies: the test client, the module registry, the scaling probes.
"""

from __future__ import annotations

import csv
import io

import pytest

from app.main import app
from app.modules.registry import dropped_states, get_lifecycles, get_record_table_providers, get_scaling_probes
from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _Api, _enable_every_module

#: A type with no lifecycle of its own (a workflow's step, a state) ends with the record it is part of.
ENDED_TYPES = sorted(
    artefact_type for artefact_type in get_scaling_probes()
    if artefact_type in get_lifecycles() and dropped_states(artefact_type)
    and "include_archived" in get_record_table_providers()[artefact_type].filter_params
)


def _list_takes(list_path: str, name: str) -> bool:
    """Whether the type's list endpoint has the query parameter `name`."""
    operation = app.openapi()["paths"][f"/api/v1/projects/{{project_id}}/{list_path}"]["get"]
    return any(p["name"] == name for p in operation["parameters"])


@pytest.mark.parametrize("artefact_type", ENDED_TYPES)
def test_ended_records_are_left_out_unless_asked_for_or_named_by_the_status_filter(client, admin_token, artefact_type):
    org, token = create_org_admin_in(client, admin_token, f"Ended {artefact_type} Co")
    _enable_every_module(client, token, org["id"])
    project_id = create_project(client, token, org["id"], "Ended Project")["id"]
    probe, headers = get_scaling_probes()[artefact_type], auth_headers(token)
    record_id = probe.create(_Api(client, token), project_id, 0, 1)[0]
    base = f"/api/v1/projects/{project_id}"

    route = f"{base}/artefacts/{artefact_type}/{record_id}"
    can_abandon = client.get(f"{route}/end-state", headers=headers).json()["can_abandon"]
    reasons = client.get(f"{base}/end-reasons", headers=headers).json()
    kind, move, status = ("not_needed", "abandon", "abandoned") if can_abandon else ("retired", "withdraw", "withdrawn")
    reason_id = next(r["id"] for r in reasons if r["kind"] == kind)
    ended = client.post(f"{route}/{move}", json={"reason_id": reason_id, "note": "No longer needed"}, headers=headers)
    assert ended.status_code == 200, ended.text

    def exported(**params) -> int:
        response = client.get(f"{base}/records/{artefact_type}/export", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return len(list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))))

    def listed(**params) -> bool:
        response = client.get(f"{base}/{probe.list_path}", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return record_id in response.text

    assert exported() == 0 and exported(include_archived="true") == 1
    if _list_takes(probe.list_path, "include_archived"):
        assert not listed() and listed(include_archived="true")
    if "status" in get_record_table_providers()[artefact_type].filter_params:
        assert exported(status=status) == 1
        if _list_takes(probe.list_path, "status"):
            assert listed(status=status)
