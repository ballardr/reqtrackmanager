/**
 * Module: components/SearchPreferencesPanel
 *
 * The Search section of Preferences: which fields the header search and a new search look in, stored as the viewer's
 * `search_default_fields` preference. ID and Title are always included; one search can still pick other fields from the
 * search page without changing this default. Comments are heavier to search, so they are offered per search only. It also
 * holds whether a project search covers organisation records (on by default).
 *
 * The server validates the saved list against the fields the viewer can choose; a key that is not offered (a module
 * switched off) is shown as unavailable so it can be removed rather than silently ignored.
 */
import { useEffect, useId, useState } from "react";

import { api } from "../api/client";
import {
  searchApi, SEARCH_BUILT_IN_FIELDS, SEARCH_DEFAULT_FIELDS_PREFERENCE, SEARCH_INCLUDE_ORG_RECORDS_PREFERENCE, type SearchApi,
  type SearchField,
} from "../api/search";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { CollapsibleSection } from "./CollapsibleSection";
import { CheckboxField } from "./FormFields";
import { FieldShell } from "./FieldHelp";
import { SearchFieldPicker } from "./SearchFieldPicker";
import { SettingsForm } from "./SettingsForm";

/**
 * @param searchCalls Injectable search calls (stories pass a fake).
 */
export function SearchPreferencesPanel({ searchCalls = searchApi }: { searchCalls?: SearchApi }) {
  const strings = useStrings();
  const { user, refreshUser } = useAuth();
  const { showToast } = useToast();
  const controlId = useId();
  const stored = user?.ui_preferences[SEARCH_DEFAULT_FIELDS_PREFERENCE];
  const saved = Array.isArray(stored) ? (stored as string[]) : SEARCH_BUILT_IN_FIELDS;
  const [fields, setFields] = useState<SearchField[]>([]);
  const [draft, setDraft] = useState<string[] | null>(null);
  /** The unsaved choice on organisation records; `null` while it is the stored one. */
  const [draftOrgRecords, setDraftOrgRecords] = useState<boolean | null>(null);
  const current = draft ?? saved;

  useEffect(() => {
    let active = true;
    searchCalls.fields().then((found) => active && setFields(found.filter((f) => f.default_allowed !== false))).catch(() => undefined);
    return () => {
      active = false;
    };
  }, [searchCalls]);

  const includeOrgRecords = user?.ui_preferences[SEARCH_INCLUDE_ORG_RECORDS_PREFERENCE] !== false;

  const fieldsChanged = JSON.stringify(current) !== JSON.stringify(saved);
  const orgRecordsChanged = draftOrgRecords !== null && draftOrgRecords !== includeOrgRecords;

  /** Stores the given preferences. */
  async function store(preferences: Record<string, string[] | boolean | null>) {
    await api.patch("/api/v1/auth/me/preferences", { ui_preferences: preferences });
    await refreshUser();
  }

  async function save() {
    await store({
      ...(fieldsChanged ? { [SEARCH_DEFAULT_FIELDS_PREFERENCE]: current } : {}),
      ...(orgRecordsChanged ? { [SEARCH_INCLUDE_ORG_RECORDS_PREFERENCE]: draftOrgRecords } : {}),
    });
    setDraft(null);
    setDraftOrgRecords(null);
  }

  /** Returns the fields to the built-in default. */
  async function resetFields() {
    try {
      await store({ [SEARCH_DEFAULT_FIELDS_PREFERENCE]: null });
      setDraft(null);
      showToast(strings.preferences.saved);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  return (
    <CollapsibleSection sectionKey="preferences.search" title={strings.preferences.searchGroup} collapsible={false}>
      <SettingsForm
        dirty={fieldsChanged || orgRecordsChanged} onSave={save} successMessage={strings.preferences.saved} saveName={strings.preferences.save}
        actions={
          <button type="button" className="btn" disabled={stored === undefined && draft === null} onClick={() => void resetFields()}>
            {strings.preferences.searchResetDefault}
          </button>
        }
      >
        <FieldShell
          label={strings.search.fieldsLabel}
          controlId={controlId}
          help={strings.help.searchDefaultFields}
          hint={strings.preferences.searchFieldsHint}
        >
          <SearchFieldPicker id={controlId} label={strings.search.fieldsLabel} fields={fields} value={current} onChange={setDraft} />
        </FieldShell>
        <CheckboxField
          help={strings.help.searchIncludeOrgRecords}
          label={strings.preferences.searchIncludeOrgRecords}
          checked={draftOrgRecords ?? includeOrgRecords}
          onChange={setDraftOrgRecords}
        />
      </SettingsForm>
    </CollapsibleSection>
  );
}
