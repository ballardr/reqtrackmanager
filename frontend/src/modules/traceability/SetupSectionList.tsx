/**
 * Module: modules/traceability/SetupSectionList
 *
 * The checklist of a setup file's sections, shared by the export dialog (the sections to write) and the import dialog (the
 * sections of the file to apply).
 *
 * Responsibilities: draw one box per section with its description as the `(?)` help; an unavailable section is unchecked
 * and unavailable with its reason in a tooltip. It holds no state and sends no request.
 *
 * Design decisions: a section's name and description come from the server and can be long, so each row wraps inside the
 * dialog and never changes its shape. A checklist is not a column grid, so its long-text story checks controls and overflow
 * rather than column alignment.
 *
 * Dependencies: `CheckboxField`.
 */
import { CheckboxField } from "../../components/FormFields";
import type { SetupSection } from "./types";

/**
 * @param sections The sections to list.
 * @param checked Whether a section is chosen (an unavailable section is shown unchecked whatever this says).
 * @param onChange Called with a section's key and its new state.
 * @param ariaLabel The group's accessible name.
 */
export function SetupSectionList({
  sections, checked, onChange, ariaLabel,
}: { sections: SetupSection[]; checked: (key: string) => boolean; onChange: (key: string, value: boolean) => void; ariaLabel: string }) {
  return (
    <div className="stack" role="group" aria-label={ariaLabel}>
      {sections.map((section) => (
        <div key={section.key} style={{ minWidth: 0, overflowWrap: "anywhere" }}>
          <CheckboxField
            label={section.name} checked={section.available && checked(section.key)}
            onChange={(value) => onChange(section.key, value)}
            disabled={!section.available} title={section.available ? undefined : section.reason ?? "Not available to you."}
            help={section.description}
          />
        </div>
      ))}
    </div>
  );
}
