/**
 * Module: components/ProjectCodePolicyPanel
 *
 * Org Admin form for how project codes are formed (kind, length, automatic or manual
 * assignment), whether a code is locked after creation, and whether a record code always shows its project code. The policy applies to
 * codes created from now on; existing codes are never rewritten.
 *
 * Dependencies: `PUT /api/v1/orgs/{id}/code-policy`.
 */
import { useState } from "react";

import { api } from "../api/client";
import {
  PROJECT_CODE_ASSIGNMENT_LABEL,
  PROJECT_CODE_KIND_LABEL,
  type Organization,
  type ProjectCodeAssignment,
  type ProjectCodeKind,
} from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { anyChanged } from "../utils/anyChanged";
import { describeCodePolicy } from "../utils/codePolicy";
import { CheckboxField, TextField } from "./FormFields";
import { FormGrid } from "./FormGrid";
import { LabeledSelect } from "./LabeledSelect";
import { SettingsForm } from "./SettingsForm";

/**
 * @param org The organisation whose policy is edited.
 * @param onSaved Called with the saved organisation so the page can refresh its copy.
 */
export function ProjectCodePolicyPanel({ org, onSaved }: { org: Organization; onSaved: (org: Organization) => void }) {
  const strings = useStrings();
  const [kind, setKind] = useState<ProjectCodeKind>(org.project_code_policy.kind);
  const [minLength, setMinLength] = useState(String(org.project_code_policy.min_length));
  const [maxLength, setMaxLength] = useState(String(org.project_code_policy.max_length));
  const [assignment, setAssignment] = useState<ProjectCodeAssignment>(org.project_code_policy.assignment);
  const [locked, setLocked] = useState(org.project_code_policy.locked);
  const [enforce, setEnforce] = useState(org.enforce_code_everywhere);

  const min = Number(minLength);
  const max = Number(maxLength);
  const valid = Number.isInteger(min) && Number.isInteger(max) && min >= 1 && max >= min && max <= 10;

  async function save() {
    onSaved(await api.put<Organization>(`/api/v1/orgs/${org.id}/code-policy`, {
      kind, min_length: min, max_length: max, assignment, locked, enforce_code_everywhere: enforce,
    }));
  }

  const stored = org.project_code_policy;
  const changed = anyChanged([
    [kind, stored.kind], [min, stored.min_length], [max, stored.max_length], [assignment, stored.assignment], [locked, stored.locked],
    [enforce, org.enforce_code_everywhere],
  ]);
  return (
    <SettingsForm dirty={valid && changed} onSave={save} successMessage={strings.orgAdmin.codePolicySaved} saveName={strings.orgAdmin.saveCodePolicy}>
      <FormGrid minColumn="10rem">
        <LabeledSelect help={strings.help.codeCharacters}
          label={strings.orgAdmin.codeKind}
          value={kind}
          onChange={(next) => setKind(next as ProjectCodeKind)}
          options={(Object.keys(PROJECT_CODE_KIND_LABEL) as ProjectCodeKind[]).map((k) => ({ value: k, label: PROJECT_CODE_KIND_LABEL[k] }))}
          placeholder={null}
        />
        <TextField help={strings.help.codeShortest}
          label={strings.orgAdmin.codeMinLength}
          value={minLength}
          onChange={setMinLength}
          inputProps={{ min: 1, max: 10, type: "number" }}
        />
        <TextField help={strings.help.codeLongest}
          label={strings.orgAdmin.codeMaxLength}
          value={maxLength}
          onChange={setMaxLength}
          inputProps={{ min: 1, max: 10, type: "number" }}
        />
        <LabeledSelect help={strings.help.codeAssignment}
          label={strings.orgAdmin.codeAssignment}
          value={assignment}
          onChange={(next) => setAssignment(next as ProjectCodeAssignment)}
          options={(Object.keys(PROJECT_CODE_ASSIGNMENT_LABEL) as ProjectCodeAssignment[]).map((a) => ({
            value: a, label: PROJECT_CODE_ASSIGNMENT_LABEL[a],
          }))}
          placeholder={null}
        />
      </FormGrid>
      {valid && (
        <p className="text-muted" style={{ margin: 0, fontSize: "0.85rem" }}>
          {strings.orgAdmin.codePolicyPreview(describeCodePolicy({ kind, min_length: min, max_length: max, assignment, locked }))}
        </p>
      )}
      <CheckboxField help={strings.help.lockProjectCodes}
        label={strings.orgAdmin.lockProjectCodes}
        checked={locked}
        onChange={setLocked}
      />
      <CheckboxField help={strings.help.enforceCodeEverywhere}
        label={strings.orgAdmin.enforceCodeEverywhere}
        checked={enforce}
        onChange={setEnforce}
      />
    </SettingsForm>
  );
}
