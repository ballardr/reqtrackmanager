/**
 * Module: components/exemptionMenu
 *
 * The row menu entries of a rule that has exempt projects (an organisation's required states, the ban on skipping
 * steps, a required separate approver): the shared actions of the `ExemptionCell` column.
 *
 * Design decisions: a plain function rather than a component, so the table that owns the row builds the menu with its
 * own calls; the dialog the Add entry opens is `ExemptionDialog`.
 */
import type { LifecycleExemption } from "../api/lifecycles";
import type { Strings } from "../i18n/strings";
import type { ActionMenuItem } from "./ActionMenu";

/**
 * The row menu entries for a rule's exemptions: one to add a project and, when there are any, a group that removes each.
 *
 * @param text The lifecycle strings.
 * @param exemptions The exempt projects of the row.
 * @param onAdd Opens the exemption dialog for the row.
 * @param onRemove Removes the exemption of one project.
 * @returns The menu items, in the order shown.
 */
export function exemptionMenuItems(
  text: Strings["lifecycleSettings"], exemptions: LifecycleExemption[], onAdd: () => void, onRemove: (projectId: string) => void,
): ActionMenuItem[] {
  const items: ActionMenuItem[] = [{ label: text.addExemption, onSelect: onAdd }];
  if (exemptions.length > 0) {
    items.push({
      label: text.removeExemptionGroup, onSelect: () => undefined,
      children: exemptions.map((ex) => ({
        label: text.removeExemption(ex.project_name), key: `remove:${ex.project_id}`, onSelect: () => onRemove(ex.project_id),
      })),
    });
  }
  return items;
}
