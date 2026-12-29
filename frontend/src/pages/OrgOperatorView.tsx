/**
 * Module: pages/OrgOperatorView
 *
 * An organisation's settings as a person with a server role sees them without being a member: what the server's owner
 * manages (status, limits, deletion), the directory details read-only and, for a server administrator, the two ways to
 * give the organisation an administrator. Its records, members and other settings are never read.
 *
 * Responsibilities:
 * - Read the directory record (`GET /orgs/{id}`) and, where the person's role allows it, the storage and work figures.
 * - Draw them in the settings menu every other organisation page uses, with the Server administration entry last.
 * - Say why the rest is absent, or that the organisation is disabled, above the page.
 *
 * Design decisions: a figure the server refuses is left out, not shown as an error, because the roles differ in what they
 * may read. A disabled organisation offers no Users page, since nobody can enter it until it is enabled. Rendered by
 * `OrgAdminPage` when the organisation refuses the person.
 *
 * External dependencies: `api`, `ResourceMenu`, `OrgServerAdminPanel`, `orgServerMenu`.
 */
import { useState } from "react";

import { api, ApiError, fileUrl } from "../api/client";
import type { Organization, OrgStorage, OrgWorkLimit, ServerAccess } from "../api/types";
import { BackLink } from "../components/BackLink";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { EntitySwitcher } from "../components/EntitySwitcher";
import { TextField } from "../components/FormFields";
import { FormGrid } from "../components/FormGrid";
import { InlineMessage } from "../components/InlineMessage";
import { Notice } from "../components/Notice";
import { OrgServerAdminPanel } from "../components/OrgServerAdminPanel";
import { RecordField } from "../components/RecordDetailParts";
import { ResourceMenu, type ResourceMenuGroupDef } from "../components/ResourceMenu";
import { Spinner } from "../components/Spinner";
import { UsageFiguresTable, type UsageFigure } from "../components/UsageFiguresTable";
import { useOrgLabel, useOrgLabelCapitalized, useOrgLabelPlural } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useMutation } from "../hooks/useMutation";
import { loadOrgSwitcherOptions } from "../utils/entitySwitcherLoaders";
import { formatFileSize } from "../utils/formatFileSize";
import { orgServerMenu, orgServerMenuKey, orgServerPageAt } from "./orgServerMenu";

/** What the page reads; a figure the person's role may not read is null. */
interface OperatorData {
  org: Organization;
  storage: OrgStorage | null;
  work: OrgWorkLimit | null;
}

/** The fields of the form that creates the organisation's administrator. */
const EMPTY_ADMIN = { email: "", name: "", password: "" };

/**
 * The form that creates an administrator for someone else without the person joining the organisation.
 *
 * @param orgId The organisation.
 */
