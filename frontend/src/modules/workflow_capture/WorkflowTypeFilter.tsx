/**
 * Module: modules/workflow_capture/WorkflowTypeFilter
 *
 * The Type filter of a workflow list's `FilterPanel`: a dropdown of the scope's types (tick any number) that keeps the
 * workflows whose type is any of those ticked. The list page owns the chosen names (`useUrlList`) and sends them to the
 * server, which matches by name so one choice serves a list across nested projects.
 *
 * Renders nothing while the scope offers no type, so a project that never uses types sees no new control.
 */
import { FilterField } from "../../components/FilterPanel";
import { MultiSelectDropdown } from "../../components/MultiSelectDropdown";
import type { WorkflowScope } from "./api";
import { WORKFLOW_HELP } from "./help";
import { useWorkflowTypes } from "./useWorkflowTypes";

/**
 * @param scope The project or organisation whose types are offered.
 * @param chosen The names ticked.
 * @param onChange Called with the new names.
 */
export function WorkflowTypeFilter({
  scope, chosen, onChange,
}: { scope: WorkflowScope; chosen: string[]; onChange: (names: string[]) => void }) {
  const offered = useWorkflowTypes(scope, false);
  const names = offered?.types.map((type) => type.name) ?? [];
  // A name chosen earlier that the list does not offer stays listed, so it can be unticked.
  const all = [...names, ...chosen.filter((name) => !names.includes(name))];
  if (all.length === 0) return null;
  return (
    <FilterField label="Type" help={WORKFLOW_HELP.typeFilter}>
      <MultiSelectDropdown
        triggerLabel="Type"
        emptyLabel="All types"
        options={all.map((name) => {
          const checked = chosen.includes(name);
          return {
            value: name, label: name, checked, optionLabel: name,
            onToggle: () => onChange(checked ? chosen.filter((n) => n !== name) : [...chosen, name]),
          };
        })}
      />
    </FilterField>
  );
}
