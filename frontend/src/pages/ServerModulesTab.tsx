/**
 * Module: pages/ServerModulesTab
 *
 * The "Modules" group of Server Management: the server-tier levers over which
 * modules exist for whom: the default entitlement policy (open or closed), the
 * server-wide default module states (with an "apply to all organisations"
 * action) and per-organisation availability with the tier that decides it. The
 * policy and defaults levers show only to a Module or server administrator.
 * Design: rows are the shared `ModuleSettingsList` and `ModuleAvailabilitySelect`;
 * every control saves at once with a toast. Changing the policy is Tier 1 and
 * "apply to all" is Tier 2 (it overwrites other organisations' choices). Nothing
 * here names a module: the lists come from the API.
 * A change that would switch off a module some organisation actively uses asks
 * first (`useModuleUseGuard`, the server's preview routes); the policy and
 * "apply to all" confirmations carry the same warning in their message. The
 * change is never refused: entitlement is licensing.
 */
import { useCallback, useEffect, useState, type ReactNode } from "react";

import { api } from "../api/client";
import type {
  ApplyServerModuleDefaultsResult,
  ModuleEntitlementPolicy,
  ModuleUseLoss,
  ModuleUseLosses as ModuleUseLossesResponse,
  Organization,
  OrgModuleEntitlement,
  ServerModuleDefault,
} from "../api/types";
import {
  fromModuleAvailability,
  MODULE_ENABLED_SOURCE_LABEL,
  MODULE_ENTITLEMENT_POLICY_LABEL,
  toModuleAvailability,
} from "../api/types";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { Badge } from "../components/Badge";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { TextField } from "../components/FormFields";
import { LabeledSelect } from "../components/LabeledSelect";
import { ModuleAvailabilitySelect, ModuleSettingsList } from "../components/ModuleSettingsList";
import { ModuleUseLosses } from "../components/ModuleUseWarning";
import { Spinner } from "../components/Spinner";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useOrgLabel, useOrgLabelCapitalized, useOrgLabelPlural } from "../context/BrandingContext";
import { t } from "../i18n/strings";
import { useServerAccess } from "../hooks/useServerAccess";

const strings = t();

/** The number of organisations above which the picker offers a search field. */
const ORG_SEARCH_FROM = 10;

const POLICY_OPTIONS = (Object.keys(MODULE_ENTITLEMENT_POLICY_LABEL) as ModuleEntitlementPolicy[]).map((value) => ({
  value,
  label: MODULE_ENTITLEMENT_POLICY_LABEL[value],
}));

/**
 * Asks before a change that would switch off a module in use.
 *
 * @returns `guard(path, body, apply)`, which applies the change at once when the preview at `path` reports no loss and
 * otherwise asks first, and `dialog`, to be drawn by the caller.
 */
function useModuleUseGuard(): { guard: (path: string, body: unknown, apply: () => Promise<void>) => Promise<void>; dialog: ReactNode } {
  const { showToast } = useToast();
  const [pending, setPending] = useState<{ losses: ModuleUseLoss[]; apply: () => Promise<void> } | null>(null);

  const guard = useCallback(
    async (path: string, body: unknown, apply: () => Promise<void>) => {
      try {
        const { losses } = await api.post<ModuleUseLossesResponse>(path, body);
        if (losses.length === 0) await apply();
        else setPending({ losses, apply });
      } catch (err) {
        showToast(toErrorMessage(err, strings.common.error), "error");
      }
    },
    [showToast],
  );

  const dialog = pending && (
    <ConfirmDialog
      title={strings.moduleUse.serverTitle}
      confirmLabel={strings.moduleUse.serverConfirm}
      message={
        <div className="stack">
          <p style={{ margin: 0 }}>{strings.moduleUse.serverIntro}</p>
          <ModuleUseLosses losses={pending.losses} />
        </div>
      }
      onCancel={() => setPending(null)}
      onConfirm={() => {
        setPending(null);
        void pending.apply();
      }}
    />
  );
  return { guard, dialog };
}

