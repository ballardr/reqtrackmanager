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
    _assert_comparisons_are_demonstrated(client, seed.PASSWORD)


def _assert_comparisons_are_demonstrated(client, password: str) -> None:
    """Asserts that Falcon-3 holds one comparison of each kind the demonstration explains, each in the state it explains."""
    headers = auth_headers(login(client, "demo.admin@example.com", password))
    drone = next(p for p in client.get("/api/v1/projects", headers=headers).json() if p["name"] == "Falcon-3 Inspection Drone")
    base = f"/api/v1/projects/{drone['id']}/modules/decisions/comparisons"
    held = {c["title"]: c for c in client.get(base, headers=headers).json()}

    def read(title: str, part: str) -> dict:
        response = client.get(f"{base}/{held[title]['id']}/{part}", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    assert {title: c["status"] for title, c in held.items()} == {
        "Choose the positioning source for close inspection": "concluded",
        "Choose a fleet maintenance system": "in_progress",
        "Prioritise the Pain Points for the next release": "in_progress",
        "Evaluate the battery supply tender": "in_progress",
        "Choose the ground crew tablet": "in_progress",
        "Choose the landing gear material": "approved",
    }
    positioning = read("Choose the positioning source for close inspection", "ranking")["options"]
    assert sorted((o["state"], o["rank"], o["is_recommended"]) for o in positioning) == [
        ("ranked", 1, False), ("ranked", 2, True), ("ruled_out", None, False),
    ]
    assert read("Choose a fleet maintenance system", "ranking")["proposed_values"] == 1
    assert read("Prioritise the Pain Points for the next release", "weight-judgements")["conflicts"]
    assert read("Evaluate the battery supply tender", "evaluators")["scoring_stage"] == "moderation"
    assert read("Evaluate the battery supply tender", "moderation?show=marked")["total_count"] > 0
    assert read("Choose the ground crew tablet", "evaluators")["scoring_stage"] == "scoring"
    enforced = {
        title: ([c["label"] for c in found["items"] if c["enforced_by_type"]], [gap["label"] for gap in found["enforced_gaps"]])
        for title in ("Evaluate the battery supply tender", "Choose a fleet maintenance system", "Choose the ground crew tablet")
        for found in [read(title, "criteria")]
    }
    assert enforced == {
        "Evaluate the battery supply tender": (["Compliance with the mandatory conditions"], []),
        "Choose a fleet maintenance system": (["Data stays in the country"], []),
        "Choose the ground crew tablet": ([], ["Data stays in the country"]),
    }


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
