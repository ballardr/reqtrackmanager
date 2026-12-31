#!/usr/bin/env python3
"""
Module: check_form_stories

Fails when a frontend form has no Storybook story, so the runtime forms harness (`frontend/src/testing/formConformance.ts`,
run after every story by `.storybook/preview.tsx`) has a form to read. A new form without a story is invisible to it.

A form is a non-story `.tsx` file that renders `<FormActions`. It is covered when a story file imports it, or a story
file imports a file that imports it (the page or panel that opens it), or it sits beside its own `*.stories.tsx`. The
create form of every registered artefact type (`scripts/create_form_registry.json`) must be covered more strictly: by a
story that imports it or sits beside it, because the type's whole create dialog is what the harness must read, not the
page that happens to open it.

Design notes:
- Import edges are read from relative `import`/`from` specifiers; a path alias is not used in this repository.
- No baseline: a form with no story gets one.
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
REGISTRY = Path(__file__).resolve().parent / "create_form_registry.json"

IMPORT = re.compile(r"""(?:from|import)\s+["']([^"']+)["']""")

# The shared dialog and form components that render FormActions for others: they are exercised through every form.
NOT_FORMS = {"components/FormActions.tsx", "components/Modal.tsx", "components/ModalBase.tsx", "components/SidePanel.tsx",
             "components/DialogHeader.tsx", "components/Popover.tsx", "components/useDialogGuard.tsx"}


def resolve(base: Path, spec: str) -> Path | None:
    """Resolves a relative import specifier to the file it names.

    Args:
        base: The importing file.
        spec: The specifier as written.

    Returns:
        The file, or None for a package import or a path that is not a source file.
    """
    if not spec.startswith("."):
        return None
    target = (base.parent / spec).resolve()
    for candidate in (target, target.with_suffix(".tsx"), target.with_suffix(".ts"), target / "index.tsx", target / "index.ts"):
        if candidate.is_file():
            return candidate
    return None


def import_graph(files: list[Path]) -> dict[Path, set[Path]]:
    """Builds the import graph of the frontend source.

    Args:
        files: Every `.ts` and `.tsx` file under `frontend/src`.

    Returns:
        For each file, the files it imports.
    """
    graph: dict[Path, set[Path]] = {}
    for path in files:
        text = path.read_text(encoding="utf-8")
        graph[path] = {found for spec in IMPORT.findall(text) if (found := resolve(path, spec)) is not None}
    return graph


def find_problems() -> list[str]:
    """Finds the forms with no story and the registered create forms with no direct story.

    Returns:
        One message per problem, each file once; empty when every form is covered.
    """
    files = [p for p in SRC.rglob("*") if p.suffix in {".ts", ".tsx"}]
    graph = import_graph(files)
    stories = [p for p in files if p.name.endswith(".stories.tsx")]
    direct = {dep for story in stories for dep in graph[story]}
    imported_by: dict[Path, set[Path]] = {}
    for path, deps in graph.items():
        for dep in deps:
            imported_by.setdefault(dep, set()).add(path)

    def has_own_story(form: Path) -> bool:
        return form.with_name(form.stem + ".stories.tsx").exists() or form in direct

    forms = [
        p for p in files
        if p.suffix == ".tsx" and not p.name.endswith(".stories.tsx")
        and p.relative_to(SRC).as_posix() not in NOT_FORMS
        and "<FormActions" in p.read_text(encoding="utf-8")
    ]
    problems = []
    for form in sorted(forms):
        rel = form.relative_to(SRC).as_posix()
        if has_own_story(form) or any(importer in direct for importer in imported_by.get(form, ())):
            continue
        problems.append(f"{rel}: renders FormActions and no story imports it or a file that imports it")

    registry = {k: v for k, v in json.loads(REGISTRY.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    for artefact, entry in sorted(registry.items()):
        create = entry.get("create")
        if create and not has_own_story(SRC / create):
            problems.append(f"{create}: the create form of {artefact} needs a story of its own (one that imports it)")

    return sorted(set(problems))


def main() -> int:
    """Prints what failed.

    Returns:
        0 when every form is covered, 1 otherwise.
    """
    problems = find_problems()
    if problems:
        print("Forms without a story the conformance harness can read:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("OK: every form has a story the conformance harness reads.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
