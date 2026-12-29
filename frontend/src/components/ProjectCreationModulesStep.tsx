/**
 * Module: components/ProjectCreationModulesStep
 *
 * The Modules step of the New project dialog: the shared module list with one switch per module and part, starting
 * from what the new project would have (the template's choices, else the organisation's defaults).
 *
 * Responsibilities:
 * - Draw each module and its parts with `ModuleSettingsList` and `ToggleSwitch`, as the project's Modules screen does.
 * - Lock a module that a governance profile keeps on, and a part whose module is off: the switch gives the full reason
 *   (`ToggleSwitch unavailableReason`), the row a short line.
 * - Hold no state: the dialog keeps the choices, and `utils/creationModuleChoices` reduces them to the switches that differ from the start.
 *
 * Design decisions: only modules the organisation has on are listed (the server omits the others), so nothing is shown
 * that the creator cannot use. A part's displayed value follows its module's chosen state, so a module switched on in
 * the step shows its parts as stored, not as the off module reported them.
 */
import type { ProjectCreateModuleChoice, ProjectCreationModule } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { ModuleSettingsList, type ModuleSettingsItem } from "./ModuleSettingsList";
import { moduleOn, partOn, type ModuleChoices } from "../utils/creationModuleChoices";
import { ToggleSwitch } from "./ToggleSwitch";

/**
 * @param modules The modules the new project would start with.
 * @param choices The creator's choices so far.
 * @param onChange Called with the module's new choice after a switch is flipped.
 */
export function ProjectCreationModulesStep({
  modules, choices, onChange,
}: {
  modules: ProjectCreationModule[];
  choices: ModuleChoices;
  onChange: (moduleKey: string, choice: ProjectCreateModuleChoice) => void;
}) {
  const strings = useStrings();
  const items: ModuleSettingsItem[] = modules.map((module) => {
    const on = moduleOn(module, choices);
    const current = choices[module.module_key] ?? { sub_components: {} };
    const keptOn = module.kept_on_by?.length ? strings.common.moduleKeptOn(module.kept_on_label ?? "", module.kept_on_by) : null;
    const requiredBy = module.required_by?.length
      ? strings.common.moduleRequiredBy(module.required_by_label ?? "", module.required_by)
      : null;
    const parts = module.sub_components.map((part) => ({ part, on: partOn(module, part, choices) }));
    return {
      key: module.module_key,
      name: module.name,
      hint: [keptOn && strings.common.moduleKeptOnShort(module.kept_on_label ?? "", module.kept_on_by?.length ?? 0), requiredBy].filter(Boolean).join(". ") || undefined,
      control: (
        <ToggleSwitch
          checked={on}
          unavailableReason={keptOn}
          label={strings.admin.moduleToggleLabel(module.name)}
          onChange={(next) => onChange(module.module_key, { ...current, enabled: next })}
        />
      ),
      subSummary: strings.admin.moduleSubComponentsSummary(parts.length, parts.filter((p) => p.on).length),
      subItems: parts.map(({ part, on: partIsOn }) => ({
        key: part.subcomponent_key,
        name: part.name,
        hint: [
          part.blocked_by.length > 0 ? strings.common.moduleSubComponentBlocked(part.blocked_by) : null,
          part.kept_on_by?.length ? `${strings.common.moduleKeptOnShort(part.kept_on_label ?? "", part.kept_on_by.length)}.` : null,
          part.required_by?.length ? strings.common.moduleRequiredBy(part.required_by_label ?? "", part.required_by) : null,
        ].filter(Boolean).join(" ") || undefined,
        control: (
          <ToggleSwitch
            checked={partIsOn}
            unavailableReason={
              !on ? strings.common.moduleSubComponentModuleOff
                : part.kept_on_by?.length ? strings.common.moduleKeptOn(part.kept_on_label ?? "", part.kept_on_by) : null
            }
            label={strings.admin.moduleSubComponentToggleLabel(module.name, part.name)}
            onChange={(next) =>
              onChange(module.module_key, { ...current, sub_components: { ...current.sub_components, [part.subcomponent_key]: next } })
            }
          />
        ),
      })),
    };
  });
  return <ModuleSettingsList items={items} />;
}
