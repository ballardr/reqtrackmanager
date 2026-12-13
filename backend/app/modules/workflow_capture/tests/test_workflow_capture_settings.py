"""
Module: modules.workflow_capture.tests.test_workflow_capture_settings

The Configuration tab stores one setting at a time through the workflow's own update endpoint, so these tests pin what a
settings-only update does: it changes only the fields it names, it is one audited change, it respects the version lock,
and an active workflow takes it as it takes any change to the workflow. Each test builds its own organisation.
"""

from __future__ import annotations

import pytest

from app.modules.workflow_capture.tests._helpers import (
    add_step,
    approve,
    audit_events,
    built_workflow,
    create_workflow,
    detail,
    project_base,
    setup,
    start_revision,
)
from tests.conftest import auth_headers

_CHOICES = [
    ("lane_label", "actor", "name"),
    ("line_names", "hidden", "header"),
    ("connection_routing", "separate", "merge"),
    ("boundary_symbol", "bolt", "cross"),
    ("boundary_position", "outside", "on_edge"),
]


def _store(client, token, base: str, workflow_id: str, **changes):
    """A settings-only update quoting the workflow's current version."""
    version = detail(client, token, base, workflow_id)["row_version"]
    return client.put(
        f"{base}/workflows/{workflow_id}", json={"row_version": version, **changes}, headers=auth_headers(token),
    )


@pytest.mark.parametrize(("field", "value", "default"), _CHOICES)
def test_a_choice_is_stored_alone_as_one_audited_change(client, admin_token, field, value, default):
    org, project, token = setup(client, admin_token, f"WF Settings {field}")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base, "Order goods", purpose="Keep it.", default_failure_description="Stop.")
    assert workflow[field] == default

    stored = _store(client, token, base, workflow["id"], **{field: value})

    assert stored.status_code == 200, stored.text
    shown = stored.json()
    assert shown[field] == value
    assert (shown["title"], shown["purpose"], shown["default_failure_description"]) == ("Order goods", "Keep it.", "Stop.")
    assert shown["row_version"] == workflow["row_version"] + 1
    changes = [e for e in audit_events(workflow["id"]) if e.action == "updated"]
    assert len(changes) == 1
    assert (changes[0].detail or {}).get("fields") == [field]


def test_a_settings_update_made_on_a_stale_version_is_refused_and_stores_nothing(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Settings Stale Co")
    base = project_base(project["id"])
    workflow = create_workflow(client, token, base)
    assert _store(client, token, base, workflow["id"], lane_label="actor").status_code == 200

    stale = client.put(
        f"{base}/workflows/{workflow['id']}", json={"row_version": workflow["row_version"], "line_names": "hidden"},
        headers=auth_headers(token),
    )

    assert stale.status_code == 409
    after = detail(client, token, base, workflow["id"])
    assert (after["lane_label"], after["line_names"]) == ("actor", "header")
    assert [e.action for e in audit_events(workflow["id"])].count("updated") == 1


def test_the_default_failure_mode_and_its_step_are_stored_together(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Settings Failure Co")
    base = project_base(project["id"])
    workflow, first, _ = built_workflow(client, token, base)
    handler = add_step(client, token, base, workflow["id"], "Stop the work", step_type="user_task")

    stored = _store(
        client, token, base, workflow["id"], default_failure_description="Stop and tell the lead.",
        default_failure_step_id=handler["id"],
    )
    assert stored.status_code == 200, stored.text
    assert (stored.json()["default_failure_description"], stored.json()["default_failure_step_id"]) == (
        "Stop and tell the lead.", handler["id"],
    )

    # Emptying the text with the step cleared in the same request is one change; the step alone is refused.
    cleared = _store(client, token, base, workflow["id"], default_failure_description="", default_failure_step_id=None)
    assert cleared.status_code == 200, cleared.text
    assert (cleared.json()["default_failure_description"], cleared.json()["default_failure_step_id"]) == ("", None)
    refused = _store(client, token, base, workflow["id"], default_failure_step_id=first["id"])
    assert refused.status_code == 400
    assert detail(client, token, base, workflow["id"])["default_failure_step_id"] is None


def test_a_setting_of_an_approved_workflow_is_refused_until_a_revision_is_started(client, admin_token):
    org, project, token = setup(client, admin_token, "WF Settings Approved Co")
    base = project_base(project["id"])
    workflow, _, _ = built_workflow(client, token, base)
    approve(client, token, base, workflow["id"])

    refused = _store(client, token, base, workflow["id"], line_names="hidden")
    assert refused.status_code == 409, refused.text
    assert "Start a revision" in str(refused.json()["detail"])

    start_revision(client, token, base, workflow["id"])
    stored = _store(client, token, base, workflow["id"], line_names="hidden")
    assert stored.status_code == 200, stored.text
    shown = detail(client, token, base, workflow["id"])
    assert (shown["status"], shown["has_pending_revision"], shown["line_names"]) == ("draft", True, "hidden")
    assert [e.action for e in audit_events(workflow["id"])].count("revision_started") == 1
