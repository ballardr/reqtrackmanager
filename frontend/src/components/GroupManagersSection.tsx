/**
 * Module: components/GroupManagersSection
 *
 * The managers of one organisation group or project group, and the access the group grants: the one place managers
 * are listed, appointed, changed and removed, in organisation administration, project administration and the Groups
 * I manage page alike.
 *
 * Responsibilities: load the group's managers and the caller's rights (`GET .../groups/{id}/managers`); for a caller
 * who may appoint, offer Add manager (a user or a group of the kinds the group allows), the "May appoint managers"
 * switch of each entry and its removal; for a manager without that right, offer only leaving, on their own entry.
 * Every change asks the server, confirms with a toast and reloads. The access the group grants is listed for a caller
 * who administers or manages it (the server sends none to anyone else).
 *
 * Design decisions: the server decides every right (`can_appoint`, `access`); the section only hides what the caller
 * cannot do, so a stale screen is refused rather than trusted. Removing a manager and leaving are Tier 1
 * confirmations: both are undone only by someone who may appoint. Why managers matter (they may add anyone, themselves
 * included) is in the heading's help, not in the layout.
 *
 * Dependencies: `api/groupManagers` (injectable), `PrincipalSearch` and `usePrincipalDirectory` for the add search,
 * `PrincipalBadge`, `HeadedSection`, `ItemRow`, `ConfirmDialog`, `useMutation` for the toasts.
 */
import { LogOut, Trash2 } from "lucide-react";
import { useState } from "react";

import { groupManagersApi, type GroupManagersApi, type GroupScope } from "../api/groupManagers";
import type { GroupManager, GroupManagers, OrgUser, PrincipalType } from "../api/types";
import { useAuth } from "../context/AuthContext";
import { useStrings } from "../context/TerminologyContext";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useMutation } from "../hooks/useMutation";
import { usePrincipalDirectory } from "../hooks/usePrincipalDirectory";
import { AddPopoverButton } from "./AddPopoverButton";
import { Badge } from "./Badge";
import { CellText } from "./CellText";
import { ConfirmDialog } from "./ConfirmDialog";
import { CheckboxField } from "./FormFields";
import { HeadedSection } from "./HeadedSection";
import { IconAction } from "./IconAction";
import { InlineMessage } from "./InlineMessage";
import { ItemRow } from "./ItemRow";
import { ItemRowList } from "./ItemRowList";
import { PrincipalBadge } from "./PrincipalBadge";
import { PrincipalSearch } from "./PrincipalPicker";
import { Spinner } from "./Spinner";

/** Who may manage an organisation group: a user or an organisation group (the group itself included). */
const ORG_GROUP_MANAGER_KINDS: readonly PrincipalType[] = ["user", "org_group"];
/** Who may manage a project group: a user, an organisation group or a group of the same project. */
const PROJECT_GROUP_MANAGER_KINDS: readonly PrincipalType[] = ["user", "org_group", "project_group"];
const NO_KINDS: readonly PrincipalType[] = [];

/**
 * @param scope The group.
 * @param groupName The group's name, for the confirmations.
 * @param orgUsers People already loaded by the screen; the add search also asks the server.
 * @param onChanged Called after a change, so the screen can refresh its own counts or lists.
 * @param api The calls (the live ones by default).
 */
