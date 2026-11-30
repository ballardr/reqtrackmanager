/**
 * Module: modules/traceability/TemplateChooserModal
 *
 * The dialog that starts a rule or a matrix from a built-in template: the person chooses the template and says which of
 * their requirement and link types it means; the values it builds then open in the full editor. Nothing is saved here.
 *
 * Dependencies: `templates`.
 */
import { useState } from "react";

import { FormActions } from "../../components/FormActions";
import { FormGrid, FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import type { Template } from "./templates";

/**
 * @param title The dialog title.
 * @param templates The templates the owner can use.
 * @param onChoose Receives the values the chosen template builds; the caller opens the editor with them.
 * @param onClose Closes the dialog.
 */
export function TemplateChooserModal<T>({
  title, templates, onChoose, onClose,
}: {
  title: string;
  templates: Template<T>[];
  onChoose: (values: T) => void;
  onClose: () => void;
}) {
  const [key, setKey] = useState("");
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const template = templates.find((candidate) => candidate.key === key);
  const values = Object.fromEntries((template?.slots ?? []).map((slot) => [slot.key, chosen[slot.key] ?? slot.initial]));
  const ready = !!template && Object.values(values).every((value) => value !== "");

  return (
    <Modal title={title} onClose={onClose}>
      <div className="stack">
        <FormGrid minColumn="14rem">
          <FormGridFull>
            <LabeledSelect
              required label="Template" value={key} placeholder="Choose a template"
              help={templates.map((candidate) => `${candidate.name}: ${candidate.description}`).join("\n")}
              options={templates.map((candidate) => ({ value: candidate.key, label: candidate.name }))}
              onChange={(next) => { setKey(next); setChosen({}); }}
            />
          </FormGridFull>
          {template?.slots.map((slot) => (
            <FormGridFull key={`${template.key}-${slot.key}`}>
              <LabeledSelect
                required label={slot.label} help={slot.help} value={values[slot.key]} options={slot.choices}
                onChange={(value) => setChosen((all) => ({ ...all, [slot.key]: value }))}
              />
            </FormGridFull>
          ))}
        </FormGrid>
        <FormActions
          onCancel={onClose} onSave={() => { if (template && ready) onChoose(template.build(values)); }} saveDisabled={!ready}
          saveLabel="Continue"
        />
      </div>
    </Modal>
  );
}