/**
 * The warning a confirmation carries: `losses` is `null` while the preview is loading and empty when nothing is in use.
 *
 * @param path The preview route, or `null` while no confirmation is open.
 * @param body The change, as a JSON string, so a new object each render does not read again.
 * @returns The losses of the open change.
 */
function useLossPreview(path: string | null, body: string): ModuleUseLoss[] | null {
  const { showToast } = useToast();
  const key = path === null ? null : `${path} ${body}`;
  const [loaded, setLoaded] = useState<{ key: string; losses: ModuleUseLoss[] } | null>(null);

  useEffect(() => {
    if (path === null || key === null) return;
    let current = true;
    api
      .post<ModuleUseLossesResponse>(path, JSON.parse(body))
      .then((r) => current && setLoaded({ key, losses: r.losses }))
      .catch((err) => showToast(toErrorMessage(err, strings.serverModules.loadError), "error"));
    return () => {
      current = false;
    };
  }, [path, body, key, showToast]);

  return loaded && loaded.key === key ? loaded.losses : null;
}

/** A confirmation's own message followed by the modules in use the change would switch off. */
function messageWithLosses(message: string, losses: ModuleUseLoss[] | null): ReactNode {
  return (
    <div className="stack">
      <p style={{ margin: 0 }}>{message}</p>
      {losses === null && <p style={{ margin: 0 }} role="status">{strings.moduleUse.checking}</p>}
      {losses !== null && losses.length > 0 && <ModuleUseLosses losses={losses} />}
    </div>
  );
}

