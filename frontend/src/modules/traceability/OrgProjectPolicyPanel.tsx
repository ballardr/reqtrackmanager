/**
 * Module: modules/traceability/OrgProjectPolicyPanel
 *
 * The Project policies section of Organisation Administration: for each kind of policy, whether projects define their
 * own and what a project that may not takes from its parent, with the exempt projects.
 *
 * Responsibilities:
 * - Read the control and hold one draft of the settings and exemptions, saved together.
 * - Before saving, show what the change does in the projects (`DefinitionPreviewDialog`) when it does anything.
 * - Lock the kinds the person does not manage.
 *
 * Design decisions: the settings and exemptions are one document, so a project about to be allowed never loses its
 * policies in between. Only a signed-in person saves; the server refuses a token.
 *
 * Dependencies: `definitionControlApi`, `SettingsForm`, `DirectoryTable`, `DefinitionExemptionModal`.
 */
import { useCallback, useRef, useState } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FieldHelp } from "../../components/FieldHelp";
import { CheckboxField } from "../../components/FormFields";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUrlSort } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { DefinitionExemptionModal } from "./DefinitionExemptionModal";
import { DefinitionPreviewDialog } from "./DefinitionPreviewDialog";
import {
  DEFINITION_EFFECT_LABEL,
  definitionControlApi,
  definitionValues,
  type DefinitionControl,
  type DefinitionExemption,
  type DefinitionPreview,
  type DefinitionSetting,
} from "./definitionApi";
import { GOVERNANCE_HELP } from "./help";

const KIND_KEYS = ["kind", "allowed", "inherit"] as const;
const EXEMPTION_KEYS = ["exemption_project", "exemption_effect", "exemption_kinds", "exemption_reason"] as const;

const capitalised = (label: string) => `${label.charAt(0).toUpperCase()}${label.slice(1)}`;

const effectText = (exemption: DefinitionExemption) => {
  const effect = DEFINITION_EFFECT_LABEL[exemption.allows ? "allows" : "disallows"];
  return !exemption.allows && exemption.inherit ? `${effect}, takes a parent project's` : effect;
};

const projectText = (exemption: DefinitionExemption) =>
  exemption.include_children ? `${exemption.project_name} and nested projects` : exemption.project_name;

type Editing = { exemption?: DefinitionExemption };