export function GroupManagersSection({
  scope,
  groupName,
  orgUsers = [],
  onChanged,
  api = groupManagersApi,
}: {
  scope: GroupScope;
  groupName: string;
  orgUsers?: OrgUser[];
  onChanged?: () => void;
  api?: GroupManagersApi;
}) {
  const strings = useStrings();
  const run = useMutation();
  const { user } = useAuth();
  const [data, setData] = useState<GroupManagers | null>(null);
  const [failed, setFailed] = useState(false);
  const [removing, setRemoving] = useState<GroupManager | null>(null);
  const projectId = scope.kind === "project_group" ? scope.projectId : undefined;
  const kinds = scope.kind === "org_group" ? ORG_GROUP_MANAGER_KINDS : PROJECT_GROUP_MANAGER_KINDS;
  // The group lists are read only for a caller who may add a manager.
  const directory = usePrincipalDirectory(scope.organizationId, projectId, data?.can_appoint ? kinds : NO_KINDS);

  async function load() {
    try {
      setData(await api.list(scope));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  useLoadOnChange(load, [scope.kind, scope.organizationId, projectId, scope.groupId, api]);

  async function afterChange() {
    await load();
    onChanged?.();
  }

  const isSelf = (entry: GroupManager) => entry.principal.type === "user" && entry.principal.id === user?.id;
  const managerIds = new Set((data?.managers ?? []).map((m) => `${m.principal.type}:${m.principal.id}`));

  async function add(principal: { type: PrincipalType; id: string }) {
    if (await run(() => api.add(scope, principal, false), { success: strings.groupManagers.added, failure: strings.groupManagers.addFailed })) {
      await afterChange();
    }
  }

  async function setMayAppoint(entry: GroupManager, mayAppoint: boolean) {
    const done = await run(() => api.setMayAppoint(scope, entry.id, mayAppoint), {
      success: strings.groupManagers.changed, failure: strings.groupManagers.changeFailed,
    });
    if (done) await afterChange();
  }

  async function confirmRemove(entry: GroupManager) {
    setRemoving(null);
    const self = isSelf(entry);
    const done = await run(() => api.remove(scope, entry.id), {
      success: self ? strings.groupManagers.left : strings.groupManagers.removed,
      failure: strings.groupManagers.removeFailed,
    });
    if (done) await afterChange();
  }

  if (failed && !data) return <InlineMessage>{strings.groupManagers.loadFailed}</InlineMessage>;
  if (!data) return <Spinner />;

  const addAction = data.can_appoint && (
    <AddPopoverButton label={strings.groupManagers.add}>
      {(close) => (
        <PrincipalSearch
          orgUsers={orgUsers}
          organizationId={scope.organizationId}
          projectId={projectId}
          kinds={kinds}
          orgGroups={directory.orgGroups.filter((g) => !managerIds.has(`org_group:${g.id}`))}
          projectGroups={directory.projectGroups.filter((g) => !managerIds.has(`project_group:${g.id}`))}
          ariaLabel={strings.groupManagers.search}
          onPick={(principal) => {
            close();
            void add(principal);
          }}
        />
      )}
    </AddPopoverButton>
  );

  return (
    <>
      <HeadedSection title={strings.groupManagers.title} help={strings.help.groupManagers} actions={addAction || undefined}>
        {data.managers.length === 0 ? (
          <p className="text-muted" style={{ margin: 0 }}>{strings.groupManagers.empty}</p>
        ) : (
          <ul className="stack" aria-label={strings.groupManagers.title} style={{ margin: 0, padding: 0, listStyle: "none", gap: "var(--space-2)" }}>
            {data.managers.map((entry) => {
              const self = isSelf(entry);
              const label = entry.principal.label;
              return (
                <ItemRow
                  key={entry.id}
                  as="li"
                  data-stress-row
                  actions={
                    <>
                      {data.can_appoint && (
                        <CheckboxField
                          label={strings.groupManagers.mayAppoint}
                          ariaLabel={strings.groupManagers.mayAppointFor(label)}
                          help={strings.help.groupMayAppoint}
                          checked={entry.may_appoint}
                          onChange={(next) => void setMayAppoint(entry, next)}
                        />
                      )}
                      {(data.can_appoint || self) && (
                        <IconAction
                          danger
                          label={self ? strings.groupManagers.leave : strings.groupManagers.remove(label)}
                          onClick={() => setRemoving(entry)}
                        >
                          {self ? <LogOut size={14} aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
                        </IconAction>
                      )}
                    </>
                  }
                >
                  <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "center", minWidth: 0 }}>
                    <span style={{ minWidth: 0 }}><PrincipalBadge principal={entry.principal} /></span>
                    {entry.handle && (
                      <span className="text-muted" style={{ minWidth: 0 }}><CellText>{`@${entry.handle}`}</CellText></span>
                    )}
                    {self && <Badge tone="muted" style={{ flex: "none" }}>{strings.groupManagers.you}</Badge>}
                    {!data.can_appoint && entry.may_appoint && (
                      <Badge tone="info" style={{ flex: "none" }}>{strings.groupManagers.mayAppoint}</Badge>
                    )}
                  </span>
                </ItemRow>
              );
            })}
          </ul>
        )}
      </HeadedSection>
      {data.access !== null && (
        <HeadedSection title={strings.groupManagers.accessTitle} help={strings.help.groupAccess}>
          {data.access.length === 0 ? (
            <p className="text-muted" style={{ margin: 0 }}>{strings.groupManagers.accessEmpty}</p>
          ) : (
            <ItemRowList
              label={strings.groupManagers.accessTitle}
              emptyName=""
              items={data.access.map((line, index) => ({
                id: `${index}`,
                name: strings.groupManagers.accessLine(line.label, line.project_name),
                detail: line.via ? strings.groupManagers.accessVia(line.via) : undefined,
              }))}
            />
          )}
        </HeadedSection>
      )}
      {removing && (
        <ConfirmDialog
          title={isSelf(removing) ? strings.groupManagers.leaveTitle(groupName) : strings.groupManagers.removeTitle(removing.principal.label)}
          message={isSelf(removing) ? strings.groupManagers.leaveMessage : strings.groupManagers.removeMessage(groupName)}
          confirmLabel={isSelf(removing) ? strings.groupManagers.leaveConfirm : strings.groupManagers.removeConfirm}
          onConfirm={() => void confirmRemove(removing)}
          onCancel={() => setRemoving(null)}
        />
      )}
    </>
  );
}
