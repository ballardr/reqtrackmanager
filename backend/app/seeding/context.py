"""
Module: seeding.context

The shared state of a seed run and the runner of the module hooks.

Responsibilities:
- `SeedContext`: the records one step creates and a later step reads, by name (`ctx.drone`, `ctx.org`), so a module's step
  and the script's own steps hand records to each other without importing each other.
- `run_phase`: calls each module's hooks for one phase of one script, in order.

Design decisions:
- A name is set once by the step that creates the record and read by name afterwards; reading a name no earlier step set
  fails with a message that says so, instead of passing None along.
- Hooks are imported only here, when a phase runs, so the application never loads seed code.
- The phases are fixed and ordered; a hook chooses a phase, not a position between two others.

External dependencies: `app.modules.registry`.
"""

from __future__ import annotations

import importlib
from types import ModuleType
from typing import Any

from app.modules.registry import get_seed_hooks

#: The phases of a seed script, in the order they run: `prepare` (switch a module on before a project is created),
#: `records` (each module's own records), `links` (links and relations that need records from several modules),
#: `template_projects` (module settings on the template projects, before a project is created from one),
#: `template_children` (module settings on the projects created from a template), `decorations` (tags, references and
#: placements on module records), `late_records` (records of a module that is switched on only after the projects and
#: templates exist), `finish` (records that must be created last) and `summary` (the lines the script prints about each
#: module).
PHASES = ("prepare", "records", "links", "template_projects", "template_children", "decorations", "late_records", "finish", "summary")


class SeedContext:
    """The named records of one seed run."""

    def __init__(self, **values: Any) -> None:
        """Starts the context with the given values."""
        object.__setattr__(self, "_values", dict(values))

    def __getattr__(self, name: str) -> Any:
        """Returns a value set earlier.

        Raises:
            AttributeError: No earlier step set `name`.
        """
        values = object.__getattribute__(self, "_values")
        if name not in values:
            raise AttributeError(f"the seed context has no {name!r}: the step that creates it has not run yet")
        return values[name]

    def __setattr__(self, name: str, value: Any) -> None:
        """Sets a value for later steps."""
        object.__getattribute__(self, "_values")[name] = value

    def publish(self, **values: Any) -> None:
        """Sets several values at once.

        Args:
            values: Name to value.
        """
        object.__getattribute__(self, "_values").update(values)


def module_seed(module_key: str, target: str = "demo") -> ModuleType:
    """Returns a module's seed helpers for one script, for a script that builds records of several modules itself.

    Args:
        module_key: The module's key, as in `ModuleDefinition.key`.
        target: The seed script's target (`"demo"` or `"e2e"`).

    Returns:
        The module's `seed_<target>` module.

    Raises:
        ModuleNotFoundError: The module has no seed file for that target.
    """
    return importlib.import_module(f"app.modules.{module_key}.seed_{target}")


def run_phase(ctx: SeedContext, target: str, phase: str) -> None:
    """Calls every module's hooks for one phase of one seed script.

    Args:
        ctx: The run's context, passed to each hook.
        target: `"demo"` or `"e2e"`.
        phase: A name from `PHASES`.

    Raises:
        ValueError: `phase` is not one of `PHASES`.
    """
    if phase not in PHASES:
        # phase-wording-ok: a step of a seed script, not a workflow position
        raise ValueError(f"unknown seed phase {phase!r}; the phases are {', '.join(PHASES)}")
    for hook in get_seed_hooks(target, phase):
        module_name, _, function_name = hook.function.partition(":")
        getattr(importlib.import_module(module_name), function_name)(ctx)
