/**
 * Module: modules/traceability/ApproverGroupsField
 *
 * The groups an approval policy names, as a labelled multi-select.
 *
 * Responsibilities: list the groups the policy may name under their kind (organisation, project, required by the
 * profile) with their member counts, and report the chosen set; a chosen group that is not offered stays listed so it can
 * be removed.
 *
 * Design decisions: a group's identity is its kind and id, never its name (a project group can share a name with an
 * organisation group). Individual people are never offered.
 *
 * Dependencies: `MultiSelectDropdown`, `FieldShell`.
 */
import { useId } from "react";

import { FieldShell } from "../../components/FieldHelp";
import { MultiSelectDropdown, type MultiSelectOption } from "../../components/MultiSelectDropdown";
import { APPROVER_GROUP_KIND_LABEL, APPROVER_GROUP_KIND_ORDER, groupId } from "./approverRoles";
import type { ApproverGroupOut, ApproverGroupRef } from "./types";

/** @param count Effective members, or `null` where they differ by project. @returns The count in words. */
function memberHint(count: number | null): string | undefined {
  if (count === null) return undefined;
  return count === 1 ? "1 member" : `${count} members`;
}

/**
 * @param label The visible caption.
 * @param help The field's `(?)` help text.
 * @param options The groups the policy may name.
 * @param value The chosen groups.
 * @param onChange Called with the new chosen set after a group is ticked or cleared.
 */
export function ApproverGroupsField({
  label, help, options, value, onChange,
}: {
  label: string;
  help: string;
  options: ApproverGroupOut[];
  value: ApproverGroupRef[];
  onChange: (next: ApproverGroupRef[]) => void;
}) {
  const controlId = useId();
  const chosen = new Set(value.map(groupId));
  const offered = new Set(options.map(groupId));

  function toggle(group: ApproverGroupRef) {
    const id = groupId(group);
    onChange(chosen.has(id) ? value.filter((v) => groupId(v) !== id) : [...value, { kind: group.kind, id: group.id }]);
  }

  const rows: MultiSelectOption[] = [];
  for (const kind of APPROVER_GROUP_KIND_ORDER) {
    options.filter((o) => o.kind === kind).forEach((group, index) => {
      rows.push({
        value: groupId(group), label: group.name, hint: memberHint(group.member_count), checked: chosen.has(groupId(group)),
        optionLabel: `${label}: ${group.name}`, section: index === 0 ? APPROVER_GROUP_KIND_LABEL[kind] : undefined,
        onToggle: () => toggle(group),
      });
    });
  }
  value.filter((v) => !offered.has(groupId(v))).forEach((group, index) => {
    rows.push({
      value: groupId(group), label: group.id, checked: true, optionLabel: `${label}: ${group.id}`,
      section: index === 0 ? "No longer offered" : undefined, onToggle: () => toggle(group),
    });
  });

  return (
    <FieldShell label={label} controlId={controlId} help={help}>
      <MultiSelectDropdown id={controlId} triggerLabel={label} options={rows} emptyLabel="None" filterable={rows.length > 8} summaryMaxLength={60} summaryCount={(n) => `${n} groups`} />
    </FieldShell>
  );
}
