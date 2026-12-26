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
  /** Whether the kind has a setting of its own; otherwise `allowed` and `inherit` are the general setting's. */
  own: boolean;
  allowed: boolean;
  /** When not allowed, whether a project still takes a parent project's. */
  inherit: boolean;
  can_change: boolean;
  /** Whether a project that may not define the kind can take a parent's; `false` for a kind with no such choice. */
  inheritable: boolean;
}

/** The setting of every kind that has none of its own. */
export interface DefinitionGeneralSetting {
  allowed: boolean;
  inherit: boolean;
  /** Whether the caller holds the right over every kind. */
  can_change: boolean;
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
  project_code: string;
}

export interface DefinitionControl {
  general: DefinitionGeneralSetting;
  settings: DefinitionSetting[];
  exemptions: DefinitionExemption[];
}

/** The whole control, saved together. */
export interface DefinitionControlValues {
  general: { allowed: boolean; inherit: boolean };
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

/** @param label A kind's name in lower case. @returns It with an initial capital, as a cell or option shows it. */
export const capitalised = (label: string) => `${label.charAt(0).toUpperCase()}${label.slice(1)}`;

const base = (organizationId: string) => `/api/v1/orgs/${organizationId}/modules/traceability/definition-control`;

export const definitionControlApi = {
  get: (organizationId: string) => api.get<DefinitionControl>(base(organizationId)),
  preview: (organizationId: string, values: DefinitionControlValues) =>
    api.post<DefinitionPreview>(`${base(organizationId)}/preview`, values),
  set: (organizationId: string, values: DefinitionControlValues) => api.put<DefinitionControl>(base(organizationId), values),
};

/** @param control The control as read. @returns It as it is sent back: a kind with no setting of its own is left out. */
export function definitionValues(control: DefinitionControl): DefinitionControlValues {
  return {
    general: { allowed: control.general.allowed, inherit: !control.general.allowed && control.general.inherit },
    settings: control.settings.filter((setting) => setting.own).map(({ kind, allowed, inherit }) => ({ kind, allowed, inherit: !allowed && inherit })),
    exemptions: control.exemptions.map(({ project_id, allows, include_children, inherit, kinds, reason }) => ({
      project_id, allows, include_children, inherit, kinds, reason,
    })),
  };
}
