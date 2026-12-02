/**
 * Module: modules/traceability/PolicyDestinationFields
 *
 * The fields that say where each profile of an imported policy file goes: a box to import or leave out the profile, and,
 * for an imported one, its destination (the profile of the same name, an existing profile, or a new one with a name) and,
 * for a project, whether the file's own policy is imported.
 *
 * Responsibilities: draw the choices held by `usePolicyChoices`; it holds no state and sends no request.
 *
 * Design decisions: it renders the cells of a `FormGrid` and is placed by the dialog inside one, so the policy import dialog
 * and the setup import dialog lay it out the same way.
 *
 * Dependencies: `usePolicyChoices`, `CheckboxField`, `LabeledSelect`, `TextField`.
 */
import { CheckboxField, TextField } from "../../components/FormFields";
import { FormGridFull } from "../../components/FormGrid";
import { LabeledSelect } from "../../components/LabeledSelect";
import { GOVERNANCE_HELP } from "./help";
import { NEW_PROFILE, SAME_NAME, type PolicyChoices } from "./usePolicyChoices";

/**
 * @param state The choices (`usePolicyChoices`).
 * @param existingNames The names of the profiles the owner already has, offered as destinations.
 * @param offerOwnPolicies Whether to offer the file's own policy (a project import of a file that carries it).
 */
export function PolicyDestinationFields({
  state, existingNames, offerOwnPolicies,
}: { state: PolicyChoices; existingNames: string[]; offerOwnPolicies: boolean }) {
  const destinationOptions = [
    { value: SAME_NAME, label: "Same name" },
    ...existingNames.map((n) => ({ value: n, label: n })),
    { value: NEW_PROFILE, label: "A new profile…" },
  ];
  return (
    <>
      {state.names.map((name) => (
        <FormGridFull key={name}>
          <div className="stack" style={{ minWidth: 0, overflowWrap: "anywhere" }} aria-label={`Destination of ${name}`}>
            <CheckboxField
              label={name} checked={state.included[name] !== false} onChange={(checked) => state.setIncluded(name, checked)}
              helpNotNeeded
            />
            {state.included[name] !== false && (
              <>
                <LabeledSelect
                  label="Import into" value={state.destination[name] ?? SAME_NAME} placeholder={null} options={destinationOptions}
                  onChange={(value) => state.setDestination(name, value)}
                  help={GOVERNANCE_HELP.policyFileDestination}
                />
                {state.destination[name] === NEW_PROFILE && (
                  <TextField
                    label="New profile name" value={state.newName[name] ?? ""} required
                    onChange={(value) => state.setNewName(name, value)} help={GOVERNANCE_HELP.policyFileNewName}
                  />
                )}
              </>
            )}
          </div>
        </FormGridFull>
      ))}
      {offerOwnPolicies && (
        <FormGridFull>
          <CheckboxField
            label="Import the file's own policy into this project" checked={state.ownPolicies} onChange={state.setOwnPolicies}
            help={GOVERNANCE_HELP.policyFileOwnImport}
          />
        </FormGridFull>
      )}
    </>
  );
}
