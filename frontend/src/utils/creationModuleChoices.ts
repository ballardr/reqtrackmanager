/**
 * Module: utils/creationModuleChoices
 *
 * The creator's module choices in the New project dialog and how they are read: whether a module or a part is on once
 * the choices are applied, and the `modules` of the create request, which holds only the switches that differ from the
 * project's starting state.
 *
 * Design decisions: a part's displayed value follows its module's chosen state, so a module switched on in the dialog
 * shows its parts as stored, not as the off module reported them.
 */
import type { ProjectCreateModuleChoice, ProjectCreationModule, ProjectModuleSubComponent } from "../api/types";

/** The creator's choices so far, by module key. */
export type ModuleChoices = Record<string, ProjectCreateModuleChoice>;

/** Whether `module` is on once `choices` are applied. */
export function moduleOn(module: ProjectCreationModule, choices: ModuleChoices): boolean {
  return choices[module.module_key]?.enabled ?? module.effective_enabled;
}

/** Whether a part is on once `choices` are applied: its own choice, else its stored state when the module is switched on here. */
export function partOn(module: ProjectCreationModule, part: ProjectModuleSubComponent, choices: ModuleChoices): boolean {
  const chosen = choices[module.module_key]?.sub_components[part.subcomponent_key];
  if (chosen !== undefined) return chosen;
  if (module.effective_enabled || !moduleOn(module, choices)) return part.effective_enabled && moduleOn(module, choices);
  return part.project_override_enabled ?? part.org_default_enabled;
}

/**
 * The `modules` of the create request: the switches that differ from the project's starting state.
 *
 * @param modules The rows the step was drawn from.
 * @param choices The creator's choices.
 * @returns `{module key: choice}` for the modules and parts the creator changed; empty when nothing changed.
 */
export function modulesPayload(modules: ProjectCreationModule[], choices: ModuleChoices): ModuleChoices {
  const payload: ModuleChoices = {};
  for (const module of modules) {
    const choice = choices[module.module_key];
    if (!choice) continue;
    const entry: ProjectCreateModuleChoice = { sub_components: {} };
    if (choice.enabled !== undefined && choice.enabled !== module.effective_enabled) entry.enabled = choice.enabled;
    for (const part of module.sub_components) {
      const chosen = choice.sub_components[part.subcomponent_key];
      if (chosen !== undefined && chosen !== partOn(module, part, {})) entry.sub_components[part.subcomponent_key] = chosen;
    }
    if (entry.enabled !== undefined || Object.keys(entry.sub_components).length > 0) payload[module.module_key] = entry;
  }
  return payload;
}