function CreateAdminForm({ orgId }: { orgId: string }) {
  const strings = useStrings();
  const orgLabel = useOrgLabel();
  const [admin, setAdmin] = useState(EMPTY_ADMIN);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState(false);
  const [saving, setSaving] = useState(false);

  async function create() {
    setError(null);
    setCreated(false);
    setSaving(true);
    try {
      await api.post(`/api/v1/orgs/${orgId}/users`, {
        email: admin.email, display_name: admin.name, password: admin.password, role: "org_admin",
      });
      setAdmin(EMPTY_ADMIN);
      setCreated(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : strings.common.error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <CollapsibleSection sectionKey="orgAdmin.createAdmin" title={strings.orgAdmin.createInitialAdmin} collapsible={false}>
      <FormGrid minColumn="14rem">
        <TextField helpNotNeeded required label={strings.orgAdmin.email} value={admin.email} onChange={(email) => setAdmin({ ...admin, email })} />
        <TextField helpNotNeeded required label={strings.orgAdmin.name} value={admin.name} onChange={(name) => setAdmin({ ...admin, name })} />
        <TextField
          helpNotNeeded required label={strings.orgAdmin.password} value={admin.password}
          onChange={(password) => setAdmin({ ...admin, password })} inputProps={{ type: "password", autoComplete: "new-password" }}
        />
      </FormGrid>
      <InlineMessage>{error}</InlineMessage>
      {created && <InlineMessage tone="success">{strings.orgAdmin.initialAdminCreated(orgLabel)}</InlineMessage>}
      <button
        type="button" className="btn btn-primary" style={{ alignSelf: "flex-start" }} onClick={create}
        disabled={saving || !admin.email || !admin.name || !admin.password}
      >
        {strings.orgAdmin.newUser}
      </button>
    </CollapsibleSection>
  );
}

/**
 * @param orgId The organisation.
 * @param access The person's server access (they may at least view organisations).
 * @param group The address's group segment.
 * @param section The address's section segment.
 * @param onChanged Reads the organisation again in the page around this one, after the person joined it or it was enabled.
 */
export function OrgOperatorView({ orgId, access, group, section, onChanged }: {
  orgId: string;
  access: ServerAccess;
  group: string | undefined;
  section: string | undefined;
  onChanged: () => void | Promise<void>;
}) {
  const strings = useStrings();
  const orgLabel = useOrgLabel();
  const orgLabelCap = useOrgLabelCapitalized();
  const orgLabelPlural = useOrgLabelPlural();
  const run = useMutation();
  const [data, setData] = useState<OperatorData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [joining, setJoining] = useState(false);

  async function load() {
    try {
      const [org, storage, work] = await Promise.all([
        api.get<Organization>(`/api/v1/orgs/${orgId}`),
        api.get<OrgStorage>(`/api/v1/orgs/${orgId}/storage`).catch(() => null),
        api.get<OrgWorkLimit>(`/api/v1/orgs/${orgId}/work-limit`).catch(() => null),
      ]);
      setData({ org, storage, work });
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : strings.common.error);
    }
  }
  useLoadOnChange(load, [orgId]);

  async function refresh() {
    await load();
    await onChanged();
  }

  async function join() {
    setJoining(true);
    try {
      await api.post(`/api/v1/orgs/${orgId}/join-as-admin`);
      await onChanged();
    } finally {
      setJoining(false);
    }
  }

  const back = { to: "/server/organisations", label: strings.orgAdmin.organizationsLink(orgLabelPlural) };
  if (error) return <div className="card stack"><div><BackLink {...back} /></div><p>{error}</p></div>;
  if (!data || data.org.id !== orgId) return <Spinner />;
  const { org, storage, work } = data;
  const usage = strings.orgAdmin.usage;

  const base = `/orgs/${orgId}/admin`;
  const canAddAdmin = access.can_administer_server && org.is_active;
  const groups: ResourceMenuGroupDef<string>[] = [
    { key: "overview", label: strings.orgAdmin.groupOverview, href: `${base}/overview` },
    { key: "details", label: strings.orgAdmin.groupOrganisationDetails(orgLabelCap), href: `${base}/details` },
    ...(canAddAdmin ? [{ key: "users", label: strings.orgAdmin.groupUsers, href: `${base}/users` }] : []),
    ...orgServerMenu(orgId, access),
  ];
  const serverPage = orgServerPageAt(group, section, access);
  const active = serverPage ? orgServerMenuKey(serverPage) : (groups.find((g) => g.key === group && !g.children)?.key ?? "overview");

  const figures: UsageFigure[] = [
    { key: "status", measure: strings.serverOrgs.status, value: org.is_active ? strings.serverOrgs.active : strings.serverOrgs.disabled },
    { key: "created", measure: strings.serverOrgs.created, value: new Date(org.created_at).toLocaleDateString() },
    ...(storage ? [
      { key: "storage", measure: usage.storage, value: formatFileSize(storage.used_bytes) },
      {
        key: "limit", measure: usage.storageLimit,
        value: storage.effective_quota_bytes === null ? usage.noLimit : formatFileSize(storage.effective_quota_bytes),
      },
      {
        key: "uploads", measure: usage.fileUploads,
        value: storage.file_uploads_enabled && storage.deployment_uploads_enabled ? usage.uploadsEnabled : usage.uploadsDisabled,
      },
    ] : []),
    ...(work ? [
      { key: "workLimit", measure: usage.workLimit, value: work.effective_limit?.toLocaleString() ?? usage.noLimit },
      { key: "workRunning", measure: usage.workRunning, value: work.running.toLocaleString() },
      { key: "workWaiting", measure: usage.workWaiting, value: work.waiting.toLocaleString() },
      { key: "workRefused", measure: usage.workRefused, value: work.refused_last_day.toLocaleString() },
    ] : []),
  ];

  const joinButton = (
    <button type="button" className="btn" style={{ alignSelf: "flex-start" }} onClick={() => run(join, "grant", "administrator access")} disabled={joining}>
      {strings.orgAdmin.joinAsAdmin(orgLabel)}
    </button>
  );

  return (
    <div className="stack">
      <ResourceMenu
        back={back}
        title={org.name}
        subtitle={strings.orgAdmin.adminSubtitle(orgLabelCap)}
        titleAdornment={<EntitySwitcher label="Switch organisation" currentId={orgId} loadOptions={() => loadOrgSwitcherOptions("admin")} />}
        ariaLabel={strings.orgAdmin.sectionsNav}
        groups={groups}
        active={active}
      >
        <div className="stack">
          <Notice
            title={org.is_active ? strings.orgAdmin.notAMemberTitle(orgLabel) : strings.serverOrgs.disabledNotice(orgLabel)}
            action={canAddAdmin && active !== "users" && joinButton}
          >
            {org.is_active ? strings.orgAdmin.notAMemberHint(orgLabel) : strings.serverOrgs.disabledNoticeHint}
          </Notice>
          {active === "overview" && <UsageFiguresTable rows={figures} />}
          {active === "details" && (
            <CollapsibleSection sectionKey="orgAdmin.operatorDetails" title={strings.orgAdmin.groupOrganisationDetails(orgLabelCap)} collapsible={false}>
              {org.logo_file_id && <img src={fileUrl(org.logo_file_id)} alt={strings.orgAdmin.logo(org.name)} style={{ height: 40, alignSelf: "flex-start" }} />}
              <FormGrid minColumn="14rem">
                <RecordField label={strings.serverOrgs.name} value={org.name} />
                <RecordField label={strings.orgAdmin.operatorCode} value={org.code} />
                <RecordField label={strings.companyDetails.companyName} value={org.email_footer_company_name || strings.orgAdmin.notSet} />
                <RecordField label={strings.companyDetails.website} value={org.email_footer_website || strings.orgAdmin.notSet} />
                <RecordField label={strings.companyDetails.address} value={org.email_footer_address || strings.orgAdmin.notSet} />
              </FormGrid>
              <p className="text-muted">{strings.orgAdmin.readOnlyDetails(orgLabel)}</p>
            </CollapsibleSection>
          )}
          {active === "users" && (
            <>
              <CollapsibleSection sectionKey="orgAdmin.join" title={strings.orgAdmin.joinHeading} collapsible={false}>{joinButton}</CollapsibleSection>
              <CreateAdminForm orgId={orgId} />
            </>
          )}
          {serverPage && <OrgServerAdminPanel org={org} access={access} page={serverPage} onChanged={refresh} />}
        </div>
      </ResourceMenu>
    </div>
  );
}
