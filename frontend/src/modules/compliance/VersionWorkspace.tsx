/**
 * Module: modules/compliance/VersionWorkspace
 *
 * The drill-down view for one `ComplianceStandardVersion`: status, publish and withdraw (§4's lifecycle), a "Compare versions"
 * entry into `VersionDiffModal` (§27) and the version's requirement tree (`RequirementTree.tsx`, §5/§6). It renders full width
 * in place of the Standards tab's list, not in a `SidePanel` (420px is too narrow for a tree editor), as `RequirementsPage`'s
 * detail view does for a content-heavy child.
 * - An always-editable "Version summary" field, distinct from `change_note` (what changed relative to the previous version),
 *   editable whatever the status, unlike the `isDraft`-gated rest. The backend enforces the stage-dependent roles
 *   (`standards_contributor` while `DRAFT`, `standards_manager` or override once active or withdrawn); the component shows every
 *   action and surfaces a 403 as a toast.
 * - The title row has one primary button (Publish, while a draft) and one actions menu holding Compare versions, the requirement
 *   export and import rows and Withdraw (docs/ux-style-guide.md, "Pattern: page actions menu").
 * - The `EntitySwitcher` chevron beside the version heading jumps to a sibling version; its list is the `versions` prop that
 *   `StandardNavSection` and `StandardVersionsSection` already load.
 */
import { useMemo, useState } from "react";

import { BackLink } from "../../components/BackLink";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { EntitySwitcher, type EntitySwitcherOption } from "../../components/EntitySwitcher";
import type { ActionMenuItem } from "../../components/ActionMenu";
import { ListActions, ListActionsMenu, ListMenuItems } from "../../components/ListActions";
import { PageTitle } from "../../components/PageTitle";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import * as complianceApi from "./api";
import { RequirementTree } from "./RequirementTree";
import { VersionDiffModal } from "./VersionDiffModal";
import {
  COMPLIANCE_STANDARD_VERSION_STATUS_LABEL,
  type ComplianceActionType,
  type ComplianceStandard,
  type ComplianceStandardVersion,
} from "./types";
import { TextAreaField } from "../../components/FormFields";
import { useResetOnChange } from "../../hooks/useResetOnChange";

interface Props {
  orgId: string;
  standard: ComplianceStandard;
  version: ComplianceStandardVersion;
  versions: ComplianceStandardVersion[];
  actionTypes: ComplianceActionType[];
  onBack: () => void;
  onVersionChanged: (updated: ComplianceStandardVersion) => void;
}

export function VersionWorkspace({ orgId, standard, version, versions, actionTypes, onBack, onVersionChanged }: Props) {
  const { showToast } = useToast();
  const [confirming, setConfirming] = useState<"publish" | "retire" | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [summary, setSummary] = useState(version.summary);
  const [savingSummary, setSavingSummary] = useState(false);

  useResetOnChange([version.id, version.summary], () => setSummary(version.summary));

  async function handleSaveSummary() {
    setSavingSummary(true);
    try {
      const updated = await complianceApi.updateStandardVersion(orgId, standard.id, version.id, summary);
      showToast("Version summary updated.");
      onVersionChanged(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update version summary."), "error");
    } finally {
      setSavingSummary(false);
    }
  }

  async function handleConfirm() {
    if (!confirming) return;
    try {
      const updated =
        confirming === "publish"
          ? await complianceApi.publishStandardVersion(orgId, standard.id, version.id)
          : await complianceApi.retireStandardVersion(orgId, standard.id, version.id);
      showToast(confirming === "publish" ? "Version published." : "Version withdrawn.");
      onVersionChanged(updated);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not update version status."), "error");
    } finally {
      setConfirming(null);
    }
  }

  const isDraft = version.status === "draft";
  // The page's one primary button is Publish; every other action is a row of the one actions menu ("Compare versions" needs a
  // second version to compare with, so it is absent until there is one; "Withdraw" is last as the destructive row).
  const compareItems = useMemo<ActionMenuItem[]>(
    () => (versions.length < 2 ? [] : [{ label: "Compare versions", onSelect: () => setShowDiff(true) }]),
    [versions.length],
  );
  const retireItems = useMemo<ActionMenuItem[]>(
    () => (version.status === "withdrawn" ? [] : [{ label: "Withdraw", danger: true, onSelect: () => setConfirming("retire") }]),
    [version.status],
  );

  async function loadVersionSwitcherOptions(): Promise<EntitySwitcherOption[]> {
    return versions.map((v) => ({
      id: v.id,
      label: v.version_label,
      href: `/standards/${standard.id}/versions/${v.id}`,
    }));
  }

  return (
    <div className="stack">
      <div><BackLink onClick={onBack} label={standard.name} /></div>
      {/* `reloadKey`: `versions` can gain an entry after this mounts (e.g. one just created), which the switcher must pick up. */}
      <PageTitle
        headingLevel="h3"
        title={`${standard.reference} — ${version.version_label}`}
        switcher={(
          <EntitySwitcher
            label="Switch version"
            currentId={version.id}
            loadOptions={loadVersionSwitcherOptions}
            reloadKey={versions.map((v) => v.id).join(",")}
          />
        )}
        subtitle={COMPLIANCE_STANDARD_VERSION_STATUS_LABEL[version.status]}
        actions={(
          <>
            {version.status === "draft" && (
              <button className="btn btn-primary" onClick={() => setConfirming("publish")}>
                Publish
              </button>
            )}
            <ListActionsMenu>
              <ListMenuItems items={compareItems} />
              <ListActions
                organizationId={orgId} recordType="compliance_requirement" kindLabel="requirements"
                filters={new URLSearchParams({ standard: standard.id, version: version.id }).toString()}
              />
              <ListMenuItems items={retireItems} />
            </ListActionsMenu>
          </>
        )}
      />

      {!isDraft && (
        <p className="text-muted" style={{ margin: 0 }}>
          This version is {COMPLIANCE_STANDARD_VERSION_STATUS_LABEL[version.status].toLowerCase()} — its requirements
          and required actions are immutable. Create a new version to make changes.
        </p>
      )}

      <div className="card stack" style={{ gap: "var(--space-2)" }}>
        <TextAreaField markdown helpNotNeeded
          label="Version summary"
          value={summary}
          onChange={setSummary}
          inputProps={{ placeholder: "This version's current standing — e.g. note that a withdrawn version is deprecated." }}
        />
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button className="btn btn-primary" disabled={summary === version.summary || savingSummary} onClick={handleSaveSummary}>
            {savingSummary ? "Saving…" : "Save summary"}
          </button>
        </div>
      </div>

      <RequirementTree
        orgId={orgId}
        standardId={standard.id}
        versionId={version.id}
        isDraft={isDraft}
        isPublished={version.status === "active"}
        actionTypes={actionTypes}
      />

      {confirming && (
        <ConfirmDialog
          title={confirming === "publish" ? "Publish this version?" : "Withdraw this version?"}
          message={
            confirming === "publish"
              ? "Once published, this version's requirements become immutable — further changes require a new version."
              : "A withdrawn version can no longer be assigned to new projects. Projects already assigned to it are unaffected."
          }
          confirmLabel={confirming === "publish" ? "Publish" : "Withdraw"}
          onConfirm={handleConfirm}
          onCancel={() => setConfirming(null)}
        />
      )}
      {showDiff && (
        <VersionDiffModal orgId={orgId} standardId={standard.id} fromVersionId={version.id} versions={versions} onClose={() => setShowDiff(false)} />
      )}
    </div>
  );
}
