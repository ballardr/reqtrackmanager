"""
Module: services.perf_dataset.policies

Puts a named governance policy in force over a generated dataset, so one set of records is measured with and without it.

Responsibilities:
- `policy_request`: reads a policy's size and reach from the profiles document.
- `prepare_policies`: asks every module with a `PerfPolicy` to create what its rules name, while the dataset is built.
- `apply_policy`: puts a policy in force in every generated organisation of a restored dataset, and says which projects it
  reaches.

Design decisions:
- A policy is applied after a snapshot is restored and is no part of the dataset's identity, so a run with a policy and a run
  without one read identical records.
- It goes in through the application's API as an organisation administrator, never as rows, so what is measured is what the
  product itself writes.
- The rules belong to the module that governs records (`ModuleDefinition.perf_policy`); nothing here names one.

Dependencies: `modules.registry`; an httpx-compatible client.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Organization
from app.models.project import Project
from app.modules.registry import get_perf_policies
from app.services.perf_dataset.spec import ProfileError

API = "/api/v1"
NO_POLICY = "none"


class PolicyError(RuntimeError):
    """A policy could not be prepared or put in force; the message names the call and the status."""


@dataclass(frozen=True)
class OrgApi:
    """The application's API as one organisation's administrator.

    Attributes:
        client: An httpx-compatible client for the running application.
        headers: The administrator's Authorization header.
        organization_id: The organisation.
    """

    client: Any
    headers: dict
    organization_id: str

    def _body(self, response: Any, what: str) -> Any:
        if response.status_code >= 400:
            raise PolicyError(f"{what} failed with {response.status_code}: {response.text[:300]}")
        return response.json() if response.content else None

    def get(self, path: str) -> Any:
        """The JSON body of a GET below the organisation's address. Raises `PolicyError` when it is refused."""
        return self._body(self.client.get(f"{API}/orgs/{self.organization_id}/{path}", headers=self.headers), f"GET {path}")

    def post(self, path: str, body: dict) -> Any:
        """The JSON body of a POST below the organisation's address. Raises `PolicyError` when it is refused."""
        return self._body(self.client.post(f"{API}/orgs/{self.organization_id}/{path}", json=body, headers=self.headers), f"POST {path}")


@dataclass(frozen=True)
class PolicyRequest:
    """How much of a policy to put in force and where.

    Attributes:
        rules: How many rules to have in force; a module adds generated rules to its own until it has as many.
        reach: The share of each organisation's projects the policy reaches (1.0 for all of them).
        project_codes: The codes of the projects reached in the organisation at hand; empty when it reaches them all.
    """

    rules: int
    reach: float
    project_codes: tuple[str, ...] = ()


def policy_request(profiles: dict, name: str) -> PolicyRequest:
    """Reads a policy of the profiles document.

    Args:
        profiles: The parsed `profiles.yaml`.
        name: A key of its `policies` section.

    Raises:
        ProfileError: If the policy is not defined or its numbers are out of range.
    """
    policies = profiles.get("policies") or {}
    if name not in policies:
        raise ProfileError(f"unknown policy {name!r}; defined: {', '.join(sorted(policies))}")
    rules, reach = policies[name].get("rules"), policies[name].get("reach")
    if isinstance(rules, bool) or not isinstance(rules, int) or rules < 0:
        raise ProfileError(f"profiles: policies.{name}.rules must be a whole number >= 0, got {rules!r}")
    if isinstance(reach, bool) or not isinstance(reach, int | float) or not 0 <= reach <= 1:
        raise ProfileError(f"profiles: policies.{name}.reach must be between 0 and 1, got {reach!r}")
    return PolicyRequest(rules=rules, reach=float(reach))


def share_of(items: Sequence[Any], reach: float) -> list[Any]:
    """An evenly spaced share of `items`, at least one of them when `reach` is above 0."""
    chosen = [item for index, item in enumerate(items) if int((index + 1) * reach + 1e-9) > int(index * reach + 1e-9)]
    return chosen or list(items[:1] if reach > 0 else [])


def prepare_policies(api: OrgApi) -> None:
    """Creates, in one organisation, what every module's policy names."""
    for policy in get_perf_policies():
        policy.prepare(api)


def apply_policy(db: Session, api_for: Any, request: PolicyRequest) -> dict[str, Any]:
    """Puts a policy in force in every generated organisation.

    Args:
        db: A session on the application's database, used only to list the organisations and projects.
        api_for: `(organisation, its 1-based position) -> OrgApi`.
        request: The policy's size and reach.

    Returns:
        `{"rules": rules in force in each organisation, "project_ids": the projects reached}`.

    Raises:
        PolicyError: If a call is refused.
    """
    reached: list[str] = []
    in_force = 0
    organisations = list(db.scalars(select(Organization).where(Organization.name.like("Perf Org %")).order_by(Organization.name)))
    for position, organisation in enumerate(organisations, start=1):
        projects = list(db.scalars(select(Project).where(Project.organization_id == organisation.id).order_by(Project.name, Project.id)))
        chosen = share_of(projects, request.reach)
        everywhere = len(chosen) == len(projects)
        here = PolicyRequest(request.rules, request.reach, () if everywhere else tuple(p.code for p in chosen))
        api = api_for(organisation, position)
        in_force = sum(policy.apply(api, here) for policy in get_perf_policies())
        reached.extend(str(p.id) for p in chosen)
    return {"rules": in_force, "project_ids": reached}
