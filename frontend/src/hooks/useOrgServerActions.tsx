/**
 * Module: hooks/useOrgServerActions
 *
 * What the server's owner does to a whole organisation: disable it, enable it again and delete it, with the confirmation
 * each needs. Shared by the row menu of Server administration → Organisations and the organisation's own server
 * administration pages, so both ask and report the same way.
 *
 * Design decisions: disabling is reversible and asks plainly; deleting asks for the organisation's name to be typed.
 * The rights are the server's own answer (`useServerAccess`), which the endpoints apply again.
 *
 * External dependencies: `POST /orgs/{id}/disable`, `POST /orgs/{id}/enable`, `DELETE /orgs/{id}`, `ConfirmDialog`.
 */
import { useState, type ReactNode } from "react";

import { api } from "../api/client";
import type { Organization } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { useOrgLabel, useOrgLabelCapitalized } from "../context/BrandingContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";

/** What was done to the organisation, for the caller to refresh or leave the page. */
export type OrgServerChange = "disabled" | "enabled" | "deleted";

/**
 * @param onChanged Called after a successful action, before its message is shown.
 * @returns The three actions (`disable` and `remove` open their confirmation) and the `dialog` to render.
 */
export function useOrgServerActions(onChanged: (change: OrgServerChange) => void | Promise<void>): {
  disable: (org: Organization) => void;
  enable: (org: Organization) => void;
  remove: (org: Organization) => void;
  dialog: ReactNode;
} {
  const strings = useStrings();
  const orgLabel = useOrgLabel();
  const orgLabelCap = useOrgLabelCapitalized();
  const { showToast } = useToast();
  const [asking, setAsking] = useState<{ kind: "disable" | "remove"; org: Organization } | null>(null);

  async function run(request: () => Promise<unknown>, change: OrgServerChange, message: string) {
    try {
      await request();
      await onChanged(change);
      showToast(message);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    } finally {
      setAsking(null);
    }
  }

  const dialog = asking && (asking.kind === "disable" ? (
    <ConfirmDialog
      title={strings.serverOrgs.disableTitle.replace("{name}", asking.org.name)}
      message={strings.serverOrgs.disableConfirm}
      confirmLabel={strings.serverOrgs.disable}
      onConfirm={() => {
        setAsking(null);
        void run(() => api.post(`/api/v1/orgs/${asking.org.id}/disable`), "disabled", strings.serverOrgs.disabledToast(orgLabelCap));
      }}
      onCancel={() => setAsking(null)}
    />
  ) : (
    <ConfirmDialog
      title={strings.serverOrgs.deleteTitle(orgLabel)}
      message={strings.serverOrgs.deleteHint(asking.org.name, orgLabel)}
      confirmLabel={strings.serverOrgs.deleteConfirmButton}
      requireTypedText={asking.org.name}
      onConfirm={() => run(
        () => api.delete(`/api/v1/orgs/${asking.org.id}`, { confirm_name: asking.org.name }), "deleted", strings.serverOrgs.deletedToast(orgLabelCap),
      )}
      onCancel={() => setAsking(null)}
    />
  ));

  return {
    disable: (org) => setAsking({ kind: "disable", org }),
    enable: (org) => void run(() => api.post(`/api/v1/orgs/${org.id}/enable`), "enabled", strings.serverOrgs.enabledToast(orgLabelCap)),
    remove: (org) => setAsking({ kind: "remove", org }),
    dialog,
  };
}
