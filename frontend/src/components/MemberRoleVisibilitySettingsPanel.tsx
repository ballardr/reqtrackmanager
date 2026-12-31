/**
 * Module: components/MemberRoleVisibilitySettingsPanel
 *
 * The "Who can see members' roles" setting for one tier: Organisation Administration (the default every project starts
 * from, and whether it is enforced on every project) and Project Administration (the project's own value, with the source
 * of an inherited value and a way back to it).
 *
 * Responsibilities:
 * - Read and write the setting (`MemberRoleVisibilityApi`), naming the tier an inherited value came from (`OverridePill`).
 * - Hold both controls until the group's one Save; returning to the inherited value acts at once.
 * - For a project the organisation enforces, show the choice unavailable with the reason; an organisation can enforce only
 *   "Project managers only".
 *
 * `api` is injectable for stories.
 */
import { useCallback, useState } from "react";

import {
  memberRoleVisibilityApi, type MemberRoleVisibility, type MemberRoleVisibilityApi, type MemberRoleVisibilitySource,
  type OrgMemberRoleVisibility, type ProjectMemberRoleVisibility,
} from "../api/memberRoleVisibility";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { ToggleField } from "./FormFields";
import { LabeledSelect } from "./LabeledSelect";
import { OverridePill } from "./OverridePill";
import { SettingsForm } from "./SettingsForm";
import { Spinner } from "./Spinner";

/** Where the panel reads and writes: an organisation's default, or one project's own value. */
export type MemberRoleVisibilityScope = { kind: "organization"; organizationId: string } | { kind: "project"; projectId: string };

/**
 * @param scope The tier to administer.
 * @param canEdit Whether the person may change the setting (an organisation administrator or a project manager).
 * @param api The calls (the live ones by default).
 */
export function MemberRoleVisibilitySettingsPanel({
  scope, canEdit = true, api = memberRoleVisibilityApi,
}: { scope: MemberRoleVisibilityScope; canEdit?: boolean; api?: MemberRoleVisibilityApi }) {
  const strings = useStrings();
  const text = strings.memberRoleVisibility;
  const { showToast } = useToast();
  const [organization, setOrganization] = useState<OrgMemberRoleVisibility | null>(null);
  const [project, setProject] = useState<ProjectMemberRoleVisibility | null>(null);
  const [failed, setFailed] = useState(false);
  /** The unsaved choices; `null` while they are the stored ones. */
  const [draft, setDraft] = useState<{ visibility: MemberRoleVisibility | null; enforced: boolean } | null>(null);

  const reload = useCallback(async () => {
    try {
      if (scope.kind === "organization") setOrganization(await api.organizationSettings(scope.organizationId));
      else setProject(await api.projectSettings(scope.projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [api, scope]);
  useLoadOnChange(reload, [api, scope.kind, scope.kind === "organization" ? scope.organizationId : scope.projectId]);

  /** Stores the unsaved choices of the tier. */
  async function save() {
    if (!draft) return;
    if (scope.kind === "project") setProject(await api.setProjectVisibility(scope.projectId, draft.visibility));
    else if (draft.visibility) {
      setOrganization(await api.setOrganizationSettings(
        scope.organizationId, draft.visibility, draft.enforced && draft.visibility === "managers",
      ));
    }
    setDraft(null);
  }

  /** Returns the project to the inherited value. */
  async function followInherited() {
    if (scope.kind !== "project") return;
    setDraft(null);
    try {
      setProject(await api.setProjectVisibility(scope.projectId, null));
      showToast(text.saved);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  const loaded = scope.kind === "organization" ? organization : project;
  if (failed && !loaded) return <p className="text-muted" role="alert">{text.loadFailed}</p>;
  if (!loaded) return <Spinner />;

  const valueOptions: Array<{ value: string; label: string }> = [
    { value: "managers", label: text.managers },
    { value: "members", label: text.members },
  ];
  const sourceLabel = (source: MemberRoleVisibilitySource) =>
    source === "project" ? text.sourceProject : source === "parent_project" ? text.sourceParent : text.sourceOrganization;

  if (scope.kind === "organization" && organization) {
    const visibility = draft?.visibility ?? organization.visibility;
    const enforced = visibility === "managers" && (draft?.enforced ?? organization.enforced);
    return (
      <SettingsForm
        dirty={visibility !== organization.visibility || enforced !== organization.enforced} onSave={save}
        successMessage={text.saved} saveName={text.saveName} readOnly={!canEdit}
      >
        <LabeledSelect
          help={strings.help.memberRoleVisibility} label={text.label} value={visibility} placeholder={null}
          options={valueOptions} disabled={!canEdit}
          onChange={(next) => setDraft({ visibility: next as MemberRoleVisibility, enforced: draft?.enforced ?? organization.enforced })}
        />
        {visibility === "managers" && (
          <ToggleField
            label={text.enforceLabel} help={strings.help.memberRoleVisibilityEnforce} checked={enforced}
            unavailableReason={canEdit ? null : text.readOnly} onChange={(next) => setDraft({ visibility, enforced: next })}
          />
        )}
      </SettingsForm>
    );
  }

  if (!project) return null;
  const own = draft ? draft.visibility : project.own_visibility;
  return (
    <SettingsForm
      dirty={own !== project.own_visibility} onSave={save} successMessage={text.saved} saveName={text.saveName}
      readOnly={!canEdit || project.enforced}
    >
      <div className="row" style={{ alignItems: "flex-end" }}>
        <LabeledSelect
          help={strings.help.memberRoleVisibility} label={text.label} placeholder={null}
          value={project.enforced ? "managers" : (own ?? "inherit")}
          options={[{ value: "inherit", label: text.inherit }, ...valueOptions]} disabled={!canEdit || project.enforced}
          onChange={(next) => setDraft({ visibility: next === "inherit" ? null : (next as MemberRoleVisibility), enforced: false })}
        />
        {!project.enforced && (
          <OverridePill
            custom={project.own_visibility !== null} defaultLabel={sourceLabel(project.source)}
            resetLabel={strings.codePrefixes.restoreLabel} disabled={!canEdit} onReset={() => void followInherited()}
          />
        )}
      </div>
      {project.enforced && <p className="text-muted" role="status">{text.enforcedNotice}</p>}
    </SettingsForm>
  );
}
