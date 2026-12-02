/**
 * Module: components/MyHandles
 *
 * The person's own handle in each organisation that shows handles (the Preferences page): one field per organisation,
 * saved on its own. The server refuses a handle that breaks the rules or that is, or ever was, someone else's; the
 * message is shown beside the field. Renders nothing when no organisation shows handles.
 *
 * `api` and `memberships` are injectable for stories.
 */
import { useState } from "react";

import { handlesApi, type HandlesApi } from "../api/handles";
import { api as http } from "../api/client";
import type { MyMemberships, MyOrgMembership } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { HeadedSection } from "./HeadedSection";
import { TextField } from "./FormFields";

/** One organisation's handle field with its own Save. */
function HandleRow({ membership, userId, api }: { membership: MyOrgMembership; userId: string; api: HandlesApi }) {
  const strings = useStrings();
  const text = strings.handles;
  const { showToast } = useToast();
  const [saved, setSaved] = useState(membership.handle ?? "");
  const [value, setValue] = useState(membership.handle ?? "");
  const [error, setError] = useState<string | null>(null);
  const locked = membership.handles_self_service === false && !membership.org_roles.includes("org_admin");

  async function save() {
    setError(null);
    try {
      const stored = await api.setHandle(membership.organization_id, userId, value);
      setSaved(stored);
      setValue(stored);
      showToast(text.yourHandleSaved);
    } catch (err) {
      setError(toErrorMessage(err, text.yourHandleFailed));
    }
  }

  return (
    <div className="row" style={{ alignItems: "flex-end", gap: "var(--space-3)" }}>
      <TextField
        label={text.yourHandle(membership.organization_name)} help={strings.help.handleOwn} value={value}
        onChange={(next) => setValue(next.replace(/^@/, ""))} hint={locked ? text.selfServiceLocked : (error ?? undefined)}
        inputProps={{ spellCheck: false, maxLength: 33, autoCapitalize: "none" }} disabled={locked}
      />
      {!locked && (
        <button type="button" className="btn" disabled={value.trim() === "" || value === saved} onClick={() => void save()}>
          {text.yourHandleSave}
        </button>
      )}
    </div>
  );
}

/**
 * @param api The calls (the live ones by default).
 * @param memberships The person's organisation memberships; loaded from the server when omitted.
 */
export function MyHandles({ api = handlesApi, memberships }: { api?: HandlesApi; memberships?: MyOrgMembership[] }) {
  const strings = useStrings();
  const { user } = useAuth();
  const [loaded, setLoaded] = useState<MyOrgMembership[] | null>(memberships ?? null);

  useLoadOnChange(async () => {
    if (memberships) return;
    try {
      setLoaded((await http.get<MyMemberships>("/api/v1/auth/me/memberships")).organizations);
    } catch {
      setLoaded([]);
    }
  }, [memberships]);

  const shown = (memberships ?? loaded ?? []).filter((m) => m.handles_enabled !== false && m.handle);
  if (!user || shown.length === 0) return null;
  return (
    <HeadedSection title={strings.handles.yourHandlesTitle}>
      {shown.map((m) => <HandleRow key={m.organization_id} membership={m} userId={user.id} api={api} />)}
    </HeadedSection>
  );
}
