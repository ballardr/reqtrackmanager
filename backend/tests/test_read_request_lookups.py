"""
Module: tests.test_read_request_lookups

A read request reuses its configuration lookups the way a write request does (`app.lookup_cache.LookupReuseMiddleware`).

The screens of a project open with several module-state reads (enabled modules, navigation names, code prefixes, the
module list, definition control). Each asked the same organisation, entitlement, server-setting and switch questions
once per module and sub-component, so one screen ran thousands of identical statements and its latency grew with the
number of modules and with every concurrent user. These tests fail when a read request goes back to that shape.
"""

from __future__ import annotations

import pytest
from sqlalchemy import event

from app.database import engine
from app.modules.registry import get_module_registry
from tests.conftest import auth_headers, create_org_admin_in, create_project
from tests.test_scaling_shapes import _enable_every_module

#: Each read below issued 146 to 2,150 statements with every module on before reuse applied to reads.
_PROJECT_READS = {
    "enabled-modules": 160,
    "nav-labels": 110,
    "code-prefixes": 130,
    "definition-control": 100,
    "modules": 110,
    "group-role-options": 100,
}


@pytest.fixture
def project_with_every_module(client, admin_token):
    """An organisation administrator's token and a project of an organisation with every module and sub-component on."""
    org, token = create_org_admin_in(client, admin_token, "Read Lookup Org")
    _enable_every_module(client, token, org["id"])
    project = create_project(client, token, org["id"], "Read Lookup Project")
    return token, project["id"]


def _statements_of(client, path: str, token: str) -> list[str]:
    """The SQL statements one GET of `path` runs, after one warm-up call."""
    statements: list[str] = []

    def record(_conn, _cursor, statement, *_args) -> None:
        statements.append(" ".join(statement.split()))

    assert client.get(path, headers=auth_headers(token)).status_code == 200
    event.listen(engine, "before_cursor_execute", record)
    try:
        response = client.get(path, headers=auth_headers(token))
    finally:
        event.remove(engine, "before_cursor_execute", record)
    assert response.status_code == 200, response.text
    return statements


@pytest.mark.parametrize("suffix", sorted(_PROJECT_READS))
def test_a_project_read_runs_a_bounded_number_of_statements(client, project_with_every_module, suffix):
    """A read of module state stays within its ceiling with every module on."""
    token, project_id = project_with_every_module
    assert len(get_module_registry()) >= 9
    statements = _statements_of(client, f"/api/v1/projects/{project_id}/{suffix}", token)
    assert len(statements) <= _PROJECT_READS[suffix], f"{suffix} ran {len(statements)} statements"


def test_a_read_asks_each_configuration_table_no_more_than_once_per_module_key(client, project_with_every_module):
    """The module list reads the server settings and the project's organisation once, not once per module."""
    token, project_id = project_with_every_module
    statements = _statements_of(client, f"/api/v1/projects/{project_id}/modules", token)
    settings = [s for s in statements if "FROM server_settings" in s]
    organisation_ids = [s for s in statements if s.startswith("SELECT projects.organization_id FROM projects")]
    assert len(settings) <= 2, settings
    assert len(organisation_ids) <= 2, organisation_ids
