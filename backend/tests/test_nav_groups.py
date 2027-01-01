"""Page groups of the navigation (`registry.NavGroup`): the declarations agree, the wire carries them, and a name
given to a group's rail entry is accepted.

A group is one rail entry and one tab strip for entries of one module or several, so the registry must not hold two
labels for one group key or two members in one place, and the navigation names must treat the group as an entry.
"""

# module-ownership-ok: page groups are a core navigation mechanism spanning modules; Context & Strategy is the sample module
from __future__ import annotations

from app.modules.registry import ModuleNavEntry, NavGroup, get_module_registry, nav_group_problems
from app.services.nav_labels import GROUP_KEY_PREFIX, valid_keys
from tests.conftest import auth_headers

GROUPS = {
    "decisions": ("Decisions", {"decisions", "context_strategy"}),
    "strategy": ("Strategy", {"context_strategy"}),
}


def _members(group_key: str) -> list[tuple[str, ModuleNavEntry]]:
    found = []
    for module_key, module in get_module_registry().items():
        manifest = module.frontend_manifest
        for entry in manifest.all_nav_entries() if manifest else ():
            if entry.group is not None and entry.group.key == group_key:
                found.append((module_key, entry))
    return found


def test_registered_groups_are_consistent() -> None:
    """No two members of a group disagree on its label or share a place in its tab strip."""
    assert nav_group_problems() == []


def test_the_declared_groups_and_their_members() -> None:
    """Decisions, Open questions and Options comparisons share a group across two modules; Strategies and Guiding
    principles share one inside Context & Strategy; Pain points stands alone."""
    for key, (label, modules) in GROUPS.items():
        members = _members(key)
        assert {entry.group.label for _, entry in members if entry.group} == {label}
        assert {module for module, _ in members} == modules
    assert [e.nav_label for _, e in sorted(_members("decisions"), key=lambda m: m[1].group.order if m[1].group else 0)] == [
        "Decisions", "Open questions", "Options comparisons",
    ]
    assert [e.nav_label for _, e in sorted(_members("strategy"), key=lambda m: m[1].group.order if m[1].group else 0)] == [
        "Strategies", "Guiding principles",
    ]
    pain = [e for _, e in _all_entries() if e.nav_label == "Pain points"]
    assert [e.group for e in pain] == [None]


def _all_entries() -> list[tuple[str, ModuleNavEntry]]:
    return [
        (key, entry)
        for key, module in get_module_registry().items()
        for entry in (module.frontend_manifest.all_nav_entries() if module.frontend_manifest else ())
    ]


def test_problems_name_a_label_clash_and_a_shared_place() -> None:
    """A group key with two labels, and two entries in one place, are reported."""
    from dataclasses import replace

    registry = dict(get_module_registry())
    decisions = registry["decisions"]
    assert decisions.frontend_manifest is not None
    clash = replace(decisions.frontend_manifest, nav_group=NavGroup(key="decisions", label="Decision log", order=0))
    problems = nav_group_problems({**registry, "decisions": replace(decisions, frontend_manifest=clash)})
    assert any("two labels" in problem for problem in problems)

    twin = replace(decisions.frontend_manifest, nav_group=NavGroup(key="strategy", label="Strategy", order=0))
    problems = nav_group_problems({**registry, "decisions": replace(decisions, frontend_manifest=twin)})
    assert any("gives order 0" in problem for problem in problems)


def test_enabled_modules_carry_each_entrys_group(client, admin_token) -> None:
    """The wire shape names a group on its entries, in the primary entry's `nav_group` and each additional entry's `group`."""
    from app.modules.context_strategy.tests.test_context_strategy_api import _setup

    _, project, token = _setup(client, admin_token, "Nav Group Wire Co")
    resp = client.get(f"/api/v1/projects/{project['id']}/enabled-modules", headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    strategy = next(m["frontend_manifest"] for m in resp.json() if m["module_key"] == "context_strategy")
    assert strategy["nav_group"] == {"key": "strategy", "label": "Strategy", "order": 0}
    groups = {e["nav_label"]: e["group"] for e in strategy["additional_nav_entries"]}
    assert groups["Guiding principles"] == {"key": "strategy", "label": "Strategy", "order": 1}
    assert groups["Open questions"] == {"key": "decisions", "label": "Decisions", "order": 1}
    assert groups["Pain points"] is None


def test_a_group_is_listed_as_a_navigation_entry_while_two_members_are_in_effect(client, admin_token) -> None:
    """The names panel lists `group:<key>` (with no route) before the first member of a group that has two members
    in effect, accepts a name for it, and drops it once a member's sub-component is off."""
    from app.modules.context_strategy.tests.test_context_strategy_api import _setup

    _, project, token = _setup(client, admin_token, "Nav Group Names Co")
    headers = auth_headers(token)
    url = f"/api/v1/projects/{project['id']}/nav-labels"

    items = client.get(url, headers=headers).json()["items"]
    keys = [item["key"] for item in items]
    assert f"{GROUP_KEY_PREFIX}strategy" in keys
    group = next(item for item in items if item["key"] == f"{GROUP_KEY_PREFIX}strategy")
    assert group["label"] == "Strategy" and group["path"] is None and group["module_key"] is None
    assert keys.index(f"{GROUP_KEY_PREFIX}strategy") < keys.index("context_strategy:strategies")

    assert f"{GROUP_KEY_PREFIX}strategy" in valid_keys()
    saved = client.put(url, json={"names": {f"{GROUP_KEY_PREFIX}strategy": "Direction"}}, headers=headers)
    assert saved.status_code == 200, saved.text
    named = next(i for i in client.get(url, headers=headers).json()["items"] if i["key"] == f"{GROUP_KEY_PREFIX}strategy")
    assert named["effective"] == "Direction"

    base = f"/api/v1/projects/{project['id']}/modules/context_strategy/subcomponents"
    for sub in ("strategy", "guiding_principle"):
        assert client.put(f"{base}/{sub}", json={"enabled": False}, headers=headers).status_code == 200
    keys = [item["key"] for item in client.get(url, headers=headers).json()["items"]]
    assert f"{GROUP_KEY_PREFIX}strategy" not in keys
