/**
 * Module: modules/traceability/policyExport
 *
 * The Export row of a governance policy list: the list's own kind of policy written to the policy file, through the one
 * file the Export policies dialog writes.
 *
 * Responsibilities:
 * - `usePolicyKindExport` returns the row for a list to put in its one actions menu (`ListMenuItems`); choosing it requests
 *   the file limited to the list's policy kinds, saves it and reports the result.
 * - A project's list exports the policy in effect for the project (its profiles from every owner and the own policy it
 *   follows); a profile's list exports that profile alone.
 * - `OwnerProjectContext` (provided by `PolicyExportScopeProvider`) names the project that owns a profile for the profile page's tabs, so a project's own profile
 *   is exported through the project's route; `useProfileKindExport` reads it.
 *
 * Design decisions: no dialog stands between the row and the download, because the person has already chosen the list and
 * the kind; the file can hold a person's email address, so the success message names the file. The file is the policy file
 * the dialog writes, so an import reads it unchanged.
 *
 * Dependencies: `policyFileApi`, `savePolicyFile`, `useMutation`, `ActionMenuItem`.
 */
import { createContext, useContext, useMemo } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { useMutation } from "../../hooks/useMutation";
import { policyFileApi } from "./api";
import { savePolicyFile } from "./policyFile";

/** Where an export is made from: an organisation's profiles, or a project's policy. */
export type PolicyExportLevel = "organisation" | "project";

/** The kinds of policy row a list shows, by the key the file names them with. */
export const POLICY_KIND = {
  requiredGroups: "traceability:required_groups",
  lifecycle: "traceability:lifecycle",
  stageWorkflow: "traceability:stage_workflow",
  approval: "traceability:approval",
  review: "traceability:review",
  linkReview: "traceability:link_review",
  configuration: "traceability:configuration_requirements",
  rules: "traceability:traceability_rules",
  matrices: "traceability:traceability_matrices",
  baseline: "traceability:baseline",
} as const;

/** The project that owns the profile the tabs show; read by `useProfileKindExport`. */
export const OwnerProjectContext = createContext<string | undefined>(undefined);

/**
 * The Export row of a list.
 *
 * @param level `organisation` for an organisation's profile, `project` for a project's policy or own profile.
 * @param ownerId The organisation's or the project's id.
 * @param kinds The policy kinds the list shows.
 * @param noun What the list holds, lower case and plural ("rules"), for the label and file name.
 * @param profileId The profile the list belongs to; none for a project's policy in effect.
 * @returns The menu rows (one), stable between renders.
 */
export function usePolicyKindExport(
  level: PolicyExportLevel, ownerId: string, kinds: readonly string[], noun: string, profileId?: string,
): ActionMenuItem[] {
  const run = useMutation();
  const kindKey = kinds.join(",");
  return useMemo<ActionMenuItem[]>(() => {
    const named = kindKey.split(",");
    const ids = profileId ? [profileId] : [];
    const fileName = `governance-${noun.replace(/\s+/g, "-")}`;
    return [{
      key: `export-${named.join("-")}`,
      label: `Export ${noun}`,
      onSelect: () => {
        void run(
          async () => {
            const file = level === "organisation"
              ? await policyFileApi.exportOrganization(ownerId, ids, named)
              : await policyFileApi.exportProject(ownerId, ids, profileId === undefined, {
                kinds: named, scope: profileId === undefined ? "in_effect" : "own",
              });
            savePolicyFile(file, fileName);
          },
          { success: `Exported the ${noun} to a policy file.`, failure: `Could not export the ${noun}.` },
        );
      },
    }];
  }, [run, level, ownerId, kindKey, noun, profileId]);
}

/**
 * The Export row of a profile's tab: the profile alone, through the owning project's route when a project owns it.
 *
 * @param orgId The profile's organisation.
 * @param profileId The profile.
 * @param kinds The policy kinds the tab shows.
 * @param noun What the tab holds, lower case and plural.
 */
export function useProfileKindExport(orgId: string, profileId: string, kinds: readonly string[], noun: string): ActionMenuItem[] {
  const ownerProjectId = useContext(OwnerProjectContext);
  return usePolicyKindExport(
    ownerProjectId === undefined ? "organisation" : "project", ownerProjectId ?? orgId, kinds, noun, profileId,
  );
}
