/**
 * Module: components/PersonalDataPolicyPanel
 *
 * The personal-data policy for record export and import, at both tiers it is set:
 * - `server`: the deployment-wide default per sensitivity tag (everything excluded until allowed).
 * - `organization`: the organisation's own decision per tag, shown beside the server default it overrides, with a
 *   way back to following the server. An organisation row equal to the server default is saved as "follows the
 *   server", so the pill never claims a custom value that changes nothing.
 *
 * One component for both scopes, with rows from the shared `ModuleSettingsList`. The switches are held until the one Save
 * of the policy; a save that widens it (a tag becoming allowed) asks once first, naming the tags, and one that only
 * excludes does not, because it only reduces what leaves the application. Tag names come from `RECORD_SENSITIVITY_TAG_LABEL`.
 *
 * Dependencies: `GET/PUT /api/v1/system/record-sensitivity-policy` and
 * `GET/PUT /api/v1/orgs/{id}/record-sensitivity-policy`.
 */
import { useEffect, useMemo, useState } from "react";

import { api } from "../api/client";
import {
  RECORD_SENSITIVITY_TAG_LABEL,
  type OrgRecordSensitivity,
  type RecordSensitivityTag,
  type ServerRecordSensitivity,
} from "../api/types";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { storeNamed, useRuleDrafts } from "../hooks/useRuleDrafts";
import { t } from "../i18n/strings";
import { ModuleSettingsList } from "./ModuleSettingsList";
import { SettingsForm } from "./SettingsForm";
import { Spinner } from "./Spinner";
import { ToggleSwitch } from "./ToggleSwitch";

const strings = t().personalDataPolicy;

/** Which tier the panel edits. */
export type PersonalDataPolicyScope = { kind: "server" } | { kind: "organization"; organizationId: string };

/** One tag as the panel shows it, whichever tier it came from. */
interface PolicyRow {
  tag: RecordSensitivityTag;
  serverAllowed: boolean;
  /** `null` while following the server (always `null` at the server tier). */
  override: boolean | null;
  effective: boolean;
}

function fromServer(row: ServerRecordSensitivity): PolicyRow {
  return { tag: row.tag, serverAllowed: row.allowed, override: null, effective: row.allowed };
}

function fromOrg(row: OrgRecordSensitivity): PolicyRow {
  return { tag: row.tag, serverAllowed: row.server_allowed, override: row.override, effective: row.effective };
}

/**
 * Renders the policy for one tier.
 *
 * @param scope `{ kind: "server" }` for the deployment default, or the organisation to edit.
 */
export function PersonalDataPolicyPanel({ scope }: { scope: PersonalDataPolicyScope }) {
  const { showToast } = useToast();
  const isServer = scope.kind === "server";
  const base = isServer
    ? "/api/v1/system/record-sensitivity-policy"
    : `/api/v1/orgs/${scope.organizationId}/record-sensitivity-policy`;
  const [rows, setRows] = useState<PolicyRow[] | null>(null);
  const stored = useMemo(() => new Map((rows ?? []).map((row) => [row.tag as string, row.effective])), [rows]);
  const allowed = useRuleDrafts(stored);

  useEffect(() => {
    let current = true;
    const load = isServer
      ? api.get<ServerRecordSensitivity[]>(base).then((items) => items.map(fromServer))
      : api.get<OrgRecordSensitivity[]>(base).then((items) => items.map(fromOrg));
    load
      .then((items) => current && setRows(items))
      .catch((err) => showToast(toErrorMessage(err, strings.loadError), "error"));
    return () => {
      current = false;
    };
  }, [base, isServer, showToast]);

  function replace(updated: PolicyRow) {
    setRows((prev) => prev && prev.map((row) => (row.tag === updated.tag ? updated : row)));
  }

  /** Stores every changed tag; at the organisation tier a value equal to the server's clears the override. */
  async function save() {
    await allowed.saveAll(async (key, next) => {
      const row = rows?.find((r) => r.tag === key);
      if (!row) return;
      await storeNamed(RECORD_SENSITIVITY_TAG_LABEL[row.tag], async () => {
        if (isServer) {
          replace(fromServer(await api.put<ServerRecordSensitivity>(`${base}/${row.tag}`, { allowed: next })));
        } else {
          const override = next === row.serverAllowed ? null : next;
          replace(fromOrg(await api.put<OrgRecordSensitivity>(`${base}/${row.tag}`, { allowed: override })));
        }
      });
    });
  }

  if (rows === null) return <Spinner />;
  const widened = rows.filter((row) => allowed.changed.includes(row.tag) && allowed.valueOf(row.tag))
    .map((row) => RECORD_SENSITIVITY_TAG_LABEL[row.tag]);
  return (
    <SettingsForm
      dirty={allowed.changed.length > 0} onSave={save} successMessage={strings.saved} saveName={strings.saveName}
      confirm={{
        when: widened.length > 0, title: strings.widenTitle(widened), message: strings.widenMessage(widened), confirmLabel: strings.widenConfirm,
      }}
    >
      <ModuleSettingsList
        items={rows.map((row) => {
          const label = RECORD_SENSITIVITY_TAG_LABEL[row.tag];
          const on = allowed.valueOf(row.tag) ?? row.effective;
          return {
            key: row.tag,
            name: label,
            description: strings.tagDescription[row.tag],
            hint: isServer ? strings.serverStateHint(on) : strings.orgStateHint(row.serverAllowed, on),
            control: (
              <span className="row" style={{ gap: "var(--space-3)", display: "inline-flex", alignItems: "center" }}>
                <ToggleSwitch checked={on} label={strings.allowedLabel(label.toLowerCase())} onChange={(next) => allowed.set(row.tag, next)} />
              </span>
            ),
          };
        })}
      />
    </SettingsForm>
  );
}
