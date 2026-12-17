/**
 * Module: modules/workflow_capture/useWorkflowTypes
 *
 * Loads what the Type field of a workflow form and the list's Type filter need from a scope: the types it offers (a
 * project's effective list or the organisation's active types) and whether a new workflow must have one. A list that
 * cannot be read is empty and the rule then leaves the field optional, so the server's own answer decides.
 */
import { useEffect, useState } from "react";

import { workflowTypeApi, workflowTypeSettingsApi, type WorkflowScope } from "./api";
import type { TypeRule, WorkflowTypeOption } from "./types";

/** What a scope offers. */
export interface WorkflowTypeChoices {
  /** The enabled types in order. */
  types: WorkflowTypeOption[];
  /** The rule in effect for the scope. */
  rule: TypeRule;
}

/**
 * @param scope The project or organisation.
 * @param withRule Whether to read the rule too (a list filter needs the types only).
 * @returns The choices, or `null` while they load.
 */
export function useWorkflowTypes(scope: WorkflowScope, withRule = true): WorkflowTypeChoices | null {
  const [choices, setChoices] = useState<WorkflowTypeChoices | null>(null);
  const kind = scope.kind;
  const id = scope.kind === "project" ? scope.projectId : scope.organizationId;
  useEffect(() => {
    let live = true;
    const own: WorkflowScope = kind === "project" ? { kind, projectId: id } : { kind, organizationId: id };
    const types = workflowTypeApi.options(own).then(
      (rows) => rows.filter((row) => row.is_enabled).sort((a, b) => a.display_order - b.display_order),
      () => [] as WorkflowTypeOption[],
    );
    const rule: Promise<TypeRule> = !withRule
      ? Promise.resolve("optional")
      : (kind === "project" ? workflowTypeSettingsApi.project(id) : workflowTypeSettingsApi.organization(id)).then(
        (settings) => settings.type_rule,
        () => "optional" as TypeRule,
      );
    Promise.all([types, rule]).then(([found, ruleInEffect]) => {
      if (live) setChoices({ types: found, rule: ruleInEffect });
    });
    return () => { live = false; };
  }, [kind, id, withRule]);
  return choices;
}
