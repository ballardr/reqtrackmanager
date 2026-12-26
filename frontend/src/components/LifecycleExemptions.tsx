/**
 * Module: components/LifecycleExemptions
 *
 * The exempt-project cell and the dialog that adds one, shared by every organisation rule that a
 * project can be exempt from (required states, the ban on skipping steps, a required separate approver).
 *
 * Responsibilities:
 * - Show the exempt projects of a table row (`ExemptionCell`) and offer to add or remove one through the row's menu
 *   (`exemptionMenuItems`, in `exemptionMenu.ts`).
 * - Add one project, and whether its nested projects are exempt too, through a dialog (`ExemptionDialog`), never as
 *   empty fields in the layout.
 *
 * Design decisions: the components hold no data of their own; the caller owns the calls so each rule keeps its own
 * endpoint. The organisation's projects are loaded through an injectable `LoadOrgProjects` for stories.
 */
import { useCallback, useState } from "react";

import type { LifecycleExemption, LoadOrgProjects } from "../api/lifecycles";
import type { Project } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { Badge } from "./Badge";
import { BadgeList } from "./BadgeList";
import { CellText } from "./CellText";
import { CheckboxField } from "./FormFields";
import { FormActions } from "./FormActions";
import { LabeledSelect } from "./LabeledSelect";
import { Modal } from "./Modal";

/**
 * The projects exempt from a rule, one line each with a mark for those that include their nested projects: the cell of
 * an "Exempt projects" column. Adding and removing is the row's menu (`exemptionMenuItems`).
 *
 * @param exemptions The exempt projects of the row.
 */
export function ExemptionCell({ exemptions }: { exemptions: LifecycleExemption[] }) {
  const text = useStrings().lifecycleSettings;
  if (exemptions.length === 0) return <span className="text-muted">{text.noExemptionsShort}</span>;
  return (
    <ul className="stack" style={{ listStyle: "none", margin: 0, padding: 0, gap: "var(--space-1)", minWidth: 0 }}>
      {exemptions.map((ex) => (
        <li key={ex.project_id} className="stack" style={{ gap: 0, minWidth: 0 }}>
          <CellText lines={2}>{`${ex.project_code} ${ex.project_name}`}</CellText>
          {ex.include_children && <BadgeList><Badge>{text.includesChildren}</Badge></BadgeList>}
        </li>
      ))}
    </ul>
  );
}

/** The dialog that exempts one project (and optionally its nested projects) from a requirement or from the ban on skipping steps. */
export function ExemptionDialog({
  title, taken, organizationId, loadProjects, onSave, onClose,
}: {
  title: string; taken: ReadonlySet<string>; organizationId: string; loadProjects: LoadOrgProjects;
  onSave: (projectId: string, includeChildren: boolean) => Promise<boolean>; onClose: () => void;
}) {
  const strings = useStrings();
  const text = strings.lifecycleSettings;
  const [projects, setProjects] = useState<Array<Pick<Project, "id" | "name" | "code">>>([]);
  const [projectId, setProjectId] = useState("");
  const [includeChildren, setIncludeChildren] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setProjects(await loadProjects(organizationId));
    } catch {
      setProjects([]);
    }
  }, [loadProjects, organizationId]);
  useLoadOnChange(load, [organizationId]);

  const options = projects.filter((p) => !taken.has(p.id)).map((p) => ({ value: p.id, label: `${p.code} ${p.name}` }));

  async function submit() {
    setBusy(true);
    try {
      if (await onSave(projectId, includeChildren)) onClose();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={title} onClose={onClose}>
      <div className="stack">
        <LabeledSelect
          required label={text.projectLabel} help={strings.help.lifecycleExemptProject} value={projectId} options={options}
          onChange={setProjectId}
        />
        <CheckboxField label={text.includeChildren} help={strings.help.lifecycleIncludeChildren} checked={includeChildren} onChange={setIncludeChildren} />
        <FormActions onCancel={onClose} onSave={() => void submit()} saveLabel={text.addExemption} saveDisabled={busy || projectId === ""} cancelDisabled={busy} />
      </div>
    </Modal>
  );
}
