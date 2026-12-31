/**
 * Module: components/ProjectGroupRolesField
 *
 * The module and custom roles a project group holds, as one multi-select: a role is granted or revoked as it is ticked.
 *
 * Responsibilities: list the roles the project offers under their kind and report each change; show the held roles
 * read-only for a group whose roles something requires.
 *
 * Design decisions: custom roles need the right a custom role grant to a person needs, so without it they are listed but
 * unavailable, with the reason. A held role the project does not offer (a module switched off) stays listed so it can
 * be revoked. A role carried by another role the group holds is ticked and unavailable, with its source.
 *
 * Dependencies: `MultiSelectDropdown`, `FieldShell`.
 */
import { useId } from "react";

import type { GroupRoleOption, GroupRoleOptions, ProjectGroup } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { FieldShell } from "./FieldHelp";
import { MultiSelectDropdown, type MultiSelectOption } from "./MultiSelectDropdown";

/** @param group A project group. @returns The roles it holds as `(kind, key)` pairs with the name known for each. */
function heldRoles(group: ProjectGroup): GroupRoleOption[] {
  return [
    ...(group.module_roles ?? []).map((r): GroupRoleOption => ({ kind: "module", key: `${r.module_key}:${r.role_key}`, label: r.role_key })),
    ...(group.custom_roles ?? []).map((r): GroupRoleOption => ({ kind: "custom", key: r.id, label: r.name })),
  ];
}

/**
 * @param group The group whose roles are shown.
 * @param offered The roles the project offers and whether the caller may grant custom roles.
 * @param onToggle Grants (`true`) or revokes a role.
 */
export function ProjectGroupRolesField({
  group, offered, onToggle,
}: { group: ProjectGroup; offered: GroupRoleOptions; onToggle: (role: GroupRoleOption, grant: boolean) => void }) {
  const strings = useStrings();
  const controlId = useId();
  const held = heldRoles(group);
  const heldKeys = new Set(held.map((r) => `${r.kind}:${r.key}`));
  const through = new Map((group.module_roles ?? []).map((r) => [`module:${r.module_key}:${r.role_key}`, r.through]));
  const known = new Set(offered.options.map((r) => `${r.kind}:${r.key}`));
  const locked = (group.required_by?.length ?? 0) > 0;
  const all = [...offered.options, ...held.filter((r) => !known.has(`${r.kind}:${r.key}`))];

  const rows: MultiSelectOption[] = [];
  for (const kind of ["module", "custom"] as const) {
    all.filter((r) => r.kind === kind).forEach((role, index) => {
      const checked = heldKeys.has(`${role.kind}:${role.key}`);
      const noRight = role.kind === "custom" && !offered.may_grant_custom_roles;
      const label = offered.options.find((o) => o.kind === role.kind && o.key === role.key)?.label ?? role.label;
      const source = through.get(`${role.kind}:${role.key}`);
      const reason = source ? strings.membersTable.moduleRoleThroughLocked(source)
        : locked ? strings.admin.requiredGroupRolesLocked
        : noRight ? strings.admin.customRoleGrantNotAllowed : undefined;
      rows.push({
        value: `${role.kind}:${role.key}`, label: source ? strings.membersTable.moduleRoleThrough(label, source) : label, checked,
        disabled: reason !== undefined, title: reason,
        optionLabel: checked ? strings.membersTable.revokeRole(label, group.name) : strings.membersTable.grantRole(label, group.name),
        section: index === 0 ? (kind === "module" ? strings.admin.moduleRolesSection : strings.admin.customRolesSection) : undefined,
        onToggle: () => onToggle(role, !checked),
      });
    });
  }

  return (
    <FieldShell label={strings.admin.groupExtraRoles} controlId={controlId} help={strings.help.projectGroupExtraRoles}>
      <MultiSelectDropdown
        id={controlId} triggerLabel={strings.admin.groupExtraRolesFor(group.name)} options={rows}
        emptyLabel={strings.admin.noRolesAssigned} summaryMaxLength={60} summaryCount={strings.membersTable.nRoles}
        filterable={rows.length > 8}
      />
    </FieldShell>
  );
}
