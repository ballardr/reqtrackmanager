"""
Pins the seed hook extension point: every registered module declares its demonstration and browser-test seed steps
(`ModuleDefinition.seed_hooks`) or says why it has none (`no_seed`), each hook names a real phase and function, and a
seed context fails loudly on a value no earlier step set.
"""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.modules.registry import SeedHook, get_module_registry, get_seed_hooks
from app.seeding.context import PHASES, SeedContext, module_seed, run_phase

TARGETS = {"demo", "e2e", "repo_demo"}


def test_every_module_has_seed_hooks_or_a_reason():
    missing = [m.key for m in get_module_registry().values() if not m.seed_hooks and not m.no_seed.strip()]
    assert missing == [], f"modules with neither seed_hooks nor no_seed: {missing}"


def test_a_module_with_hooks_gives_no_reason_for_having_none():
    contradictory = [m.key for m in get_module_registry().values() if m.seed_hooks and m.no_seed]
    assert contradictory == []


def test_every_hook_names_a_known_target_a_known_phase_and_an_importable_function():
    for module in get_module_registry().values():
        for hook in module.seed_hooks:
            assert hook.target in TARGETS, (module.key, hook)
            assert hook.phase in PHASES, (module.key, hook)
            package, _, function = hook.function.partition(":")
            assert package.startswith(f"app.modules.{module.key}."), (module.key, hook)
            assert callable(getattr(importlib.import_module(package), function)), (module.key, hook)


def test_a_module_does_not_register_the_same_step_twice():
    for module in get_module_registry().values():
        keys = [(h.target, h.phase, h.function) for h in module.seed_hooks]
        assert len(keys) == len(set(keys)), module.key


def test_hooks_come_back_by_ascending_order_for_one_target_and_phase():
    hooks = get_seed_hooks("demo", "records")
    assert hooks and all(isinstance(h, SeedHook) for h in hooks)
    assert [h.order for h in hooks] == sorted(h.order for h in hooks)
    assert all(h.target == "demo" and h.phase == "records" for h in hooks)


def test_a_phase_with_no_hooks_is_empty():
    assert get_seed_hooks("e2e", "finish") == []


def test_the_context_returns_published_values_and_names_a_missing_one():
    ctx = SeedContext(org={"id": "o"})
    ctx.publish(drone={"id": "d"})
    ctx.extra = 3
    assert (ctx.org["id"], ctx.drone["id"], ctx.extra) == ("o", "d", 3)
    with pytest.raises(AttributeError, match="no 'gps_req'"):
        _ = ctx.gps_req


def test_an_unknown_phase_is_refused():
    with pytest.raises(ValueError, match="unknown seed phase"):
        run_phase(SeedContext(), "demo", "nonsense")


def test_a_module_seed_file_loads_by_key():
    assert module_seed("decisions").__name__ == "app.modules.decisions.seed_demo"
    with pytest.raises(ModuleNotFoundError):
        module_seed("decisions", "nonsense")


def test_the_repository_demo_script_runs_only_the_phases_it_calls():
    phases = {hook.phase for definition in get_module_registry().values() for hook in definition.seed_hooks if hook.target == "repo_demo"}
    assert phases == {"prepare", "records"}


def test_the_modules_load_no_seed_code_and_a_seed_script_can_load_first():
    """A module definition that reaches seed code would load it into the application, and an import cycle would stop every
    seed script, whose first import is the seed context. Each needs a process that has imported nothing yet."""
    checks = "import sys, app.modules; print([m for m in sys.modules if m.startswith('app.seeding')])", "import app.seeding.context; print([])"
    backend = Path(__file__).resolve().parents[1]
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", code], cwd=backend, env={**os.environ, "PYTHONPATH": str(backend)}, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) for code in checks
    ]
    for run in runs:
        output, error = run.communicate(timeout=120)
        assert run.returncode == 0, error
        assert output.strip() == "[]"
