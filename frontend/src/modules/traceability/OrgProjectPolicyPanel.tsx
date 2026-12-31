/**
 * Module: modules/traceability/OrgProjectPolicyPanel
 *
 * The Project policies section of Organisation Administration: for each kind of policy, whether projects define their
 * own and what a project that may not takes from its parent, with the exempt projects.
 *
 * Responsibilities:
 * - Read the control and hold one draft of the settings and exemptions, saved together.
 * - Before saving, show what the change does in the projects (`DefinitionPreviewDialog`) when it does anything.
 * - Offer only the exemption actions of the kinds the person manages.
 *
 * Design decisions: the settings and exemptions are one document, so a project about to be allowed never loses its
 * policies in between. Only a signed-in person saves; the server refuses a token.
 *
 * Dependencies: `definitionControlApi`, `SettingsForm`, `DefinitionKindTable`, `DefinitionExemptionList`,
 * `DefinitionExemptionModal`.
 */
import { useCallback, useRef, useState } from "react";

import type { ActionMenuItem } from "../../components/ActionMenu";
import { HeadedSection } from "../../components/HeadedSection";
import { LoadFailed } from "../../components/LoadFailed";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { useStrings } from "../../context/TerminologyContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { DefinitionExemptionList } from "./DefinitionExemptionList";
import { DefinitionExemptionModal } from "./DefinitionExemptionModal";
import { DefinitionKindTable } from "./DefinitionKindTable";
import { DefinitionPreviewDialog } from "./DefinitionPreviewDialog";
import {
  definitionControlApi,
  definitionValues,
  type DefinitionControl,
  type DefinitionExemption,
  type DefinitionPreview,
} from "./definitionApi";
import { GOVERNANCE_HELP } from "./help";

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

  function keepExemption(exemption: DefinitionExemption) {
    const previous = editing?.exemption;
    const exemptions = previous
      ? draft!.exemptions.map((e) => (e === previous ? exemption : e))
      : [...draft!.exemptions, exemption];
    setDraft({ ...draft!, exemptions });
    setEditing(null);
  }

  const rowMenu = (row: DefinitionExemption): ActionMenuItem[] => [
    ...(changeable.size > 0 ? [{ label: "Edit exemption", onSelect: () => setEditing({ exemption: row }) }] : []),
    ...(row.kinds.every((kind) => changeable.has(kind))
      ? [{ label: "Remove exemption", danger: true, onSelect: () => setDraft({ ...draft, exemptions: draft.exemptions.filter((e) => e !== row) }) }]
      : []),
  ];
  return (
    <div className="stack">
      <SettingsForm dirty={dirty} onSave={save} successMessage="The project policy control is saved.">
        <HeadedSection title="What projects define" help={GOVERNANCE_HELP.definitionControl}>
          <DefinitionKindTable control={draft} onChange={setDraft} />
        </HeadedSection>
        <HeadedSection
          title="Exempt projects" help={GOVERNANCE_HELP.definitionExemptions}
          actions={changeable.size > 0 ? <button type="button" className="btn" onClick={() => setEditing({})}>Add exemption</button> : undefined}
        >
          <DefinitionExemptionList exemptions={draft.exemptions} settings={draft.settings} rowMenu={rowMenu} />
        </HeadedSection>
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
