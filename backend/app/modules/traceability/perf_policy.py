"""
Module: modules.traceability.perf_policy

The governance policy the performance tooling measures the product with (`ModuleDefinition.perf_policy`): the product
traceability policy of the demonstration, and that policy grown to any number of rules.

Responsibilities:
- `prepare`: creates the record types and the named records the policy refers to, in one organisation.
- `measured_policy_file`: the policy file with the number of rules and the projects asked for.
- `apply`: imports that file through the preview and apply routes the screens use.

Design decisions:
- The rules are the ones of `product_policy.product_policy_file`, so what is measured is the policy people see demonstrated.
- The generated rules ask for a link between two record types, cycling through the types so every governed type carries more
  rules. Their level is Warning or Informational and they refuse no link, so the writes that succeed without them succeed
  with them. One in ten also blocks the approval of an Architecture decision and asks for a link the drawn policy asks for
  too, so a status change is checked against more rules and not refused for another reason.
- A refusal stops the run: figures taken with half a policy would be read as the whole policy's.

Dependencies: `product_policy`; `services.perf_dataset.policies` for the API it is given.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.modules.traceability.product_policy import PRODUCT, PRODUCT_REQUIREMENT, product_policy_file
from app.services.perf_dataset.policies import OrgApi, PolicyError, PolicyRequest

RULES_SECTION = "traceability:traceability_rules"
#: The records the policy's conditions name, owned by the organisation.
NAMED_PERSONA, NAMED_GROUP = "Field Inspector", "Regulators"
#: The record types the generated rules judge and the types they ask for a link to.
_JUDGED = (
    "requirement", "decision", "pain_point", "strategy", "open_question", "enhancement_request", "risk", "persona",
    "architecture_element", "architecture_diagram",
)
_LINKED = ("requirement", "decision", "risk", "persona", "stakeholder", "pain_point", "engagement", "change_request")
#: One generated rule in this many blocks an approval.
_BLOCKING_EVERY = 10


def prepare(api: OrgApi) -> None:
    """Creates the record types and the named records of the policy in one organisation (`PerfPolicy.prepare`)."""
    api.post("requirement-types", {"name": PRODUCT_REQUIREMENT})
    api.post("modules/decisions/decision-types", {"name": PRODUCT})
    api.post("modules/context_strategy/strategy-types", {"name": PRODUCT})
    api.post("modules/stakeholders/personas", {"name": NAMED_PERSONA})
    api.post("modules/stakeholders/stakeholder-groups", {"name": NAMED_GROUP})


def _link(target: str, direction: str) -> dict[str, Any]:
    """A requirement for at least one link of any type to a record of `target`."""
    return {
        "op": "link", "link_types": {"mode": "any"}, "direction": direction,
        "targets": [{"artefact_type": target, "subtype": None}], "min": 1, "max": None, "label": "",
    }


def generated_rules(count: int, first_position: int) -> list[dict[str, Any]]:
    """`count` rules as a policy file writes them, each a different pair of record types and direction.

    Args:
        count: How many to write.
        first_position: The `sort_order` of the first.
    """
    pairs = [
        (judged, linked, direction)
        for direction in ("outgoing", "incoming") for linked in _LINKED for judged in _JUDGED if judged != linked
    ]
    rules = []
    for number in range(count):
        blocking = number % _BLOCKING_EVERY == 0
        judged, linked, direction = pairs[number % len(pairs)]
        if blocking:
            judged, linked, direction = "decision", ("requirement", "engagement")[number // _BLOCKING_EVERY % 2], "outgoing"
        rules.append({
            "kind": "traceability_rules", "name": f"Measured rule {number + 1:03d}",
            "description": "Generated to measure a policy with many rules.", "source_type": judged,
            "source_subtype": "Architecture" if blocking else None, "level": "warning" if number % 2 else "informational",
            "enabled": True, "sort_order": first_position + number, "applies_when": None, "requires": _link(linked, direction),
            "enforce_at": None, "refuse_link": False, "refuse_move": blocking,
            "refuse_move_states": ["approved"] if blocking else None,
        })
    return rules


def measured_policy_file(rules: int, project_codes: Sequence[str]) -> dict[str, Any]:
    """The policy file with `rules` rules, for the projects given or, with none given, for every project.

    Raises:
        PolicyError: If fewer rules are asked for than the policy has.
    """
    file = product_policy_file(project_codes)
    profile = file["profiles"][0]
    drawn = profile["policies"][RULES_SECTION]
    if rules < len(drawn):
        raise PolicyError(f"the policy has {len(drawn)} rules; {rules} were asked for")
    profile["policies"][RULES_SECTION] = [*drawn, *generated_rules(rules - len(drawn), len(drawn))]
    if not project_codes:
        profile["target_kind"] = "all_projects"
    return file


def apply(api: OrgApi, request: PolicyRequest) -> int:
    """Imports the policy into one organisation (`PerfPolicy.apply`); returns how many rules are in force.

    Raises:
        PolicyError: If the import is refused or any part of the file cannot be imported.
    """
    if request.rules == 0 or request.reach == 0:
        return 0
    file = measured_policy_file(request.rules, request.project_codes)
    base = "modules/traceability/policy-files"
    plan = api.post(f"{base}/preview", {"file": file})
    problems = plan["warnings"] + [warning for profile in plan["profiles"] for warning in profile["warnings"]]
    if problems or not plan["can_apply"]:
        raise PolicyError(f"the policy cannot be put in force whole: {'; '.join(problems) or 'nothing to import'}")
    api.post(f"{base}/apply", {"file": file, "preview_digest": plan["digest"]})
    return request.rules
