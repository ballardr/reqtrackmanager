/**
 * Module: modules/traceability/definitionApi
 *
 * Types and calls for the organisation's control over which kinds of policy its projects define for themselves
 * (`/orgs/{id}/modules/traceability/definition-control`).
 */
import { api } from "../../api/client";
import type { ProjectAccessChange } from "./types";

/** The organisation's setting for one kind. */
export interface DefinitionSetting {
  kind: string;
  /** The kind's name, lower case. */
  label: string;
  allowed: boolean;
  /** When not allowed, whether a project still takes a parent project's. */
  inherit: boolean;
  can_change: boolean;
  /** Whether a project that may not define the kind can take a parent's; `false` for a kind with no such choice. */
  inheritable: boolean;
}

/** A project the setting does not decide, as it is sent. */
export interface DefinitionExemptionValues {
  project_id: string;
  allows: boolean;
  include_children: boolean;
  inherit: boolean;
  kinds: string[];
  reason: string;
}

export interface DefinitionExemption extends DefinitionExemptionValues {
  project_name: string;
}

export interface DefinitionControl {
  settings: DefinitionSetting[];
  exemptions: DefinitionExemption[];
}

/** The whole control, saved together. */
export interface DefinitionControlValues {
  settings: { kind: string; allowed: boolean; inherit: boolean }[];
  exemptions: DefinitionExemptionValues[];
}

/** What saving a control would change. */
export interface DefinitionPreview {
  changes: {
    project_id: string;
    project_name: string;
    kind: string;
    label: string;
    items: string[];
    was_from: string | null;
    now_from: string | null;
  }[];
  switched_on: { project_id: string; project_name: string; part: string }[];
  access: ProjectAccessChange[];
}

/** Whether a kind's setting and exemption effects read as "Allowed" or "Not allowed". */
export const DEFINITION_EFFECT_LABEL: Record<"allows" | "disallows", string> = {
  allows: "Allowed",
  disallows: "Not allowed",
};

const base = (organizationId: string) => `/api/v1/orgs/${organizationId}/modules/traceability/definition-control`;

export const definitionControlApi = {
  get: (organizationId: string) => api.get<DefinitionControl>(base(organizationId)),
  preview: (organizationId: string, values: DefinitionControlValues) =>
    api.post<DefinitionPreview>(`${base(organizationId)}/preview`, values),
  set: (organizationId: string, values: DefinitionControlValues) => api.put<DefinitionControl>(base(organizationId), values),
};

/** @param control The control as read. @returns It as it is sent back. */
export function definitionValues(control: DefinitionControl): DefinitionControlValues {
  return {
    settings: control.settings.map(({ kind, allowed, inherit }) => ({ kind, allowed, inherit: !allowed && inherit })),
    exemptions: control.exemptions.map(({ project_id, allows, include_children, inherit, kinds, reason }) => ({
      project_id, allows, include_children, inherit, kinds, reason,
    })),
  };
}
