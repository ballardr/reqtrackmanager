/**
 * Module: pages/orgServerMenu
 *
 * The Server administration entry of an organisation's settings menu: which of its pages a person may open, their
 * addresses, and which one an address names. Shared by the page a member sees and the one a person who is not a member
 * sees, so the entry is the same in both.
 *
 * Design decisions: the entry exists only for a person with a server role (`ServerAccess`, the server's answer), so an
 * organisation's own administrator is never shown a page they cannot use.
 */
import type { ServerAccess } from "../api/types";
import type { ResourceMenuGroupDef } from "../components/ResourceMenu";
import { t } from "../i18n/strings";

/** The menu key and address segment of the group; a module's section may not take it. */
export const ORG_SERVER_GROUP_KEY = "server";

/** The pages of the group by their address segment. */
export type OrgServerPage = "limits" | "status";

/** The address of one page of the group. */
export function orgServerPath(orgId: string, page: OrgServerPage): string {
  return `/orgs/${orgId}/admin/${ORG_SERVER_GROUP_KEY}/${page}`;
}

/** The menu key of one page of the group. */
export function orgServerMenuKey(page: OrgServerPage): string {
  return `${ORG_SERVER_GROUP_KEY}-${page}`;
}

/**
 * @param access The person's server access.
 * @returns The pages of the group they may open, in menu order.
 */
export function orgServerPages(access: ServerAccess | null): OrgServerPage[] {
  if (!access) return [];
  return [
    ...(access.can_create_organizations ? ["limits" as const] : []),
    ...(access.can_create_organizations || access.can_delete_organizations ? ["status" as const] : []),
  ];
}

/**
 * @param orgId The organisation.
 * @param access The person's server access.
 * @returns The menu entry, as a list of none or one, with a divider before it.
 */
export function orgServerMenu(orgId: string, access: ServerAccess | null): ResourceMenuGroupDef<string>[] {
  const strings = t();
  const labels: Record<OrgServerPage, string> = { limits: strings.serverOrgs.limitsHeading, status: strings.serverOrgs.statusHeading };
  const children = orgServerPages(access).map((page) => ({ key: orgServerMenuKey(page), label: labels[page], href: orgServerPath(orgId, page) }));
  if (children.length === 0) return [];
  return [{ key: ORG_SERVER_GROUP_KEY, label: strings.serverOrgs.group, href: children[0].href, children, dividerBefore: true }];
}

/**
 * @param group The address's group segment.
 * @param section The address's section segment.
 * @param access The person's server access.
 * @returns The page the address names, the first one for the bare group, or null when it is not theirs to open.
 */
export function orgServerPageAt(group: string | undefined, section: string | undefined, access: ServerAccess | null): OrgServerPage | null {
  if (group !== ORG_SERVER_GROUP_KEY) return null;
  const pages = orgServerPages(access);
  return section ? (pages.find((page) => page === section) ?? null) : (pages[0] ?? null);
}
