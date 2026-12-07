"""Every write to a group's membership goes through `services.group_membership`, and every file that creates or
deletes another group-owned row (a group, a manager entry, a role grant) records it, so a change to a group is never
missing from its history."""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
MEMBERSHIP_MODELS = {"OrgGroupMember", "ProjectGroupMember"}
MEMBERSHIP_WRITER = APP / "services" / "group_membership.py"
#: Models whose rows a group owns; a file writing one must record the change.
GROUP_OWNED_MODELS = {
    "OrgGroup", "ProjectGroup", "GroupManager", "ProjectGroupRole", "OrgGroupProjectRole", "GroupModuleRole",
    "ProjectGroupModuleRole", "GroupCustomRoleGrant", "ProjectGroupCustomRoleGrant",
}
#: What shows a file records its group changes: the shared writers, or an audit event of the group's own entity types.
RECORDERS = (
    "group_audit", "group_membership", "group_managers",
    'entity_type="org_group_project_role"', 'entity_type="group_module_role"', 'entity_type="group_custom_role_grant"',
    "AUDIT_ENTITY_TYPE",
)
UNAUDITED: dict[str, str] = {}


def _python_files():
    for path in sorted(APP.rglob("*.py")):
        relative = path.relative_to(APP).as_posix()
        if relative.startswith(("models/", "migrations/")) or "/tests/" in relative or "/migrations/" in relative:
            continue
        yield path, relative


def _writes(tree: ast.AST, models: set[str]) -> list[tuple[int, str]]:
    """The constructor calls and `delete(Model)` calls naming one of `models`."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
        if name in models:
            found.append((node.lineno, f"{name}(...)"))
        elif name == "delete" and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id in models:
            found.append((node.lineno, f"delete({node.args[0].id})"))
    return found


def test_membership_rows_are_written_only_by_the_membership_service():
    offenders = []
    for path, relative in _python_files():
        if path == MEMBERSHIP_WRITER:
            continue
        for line, what in _writes(ast.parse(path.read_text()), MEMBERSHIP_MODELS):
            offenders.append(f"{relative}:{line} {what}")
    assert not offenders, "Write group membership through services.group_membership: " + ", ".join(offenders)


def test_files_that_write_group_owned_rows_record_the_change():
    offenders = []
    for path, relative in _python_files():
        text = path.read_text()
        if not _writes(ast.parse(text), GROUP_OWNED_MODELS) or relative in UNAUDITED:
            continue
        if not any(marker in text for marker in RECORDERS):
            offenders.append(relative)
    assert not offenders, "These files write group-owned rows without recording them: " + ", ".join(offenders)
