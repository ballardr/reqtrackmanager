/**
 * Module: modules/workflow_capture/WorkflowVersionSwitcher
 *
 * The workflow's version control beside its title: a pill reading the version the page shows ("Version 3") with a chevron
 * that opens a popover listing the current content and every kept version, newest first. Choosing a row changes what every
 * tab of the page shows.
 *
 * Responsibilities:
 * - Read the version the page shows: the chosen kept version, otherwise the newest kept version the current content
 *   continues from.
 * - List the current content (the draft revision, the draft, the version in review) and the kept versions, marking the
 *   version in use and the row shown.
 * - Report the choice (`onChoose`): a version's id, or `null` for the current content.
 * - Offer to discard a pending revision (the same move as the header menu's).
 *
 * Design decisions: one choice, no preview. A version that is also the current content (an Approved workflow with no
 * revision) has no separate current row, and choosing it returns to the current content. Restoring a version is the page's
 * action (`useVersionRestore`), not part of this control.
 *
 * External dependencies: `EntitySwitcher`.
 */
import { useState } from "react";

import { Badge } from "../../components/Badge";
import { EntitySwitcher, type EntitySwitcherOption } from "../../components/EntitySwitcher";
import type { WorkflowApi, WorkflowScope } from "./api";
import { VERSION_EVENT_LABEL, WORKFLOW_STATUS_LABEL, type WorkflowDetail, type WorkflowVersion } from "./types";

/** The id of the row for the current content. */
const CURRENT_ROW = "current";

/**
 * @param client The module's API.
 * @param scope The owning project or organisation.
 * @param workflowId The workflow.
 * @param status The workflow's state, which names the current content's row.
 * @param refreshKey Changes when a version may have been added.
 * @param revision The pending revision; `null` when none is pending.
 * @param shown The kept version the page shows; `null` when it shows the current content.
 * @param onChoose Shows a kept version (its id) or, with `null`, the current content.
 * @param onDiscard Starts discarding the pending revision; omitted for someone who may not change the workflow.
 */
export function WorkflowVersionSwitcher({
  client, scope, workflowId, status, refreshKey, revision, shown, onChoose, onDiscard,
}: {
  client: WorkflowApi;
  scope: WorkflowScope;
  workflowId: string;
  status: WorkflowDetail["status"];
  refreshKey: string;
  revision: WorkflowDetail["revision"];
  shown: WorkflowVersion | null;
  onChoose: (versionId: string | null) => void;
  onDiscard?: () => void;
}) {
  const [newest, setNewest] = useState<number | null>(null);
  // An Approved workflow with no revision shows the version in use as its current content.
  const currentIsAVersion = status === "approved" && revision === null;
  const currentLabel = revision ? "Draft revision" : WORKFLOW_STATUS_LABEL[status];

  const loadOptions = async (): Promise<EntitySwitcherOption[]> => {
    const versions = await client.versions(scope, workflowId);
    // With no kept version there is nothing to choose between.
    if (versions.length === 0) return [];
    setNewest(versions.reduce((most, version) => Math.max(most, version.version_no), 0));
    const rows: EntitySwitcherOption[] = versions.map((version) => {
      const isCurrent = currentIsAVersion && version.is_served;
      const isShown = shown ? shown.id === version.id : isCurrent;
      return {
        id: version.id,
        label: `Version ${version.version_no}`,
        detail: `${VERSION_EVENT_LABEL[version.event]}${version.event === "approved" ? ` by ${version.created_by.label}` : ""}, ${new Date(version.created_at).toLocaleDateString()}`,
        badge: (
          <span className="row" style={{ gap: "var(--space-1)" }}>
            {version.is_served && <Badge tone="accent">Approved</Badge>}
            {isShown && <Badge tone="muted">Shown</Badge>}
          </span>
        ),
        onSelect: () => onChoose(isCurrent ? null : version.id),
      };
    });
    if (currentIsAVersion) return rows;
    return [{
      id: CURRENT_ROW,
      label: currentLabel,
      detail: "Current content",
      badge: shown ? undefined : <Badge tone="muted">Shown</Badge>,
      onSelect: () => onChoose(null),
    }, ...rows];
  };

  const number = shown ? shown.version_no : newest;
  const pill = number ? {
    text: `Version ${number}`,
    label: `Version ${number}, all versions`,
    help: shown
      ? `The page shows version ${number}, a kept copy that cannot be changed. Open to choose another version or the current content.`
      : revision
        ? `The page shows the draft revision, which continues from version ${number}. Open to choose a kept version.`
        : `The page shows the current content, which continues from version ${number}. Open to choose a kept version.`,
  } : undefined;

  return (
    <EntitySwitcher
      label="Versions"
      loadOptions={loadOptions}
      reloadKey={`${refreshKey}:${shown?.id ?? ""}:${status}`}
      pill={pill}
      footer={revision && onDiscard ? (close) => (
        <button type="button" className="menu-item menu-item-danger" onClick={() => { close(); onDiscard(); }}>Discard revision</button>
      ) : undefined}
    />
  );
}