/** @param orgId The organisation whose control is edited. */
export function OrgProjectPolicyPanel({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const [saved, setSaved] = useState<DefinitionControl | null>(null);
  const [draft, setDraft] = useState<DefinitionControl | null>(null);
  const [failed, setFailed] = useState(false);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [preview, setPreview] = useState<DefinitionPreview | null>(null);
  const answer = useRef<(proceed: boolean) => void>(() => undefined);
  const [kindSort, setKindSort] = useUrlSort(KIND_KEYS);
  const [exemptionSort, setExemptionSort] = useUrlSort(EXEMPTION_KEYS);

  const adopt = useCallback((control: DefinitionControl) => {
    setSaved(control);
    setDraft(control);
  }, []);
  const load = useCallback(async () => {
    try {
      adopt(await definitionControlApi.get(orgId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [orgId, adopt]);
  useLoadOnChange(load, [orgId]);

  if (failed && !saved) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The project policy control")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!saved || !draft) return <Spinner />;

  const labels = new Map(draft.settings.map((s) => [s.kind, s.label]));
  const kindsText = (exemption: DefinitionExemption) => capitalised(exemption.kinds.map((k) => labels.get(k) ?? k).join(", "));
  const changeable = new Set(draft.settings.filter((s) => s.can_change).map((s) => s.kind));
  const dirty = JSON.stringify(definitionValues(draft)) !== JSON.stringify(definitionValues(saved));

  async function save() {
    const values = definitionValues(draft!);
    const found = await definitionControlApi.preview(orgId, values);
    if (found.changes.length + found.switched_on.length + found.access.length > 0) {
      const proceed = await new Promise<boolean>((resolve) => {
        answer.current = resolve;
        setPreview(found);
      });
      setPreview(null);
      if (!proceed) return false;
    }
    adopt(await definitionControlApi.set(orgId, values));
    return true;
  }

  const set = (kind: string, change: Partial<DefinitionSetting>) =>
    setDraft({ ...draft, settings: draft.settings.map((s) => (s.kind === kind ? { ...s, ...change } : s)) });

  function keepExemption(exemption: DefinitionExemption) {
    const previous = editing?.exemption;
    const exemptions = previous
      ? draft!.exemptions.map((e) => (e === previous ? exemption : e))
      : [...draft!.exemptions, exemption];
    setDraft({ ...draft!, exemptions });
    setEditing(null);
  }

  const kindValues: Record<string, (row: DefinitionSetting) => SortValue> = {
    kind: (row) => row.label,
    allowed: (row) => (row.allowed ? "Yes" : "No"),
    inherit: (row) => (row.inherit ? "Yes" : "No"),
  };
  const kindColumns: DirectoryColumn<DefinitionSetting>[] = [
    { key: "kind", label: "Kind of policy", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{capitalised(row.label)}</CellText> },
    {
      key: "allowed", label: "Projects define their own", sortable: true,
      render: (row) => (
        <CheckboxField
          helpNotNeeded label="Allowed" ariaLabel={`Allow projects to define their own ${row.label}`} checked={row.allowed}
          disabled={!row.can_change} onChange={(allowed) => set(row.kind, { allowed, inherit: false })}
        />
      ),
    },
    {
      key: "inherit", label: "When not allowed", sortable: true,
      render: (row) => (row.allowed || !row.inheritable ? <span className="text-muted">—</span> : (
        <CheckboxField
          helpNotNeeded label="Takes a parent project's" ariaLabel={`Let projects take a parent project's ${row.label}`}
          checked={row.inherit} disabled={!row.can_change} onChange={(inherit) => set(row.kind, { inherit })}
        />
      )),
    },
  ];

  const exemptionValues: Record<string, (row: DefinitionExemption) => SortValue> = {
    exemption_project: projectText,
    exemption_effect: effectText,
    exemption_kinds: kindsText,
    exemption_reason: (row) => row.reason,
  };
  const rowMenu = (row: DefinitionExemption): ActionMenuItem[] => [
    ...(changeable.size > 0 ? [{ label: "Edit exemption", onSelect: () => setEditing({ exemption: row }) }] : []),
    ...(row.kinds.every((kind) => changeable.has(kind))
      ? [{ label: "Remove exemption", danger: true, onSelect: () => setDraft({ ...draft, exemptions: draft.exemptions.filter((e) => e !== row) }) }]
      : []),
  ];
  const exemptionColumns: DirectoryColumn<DefinitionExemption>[] = [
    { key: "exemption_project", label: "Project", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{projectText(row)}</CellText> },
    { key: "exemption_effect", label: "Defining their own", sortable: true, render: (row) => <CellText lines={2}>{effectText(row)}</CellText> },
    { key: "exemption_kinds", label: "Kinds", sortable: true, render: (row) => <CellText lines={3}>{kindsText(row)}</CellText> },
    { key: "exemption_reason", label: "Reason", sortable: true, render: (row) => <CellText lines={2}>{row.reason}</CellText> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (row) => {
        const items = rowMenu(row);
        return items.length > 0 ? <ActionMenu triggerLabel={`Actions for the exemption of ${row.project_name}`} items={items} /> : null;
      },
    },
  ];

  return (
    <div className="stack">
      <SettingsForm dirty={dirty} onSave={save} successMessage="The project policy control is saved.">
        <div className="row" style={{ gap: "var(--space-1)", alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>What projects define</h3>
          <FieldHelp label="What projects define" help={GOVERNANCE_HELP.definitionControl} />
        </div>
        <DirectoryTable
          ariaLabel="Kinds of project policy" columns={kindColumns} rows={sortRows(draft.settings, kindSort, kindValues)}
          rowKey={(row) => row.kind} sort={kindSort}
          onSort={(key) => setKindSort((current) => cycleSort(current, key as (typeof KIND_KEYS)[number]))}
          emptyState={<p className="text-muted">No kind of policy can be controlled.</p>}
        />
        <div className="row" style={{ gap: "var(--space-1)", alignItems: "center" }}>
          <h3 style={{ margin: 0 }}>Exempt projects</h3>
          <FieldHelp label="Exempt projects" help={GOVERNANCE_HELP.definitionExemptions} />
        </div>
        {changeable.size > 0 && (
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <button type="button" className="btn" onClick={() => setEditing({})}>Add exemption</button>
          </div>
        )}
        <DirectoryTable
          ariaLabel="Exempt projects" columns={exemptionColumns}
          rows={sortRows(draft.exemptions, exemptionSort, exemptionValues)} rowKey={(row) => `${row.project_id}-${row.allows}`}
          sort={exemptionSort}
          onSort={(key) => setExemptionSort((current) => cycleSort(current, key as (typeof EXEMPTION_KEYS)[number]))}
          emptyState={<p className="text-muted">No project is exempt: the settings above apply to every project.</p>}
        />
      </SettingsForm>
      {editing && (
        <DefinitionExemptionModal
          orgId={orgId} settings={draft.settings} exemptions={draft.exemptions} initial={editing.exemption}
          onSave={keepExemption} onClose={() => setEditing(null)}
        />
      )}
      {preview && (
        <DefinitionPreviewDialog preview={preview} onConfirm={() => answer.current(true)} onCancel={() => answer.current(false)} />
      )}
    </div>
  );
}
