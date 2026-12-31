/**
 * Module: components/OrgServerAdminPanel
 *
 * The pages of an organisation's Server administration group: its limits, and its status with Disable or Enable and Delete.
 *
 * Design decisions: each action is drawn only for a person the server allows it for; both are the actions of the row menu
 * in Server administration → Organisations (`useOrgServerActions`). After a deletion the person is taken to that list,
 * since the page they were on no longer exists.
 *
 * External dependencies: `OrgLimitsPanel`, `useOrgServerActions`, `CollapsibleSection`.
 */
import { useNavigate } from "react-router-dom";

import type { Organization, ServerAccess } from "../api/types";
import { useOrgLabel } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { useOrgServerActions } from "../hooks/useOrgServerActions";
import type { OrgServerPage } from "../pages/orgServerMenu";
import { Badge } from "./Badge";
import { CollapsibleSection } from "./CollapsibleSection";
import { OrgLimitsPanel } from "./OrgLimitsPanel";

/**
 * @param org The organisation.
 * @param access The person's server access.
 * @param page Which page of the group to draw.
 * @param onChanged Called after the organisation was disabled or enabled, to read it again.
 */
export function OrgServerAdminPanel({ org, access, page, onChanged }: {
  org: Organization;
  access: ServerAccess;
  page: OrgServerPage;
  onChanged: () => void | Promise<void>;
}) {
  const strings = useStrings();
  const orgLabel = useOrgLabel();
  const navigate = useNavigate();
  const actions = useOrgServerActions((change) => (change === "deleted" ? navigate("/server/organisations") : onChanged()));

  if (page === "limits") return <OrgLimitsPanel orgId={org.id} />;
  return (
    <div className="stack">
      <CollapsibleSection sectionKey="orgAdmin.server.status" title={strings.serverOrgs.status} collapsible={false}>
        <div className="row" style={{ alignItems: "center" }}>
          <Badge tone={org.is_active ? undefined : "danger"}>{org.is_active ? strings.serverOrgs.active : strings.serverOrgs.disabled}</Badge>
          {org.disabled_at && <span className="text-muted">{strings.serverOrgs.disabledSince(new Date(org.disabled_at).toLocaleString())}</span>}
        </div>
        {access.can_create_organizations && (
          <>
            <p className="text-muted">{org.is_active ? strings.serverOrgs.disableHint(orgLabel) : strings.serverOrgs.enableHint(orgLabel)}</p>
            <button type="button" className="btn" style={{ alignSelf: "flex-start" }} onClick={() => (org.is_active ? actions.disable(org) : actions.enable(org))}>
              {org.is_active ? strings.serverOrgs.disable : strings.serverOrgs.enable}
            </button>
          </>
        )}
      </CollapsibleSection>
      {access.can_delete_organizations && (
        <CollapsibleSection sectionKey="orgAdmin.server.delete" title={strings.serverOrgs.delete} collapsible={false}>
          <p className="text-muted">{strings.serverOrgs.deleteShortHint(orgLabel)}</p>
          <button type="button" className="btn btn-danger" style={{ alignSelf: "flex-start" }} onClick={() => actions.remove(org)}>
            {strings.serverOrgs.delete}
          </button>
        </CollapsibleSection>
      )}
      {actions.dialog}
    </div>
  );
}
