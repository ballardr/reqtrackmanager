/**
 * Module: modules/decisions/comparisons/ComparisonTypesPanel
 *
 * The comparison types of an organisation and of a project: the shared type lists with one more column, the template that a new
 * comparison of the type starts with.
 *
 * Design decisions: the cell says how many criteria the template brings and no more, because a cell of this grid holds no record
 * text; the dialog shows the rest.
 *
 * External dependencies: `OrgTypeVocabularyPanel`, `ProjectTypeVocabularyPanel`, `TypeTemplateDialog`.
 */
import { useState } from "react";

import { OrgTypeVocabularyPanel, ProjectTypeVocabularyPanel } from "../../../components/TypeVocabularyPanels";
import { toErrorMessage, useToast } from "../../../context/ToastContext";
import { orgComparisonTypeApi, projectComparisonTypeApi, setOrgTemplate, setProjectTemplate } from "./api";
import { COMPARISONS_HELP } from "./help";
import { enforcedCriteria } from "./enforcedText";
import { EMPTY_TEMPLATE, hasContent } from "./templateText";
import { TypeTemplateDialog, type TemplateChoice } from "./TypeTemplateDialog";
import type { ComparisonTypeEntry, OrgComparisonType, TypeTemplate } from "./types";

const NOUN = "Comparison";
/** The scoring settings of a template. */
const SETTINGS = ["scale_min", "scale_max", "weighting_method", "scoring_mode"] as const;
/** One width for every row: the count, then the button. */
const TEMPLATE_TRACK = "12rem";

/** The template's size and the button that opens it. */
function TemplateCell({ typeName, template, onEdit }: { typeName: string; template: TypeTemplate | null; onEdit: () => void }) {
  const count = hasContent(template) ? template.criteria.length : 0;
  const enforced = enforcedCriteria(template).length;
  return (
    <span className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap", width: "100%" }}>
      <span className="text-muted">{count === 0 ? "None" : count === 1 ? "1 criterion" : `${count} criteria`}{enforced > 0 && `, ${enforced}\u00a0enforced`}</span>
      <button type="button" className="btn btn-sm" aria-label={`Edit template of ${typeName}`} onClick={onEdit}>Edit template</button>
    </span>
  );
}

/** The type being edited and what to do once its template is stored. */
interface Editing<T> {
  type: T;
  reload: () => void;
}

/**
 * The state of a panel's template dialog. Opening reads the type again, because the list may still be loading after an earlier
 * save and a dialog filled from it would put the replaced template back.
 *
 * @param list Reads the types.
 * @param store Stores the choice for the type.
 * @returns The type being edited, the message of the last refused save, and the calls to open, close and save.
 */
function useTemplateDialog<T extends { id: string }>(
  list: () => Promise<T[]>, store: (type: T, choice: TemplateChoice, template: TypeTemplate) => Promise<unknown>,
) {
  const { showToast } = useToast();
  const [editing, setEditing] = useState<Editing<T> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const close = () => { setEditing(null); setError(null); };
  return {
    editing: editing?.type ?? null, error, close,
    open: async (type: T, reload: () => void) => {
      try {
        const current = (await list()).find((row) => row.id === type.id);
        if (current) setEditing({ type: current, reload });
        else reload();
      } catch (err) {
        showToast(toErrorMessage(err, "Could not load the template."), "error");
      }
    },
    save: async (choice: TemplateChoice, template: TypeTemplate) => {
      if (!editing) return;
      setError(null);
      try {
        await store(editing.type, choice, template);
        showToast("Template updated.");
        editing.reload();
        close();
      } catch (err) {
        setError(toErrorMessage(err, "Could not save the template."));
      }
    },
  };
}

/** @param orgId The organisation whose types these are. */
export function OrgComparisonTypesPanel({ orgId }: { orgId: string }) {
  const dialog = useTemplateDialog<OrgComparisonType>(() => orgComparisonTypeApi.list(orgId), (type, choice, template) =>
    setOrgTemplate(orgId, type.id, choice === "own" ? template : null));
  return (
    <>
      <OrgTypeVocabularyPanel
        orgId={orgId} noun={NOUN} api={orgComparisonTypeApi} help={COMPARISONS_HELP.typesOrganization}
        inUseMessage="This type is still used by at least one project or comparison. Disable it instead of deleting it."
        columns={(reload) => [{
          key: "template", label: "Template", help: COMPARISONS_HELP.templateColumn, track: TEMPLATE_TRACK,
          render: (type) => <TemplateCell typeName={type.name} template={type.template} onEdit={() => void dialog.open(type, reload)} />,
        }]}
      />
      {dialog.editing && (
        <TypeTemplateDialog
          typeName={dialog.editing.name} template={dialog.editing.template} choice={hasContent(dialog.editing.template) ? "own" : "none"}
          follows={false} error={dialog.error} onSave={(choice, template) => void dialog.save(choice, template)} onCancel={dialog.close}
        />
      )}
    </>
  );
}

/** Where a project's type gets its template from. */
function choiceOf(type: ComparisonTypeEntry): TemplateChoice {
  if (type.source !== "project_local" && !type.own_extras.includes("template")) return "follow";
  const { template } = type;
  if (!hasContent(template)) return "none";
  // A project without a template of its own still shows the criteria its organisation enforces.
  const isOwn = template.criteria.some((c) => !c.enforced_by_organization)
    || SETTINGS.some((key) => String(template[key]) !== String(EMPTY_TEMPLATE[key]));
  return isOwn ? "own" : "none";
}

/** @param projectId The project whose types these are. */
export function ProjectComparisonTypesPanel({ projectId }: { projectId: string }) {
  const dialog = useTemplateDialog<ComparisonTypeEntry>(() => projectComparisonTypeApi.list(projectId), (type, choice, template) =>
    setProjectTemplate(
      projectId, type.id, choice === "own" ? template : choice === "none" && type.source !== "project_local" ? { criteria: [] } : null,
    ));
  return (
    <>
      <ProjectTypeVocabularyPanel
        projectId={projectId} noun={NOUN} api={projectComparisonTypeApi} help={COMPARISONS_HELP.typesProject}
        columns={(reload) => [{
          key: "template", label: "Template", help: COMPARISONS_HELP.templateColumn, track: TEMPLATE_TRACK,
          render: (type) => <TemplateCell typeName={type.name} template={type.template} onEdit={() => void dialog.open(type, reload)} />,
        }]}
      />
      {dialog.editing && (
        <TypeTemplateDialog
          typeName={dialog.editing.name} template={dialog.editing.template} choice={choiceOf(dialog.editing)}
          follows={dialog.editing.source !== "project_local"} error={dialog.error}
          onSave={(choice, template) => void dialog.save(choice, template)} onCancel={dialog.close}
        />
      )}
    </>
  );
}