/** The default entitlement policy: a select that saves when changed. */
function EntitlementPolicySection() {
  const { showToast } = useToast();
  const orgLabelPlural = useOrgLabelPlural().toLowerCase();
  const [policy, setPolicy] = useState<ModuleEntitlementPolicy | null>(null);
  const [pending, setPending] = useState<ModuleEntitlementPolicy | null>(null);
  const losses = useLossPreview(
    pending && pending !== policy ? "/api/v1/system/module-entitlement-policy/preview" : null,
    JSON.stringify({ default_module_entitlement_policy: pending }),
  );

  useEffect(() => {
    api
      .get<{ default_module_entitlement_policy: ModuleEntitlementPolicy }>("/api/v1/system/module-entitlement-policy")
      .then((r) => setPolicy(r.default_module_entitlement_policy))
      .catch((err) => showToast(toErrorMessage(err, strings.serverModules.loadError), "error"));
  }, [showToast]);

  async function change(next: ModuleEntitlementPolicy) {
    setPending(null);
    try {
      await api.put("/api/v1/system/module-entitlement-policy", { default_module_entitlement_policy: next });
      setPolicy(next);
      showToast(strings.serverModules.policySaved);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  if (policy === null) return <Spinner />;
  return (
    <CollapsibleSection sectionKey="serverModules.policy" title={strings.serverModules.policyTitle} help={strings.serverModules.policyHint(orgLabelPlural)}>
      <LabeledSelect help={strings.help.moduleEntitlementPolicy}
        label={strings.serverModules.policyLabel}
        value={policy}
        onChange={(next) => setPending(next as ModuleEntitlementPolicy)}
        options={POLICY_OPTIONS}
        placeholder={null}
      />
      {pending && pending !== policy && (
        <ConfirmDialog
          title={strings.serverModules.policyConfirmTitle}
          message={messageWithLosses(
            strings.serverModules.policyConfirmMessage(orgLabelPlural, MODULE_ENTITLEMENT_POLICY_LABEL[pending]), losses,
          )}
          confirmDisabled={losses === null}
          confirmLabel={strings.serverModules.policyConfirm}
          onConfirm={() => change(pending)}
          onCancel={() => setPending(null)}
        />
      )}
    </CollapsibleSection>
  );
}

/** The server-wide default module states and the "apply to all organisations" action. */
function ServerDefaultsSection() {
  const { showToast } = useToast();
  const orgLabelPlural = useOrgLabelPlural().toLowerCase();
  const [defaults, setDefaults] = useState<ServerModuleDefault[] | null>(null);
  const [confirmApply, setConfirmApply] = useState(false);
  const applyLosses = useLossPreview(confirmApply ? "/api/v1/system/module-defaults/apply/preview" : null, "{}");
  const { guard, dialog } = useModuleUseGuard();

  useEffect(() => {
    api
      .get<ServerModuleDefault[]>("/api/v1/system/module-defaults")
      .then(setDefaults)
      .catch((err) => showToast(toErrorMessage(err, strings.serverModules.loadError), "error"));
  }, [showToast]);

  async function change(module: ServerModuleDefault, availability: Parameters<typeof fromModuleAvailability>[0]) {
    const { enabled, default_project_enabled } = fromModuleAvailability(availability);
    try {
      const updated = await api.put<ServerModuleDefault>(`/api/v1/system/module-defaults/${module.module_key}`, {
        org_enabled: enabled,
        project_default_enabled: default_project_enabled,
      });
      setDefaults((prev) => prev && prev.map((d) => (d.module_key === updated.module_key ? updated : d)));
      showToast(strings.serverModules.defaultsToastSaved(module.name));
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  async function apply() {
    setConfirmApply(false);
    try {
      const result = await api.post<ApplyServerModuleDefaultsResult>("/api/v1/system/module-defaults/apply", {});
      showToast(strings.serverModules.applyDone(result.organizations_changed, result.rows_written));
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  if (defaults === null) return <Spinner />;
  return (
    <CollapsibleSection sectionKey="serverModules.defaults" title={strings.serverModules.defaultsTitle} help={strings.serverModules.defaultsHint(orgLabelPlural)}>
      <ModuleSettingsList
        items={defaults.map((d) => ({
          key: d.module_key,
          name: d.name,
          description: d.description,
          hint: d.has_override ? strings.serverModules.serverDefault : strings.serverModules.builtInDefault,
          control: (
            <ModuleAvailabilitySelect
              value={toModuleAvailability(d.org_enabled, d.project_default_enabled)}
              label={strings.serverModules.availabilityLabel(d.name)}
              onChange={(next) => {
                const { enabled, default_project_enabled } = fromModuleAvailability(next);
                void guard(
                  `/api/v1/system/module-defaults/${d.module_key}/preview`,
                  { org_enabled: enabled, project_default_enabled: default_project_enabled },
                  () => change(d, next),
                );
              }}
            />
          ),
        }))}
      />
      <div className="stack">
        <button className="btn" onClick={() => setConfirmApply(true)} style={{ alignSelf: "flex-start" }}>
          {strings.serverModules.applyButton(orgLabelPlural)}
        </button>
      </div>
      {confirmApply && (
        <ConfirmDialog
          title={strings.serverModules.applyTitle(orgLabelPlural)}
          message={messageWithLosses(strings.serverModules.applyMessage(orgLabelPlural, strings.serverModules.applyTyped), applyLosses)}
          confirmDisabled={applyLosses === null}
          confirmLabel={strings.serverModules.applyConfirm}
          requireTypedText={strings.serverModules.applyTyped}
          onConfirm={apply}
          onCancel={() => setConfirmApply(false)}
        />
      )}
      {dialog}
    </CollapsibleSection>
  );
}

/** Per-organisation availability: pick an organisation, grant or withdraw each module. */
function OrganisationAvailabilitySection() {
  const { showToast } = useToast();
  const orgLower = useOrgLabel();
  const orgCapitalized = useOrgLabelCapitalized();
  const [orgs, setOrgs] = useState<Organization[] | null>(null);
  const [orgId, setOrgId] = useState("");
  const [orgSearch, setOrgSearch] = useState("");
  // Rows are stored with the organisation they were loaded for, so a stale list is never shown
  // for a newly chosen organisation and no reset is needed when the choice changes.
  const [loaded, setLoaded] = useState<{ orgId: string; rows: OrgModuleEntitlement[] } | null>(null);
  const modules = loaded && loaded.orgId === orgId ? loaded.rows : null;
  const { guard, dialog } = useModuleUseGuard();

  useEffect(() => {
    api
      .get<Organization[]>("/api/v1/orgs")
      .then(setOrgs)
      .catch((err) => showToast(toErrorMessage(err, strings.serverModules.loadError), "error"));
  }, [showToast]);

  useEffect(() => {
    if (!orgId) return;
    let current = true;
    api
      .get<OrgModuleEntitlement[]>(`/api/v1/system/orgs/${orgId}/module-entitlements`)
      .then((rows) => current && setLoaded({ orgId, rows }))
      .catch((err) => showToast(toErrorMessage(err, strings.serverModules.loadError), "error"));
    return () => {
      current = false;
    };
  }, [orgId, showToast]);

  async function setEntitled(module: OrgModuleEntitlement, entitled: boolean) {
    try {
      await api.put(`/api/v1/system/orgs/${orgId}/module-entitlements/${module.module_key}`, { entitled });
      // The effective state of every module can depend on this one, so reload the whole list.
      const rows = await api.get<OrgModuleEntitlement[]>(`/api/v1/system/orgs/${orgId}/module-entitlements`);
      setLoaded({ orgId, rows });
      showToast(strings.serverModules.entitledToast(module.name, entitled));
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  return (
    <CollapsibleSection sectionKey="serverModules.organisations" title={strings.serverModules.orgTitle(orgLower)} help={strings.serverModules.orgHint(orgLower)}>
      {orgs === null ? (
        <Spinner />
      ) : (
        <>
          {orgs.length > ORG_SEARCH_FROM && (
            <TextField helpNotNeeded
              label={strings.serverModules.searchOrganizations(orgLower)}
              value={orgSearch}
              onChange={setOrgSearch}
            />
          )}
          <LabeledSelect helpNotNeeded
            label={orgCapitalized}
            value={orgId}
            onChange={setOrgId}
            options={orgs
              .filter((o) => o.id === orgId || !orgSearch || o.name.toLowerCase().includes(orgSearch.toLowerCase()))
              .map((o) => ({ value: o.id, label: o.name }))}
            placeholder={strings.serverModules.orgPickerPlaceholder(orgLower)}
          />
        </>
      )}
      {orgId && modules === null && <Spinner />}
      {modules && (
        <ModuleSettingsList
          items={modules.map((m) => ({
            key: m.module_key,
            name: m.name,
            hint: (
              <span className="row" style={{ gap: "var(--space-2)", flexWrap: "wrap" }}>
                <Badge tone={m.enabled ? "accent" : "muted"}>
                  {strings.serverModules.stateSummary(m.enabled, MODULE_ENABLED_SOURCE_LABEL[m.enabled_source])}
                </Badge>
                <Badge tone={m.has_override ? "info" : "muted"}>
                  {m.has_override ? strings.serverModules.overridden : strings.serverModules.followsPolicy}
                </Badge>
              </span>
            ),
            control: (
              <ToggleSwitch
                checked={m.entitled}
                label={strings.serverModules.entitledLabel(m.name)}
                onChange={(next) => void guard(
                  `/api/v1/system/orgs/${orgId}/module-entitlements/${m.module_key}/preview`,
                  { entitled: next },
                  () => setEntitled(m, next),
                )}
              />
            ),
          }))}
        />
      )}
      {dialog}
    </CollapsibleSection>
  );
}

/** The Server Management "Modules" group. */
export function ServerModulesTab() {
  // The deployment-wide policy and defaults belong to a Module administrator or server administrator; a
  // Platform subscription manager sets only one organisation's availability (the server refuses the rest).
  const access = useServerAccess();
  const deploymentWide = !!access?.roles.some((r) => r === "server_admin" || r === "module_administrator");
  return (
    <div className="stack">
      {deploymentWide && <EntitlementPolicySection />}
      {deploymentWide && <ServerDefaultsSection />}
      <OrganisationAvailabilitySection />
    </div>
  );
}
