/**
 * Module: components/ModuleRoleLinkSettings
 *
 * The switches of one module that let its roles also be carried by another module's roles, on the module's settings of an
 * organisation or a project.
 *
 * Responsibilities: read the module's links in the scope, show each with its roles and, in a project, where its value comes
 * from, and store a change as it is made.
 *
 * Design decisions:
 * - The server names every link, role and consequence, so a module that declares one needs no screen of its own.
 * - Nothing is drawn for a module without a link that can apply in the scope.
 * - A change alters who may do what, so the roles it concerns are listed beside the switch.
 *
 * External dependencies: `api/moduleRoleLinks`, `CollapsibleSection`, `OverridePill`.
 */
import { useState } from "react";

import { moduleRoleLinksApi, type ModuleRoleLink, type RoleLinkScope, type RoleLinkSource } from "../api/moduleRoleLinks";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { CollapsibleSection } from "./CollapsibleSection";
import { CheckboxField } from "./FormFields";
import { LoadFailed } from "./LoadFailed";
import { OverridePill } from "./OverridePill";

const SOURCE_LABEL: Record<RoleLinkSource, string> = {
  project: "Set on this project",
  parent_project: "Inherited from parent project",
  organization: "Inherited from organisation",
  default: "Module default",
};

/**
 * @param scope The organisation or the project.
 * @param moduleKey The module whose links are shown.
 * @param sectionKey The card's key for the person's layout preferences.
 */
export function ModuleRoleLinkSettings({ scope, moduleKey, sectionKey }: { scope: RoleLinkScope; moduleKey: string; sectionKey: string }) {
  const { showToast } = useToast();
  const [links, setLinks] = useState<ModuleRoleLink[] | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const inProject = "projectId" in scope;

  const load = async () => {
    try {
      setLinks((await moduleRoleLinksApi.list(scope)).filter((link) => link.module_key === moduleKey));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "Could not load the linked roles."));
    }
  };
  useLoadOnChange(load, [inProject ? scope.projectId : scope.organizationId, moduleKey]);

  const store = async (link: ModuleRoleLink, enabled: boolean | null) => {
    try {
      const stored = await moduleRoleLinksApi.set(scope, link, enabled);
      setLinks((now) => now?.map((l) => (l.link_key === stored.link_key ? stored : l)) ?? null);
      showToast("Linked roles updated.");
    } catch (err) {
      showToast(toErrorMessage(err, "Could not change the linked roles."), "error");
    }
  };

  if (!failure && (links === null || links.length === 0)) return null;
  return (
    <CollapsibleSection sectionKey={sectionKey} title="Linked roles" collapsible={false}>
      {failure && <LoadFailed message={failure} onRetry={() => { setFailure(null); void load(); }} />}
      {(links ?? []).map((link) => (
        <div key={link.link_key} className="stack" style={{ gap: "var(--space-2)" }}>
          {inProject && (
            <div className="row">
              <OverridePill
                custom={link.source === "project"} onReset={() => void store(link, null)} resetLabel="Use inherited value"
                defaultLabel={SOURCE_LABEL[link.source]}
              />
            </div>
          )}
          <CheckboxField help={link.description} label={link.name} checked={link.enabled} onChange={(enabled) => void store(link, enabled)} />
          <ul className="text-muted" style={{ margin: 0 }}>
            {link.roles.map((pair) => <li key={`${pair.source_role_key}-${pair.role_key}`}>{pair.source_role_name} is also {pair.role_name}</li>)}
          </ul>
        </div>
      ))}
    </CollapsibleSection>
  );
}
