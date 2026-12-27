"""
Runs the demonstration and browser-test seed scripts end to end through the test client and pins that every module's
registered seed hook for the script runs, in the script's phase order, and that a second run changes nothing.

A hook registered in a phase its script never runs, or a script that stops calling a phase, fails here instead of
leaving a module's sample data silently missing.
"""

from __future__ import annotations

import importlib
from collections import Counter

import pytest

from app.modules.registry import get_module_registry, get_seed_hooks
from app.seeding import context
from app.seeding.context import PHASES
from tests.conftest import auth_headers, login
from tests.seed_routing import route_seed_httpx


def _record_hook_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, str]]:
    """Wraps the hook lookup so each hook a script asks for is recorded as `(target, phase, function)`.

    Args:
        monkeypatch: Restores the lookup after the test.

    Returns:
        The list the hooks are appended to, in the order the scripts ran them.
    """
    calls: list[tuple[str, str, str]] = []

    def recording(target: str, phase: str):
        hooks = get_seed_hooks(target, phase)
        calls.extend((hook.target, hook.phase, hook.function) for hook in hooks)
        return hooks

    monkeypatch.setattr(context, "get_seed_hooks", recording)
    return calls


def _registered(target: str) -> set[tuple[str, str, str]]:
    """Every hook the modules register for a target, as `(target, phase, function)`."""
    return {
        (hook.target, hook.phase, hook.function)
        for definition in get_module_registry().values()
        for hook in definition.seed_hooks
        if hook.target == target
    }


def test_the_browser_test_seed_runs_every_registered_hook_and_a_second_run_changes_nothing(client, admin_token, monkeypatch, capsys):
    route_seed_httpx(client, monkeypatch)
    calls = _record_hook_calls(monkeypatch)
    seed = importlib.import_module("seed_e2e_dataset")
    seed.main()
    assert {call for call in calls} == _registered("e2e")
    phases = [PHASES.index(phase) for _target, phase, _function in calls]
    assert phases == sorted(phases)
    capsys.readouterr()
    seed.main()
    assert "already seeded" in capsys.readouterr().out


def test_the_demonstration_seed_for_testing_runs_every_registered_hook_it_uses(client, admin_token, monkeypatch, capsys):
    route_seed_httpx(client, monkeypatch)
    calls = _record_hook_calls(monkeypatch)
    seed = importlib.import_module("seed_demo_data")
    seed.main(for_testing=True)
    assert {call for call in calls} == _registered("demo")
    phases = [PHASES.index(phase) for _target, phase, _function in calls]
    assert phases == sorted(phases)
    capsys.readouterr()
    seed.main(for_testing=True)
    assert "already seeded" in capsys.readouterr().out
    _assert_product_policy_is_demonstrated(client, seed.PASSWORD)


def _assert_product_policy_is_demonstrated(client, password: str) -> None:
    """Asserts that Falcon-3 and its nested project hold the Product traceability profile, that every rule has a record that
    meets it, and that at least 95% of the checks are met, with exactly the two failures the demonstration explains."""
    headers = auth_headers(login(client, "demo.admin@example.com", password))
    projects = {p["name"]: p for p in client.get("/api/v1/projects", headers=headers).json()}
    met: Counter[str] = Counter()
    unmet: list[tuple[str, str]] = []
    for name in ("Falcon-3 Inspection Drone", "Falcon-3 Avionics Subsystem"):
        base = f"/api/v1/projects/{projects[name]['id']}/modules/traceability"
        rules = [
            r for r in client.get(f"{base}/rules", headers=headers).json()["rules"] if r["source_name"] == "Product traceability"
        ]
        assert len(rules) == 11 and not [r for r in rules if r["problems"]]
        for source in sorted({r["source_type"] for r in rules}):
            for record in client.get(f"{base}/status/{source}", headers=headers).json()["records"]:
                detail = client.get(f"{base}/status/{source}/{record['record_id']}", headers=headers).json()
                for judged in detail["rules"]:
                    if judged["source_name"] != "Product traceability":
                        continue
                    if judged["state"] == "met":
                        met[judged["name"]] += 1
                    else:
                        unmet.append((judged["name"], record["title"]))
    assert sorted(met) == sorted(r["name"] for r in rules)
    assert sorted(unmet) == [
        ("Architecture decisions follow an engagement", "Carry the channel state on the telemetry link"),
        ("Product requirements have a source", "Export the flight log as a signed document"),
    ]
    assert met.total() / (met.total() + len(unmet)) >= 0.95
