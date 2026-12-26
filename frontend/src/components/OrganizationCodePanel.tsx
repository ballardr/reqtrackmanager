/**
 * Module: components/OrganizationCodePanel
 *
 * Org Admin form for the organisation's own code, which goes in front of the codes of records the
 * organisation owns (`ACME-PER-001`). Changing it asks for confirmation first: a qualified code
 * already pasted into a document or ticket stops finding its record.
 *
 * Dependencies: `PUT /api/v1/orgs/{id}/code`.
 */
import { useState } from "react";

import { api } from "../api/client";
import type { Organization } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { rememberOrganizationCode } from "../hooks/useOrganizationCode";
import { normaliseProjectCode } from "../utils/codePolicy";
import { TextField } from "./FormFields";
import { SettingsForm } from "./SettingsForm";

/** The most characters an organisation code may have (matches the server's `ABSOLUTE_MAX_CODE_LENGTH`). */
const MAX_LENGTH = 10;

/**
 * @param org The organisation whose code is edited.
 * @param onSaved Called with the saved organisation so the page can refresh its copy.
 */
export function OrganizationCodePanel({ org, onSaved }: { org: Organization; onSaved: (org: Organization) => void }) {
  const strings = useStrings();
  const [code, setCode] = useState(org.code);

  const next = normaliseProjectCode(code);
  const valid = /^[A-Z0-9]+$/.test(next) && next.length <= MAX_LENGTH;
  const changed = next !== org.code;

  async function save() {
    const saved = await api.put<Organization>(`/api/v1/orgs/${org.id}/code`, { code: next });
    rememberOrganizationCode(saved.id, saved.code);
    setCode(saved.code);
    onSaved(saved);
  }

  return (
    <SettingsForm
      dirty={valid && changed} onSave={save} successMessage={strings.orgAdmin.organizationCodeSaved} saveName={strings.orgAdmin.saveOrganizationCode}
      confirm={{
        when: true, title: strings.orgAdmin.organizationCodeConfirmTitle,
        message: strings.orgAdmin.organizationCodeConfirmBody(org.code, next), confirmLabel: strings.orgAdmin.organizationCodeConfirm,
      }}
    >
      <TextField help={strings.help.orgCode}
        label={strings.orgAdmin.organizationCodeLabel}
        value={code}
        onChange={setCode}
        inputProps={{ style: { width: "8rem" }, maxLength: MAX_LENGTH }}
      />
    </SettingsForm>
  );
}
