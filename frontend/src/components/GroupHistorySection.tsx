/**
 * Module: components/GroupHistorySection
 *
 * The History section of one organisation group or project group, drawn under its members and managers in
 * organisation administration, project administration and the Groups I manage page alike: the group's recorded
 * changes in a `GroupHistoryPanel`, under a `HeadedSection` whose help states what is kept and for how long.
 *
 * Design decisions: the server decides who may read it (an administrator of the group, or a manager), so a person
 * without the right sees the panel's load error and not data; the screens draw the section only where the group's
 * members and managers are already drawn for the same person.
 */
import { groupHistoryApi, orgGroupHistoryPath, projectGroupHistoryPath, type GroupHistoryApi } from "../api/groupHistory";
import type { GroupScope } from "../api/groupManagers";
import { useStrings } from "../context/TerminologyContext";
import { GroupHistoryPanel } from "./GroupHistoryPanel";
import { HeadedSection } from "./HeadedSection";

/**
 * @param scope The group.
 * @param refreshKey Any value that changes when the group does (its member and manager counts), so the history is read again.
 * @param api The calls (the live ones by default).
 */
export function GroupHistorySection({
  scope, refreshKey, api = groupHistoryApi,
}: { scope: GroupScope; refreshKey?: string; api?: GroupHistoryApi }) {
  const strings = useStrings().groupHistory;
  const basePath = scope.kind === "org_group"
    ? orgGroupHistoryPath(scope.organizationId, scope.groupId)
    : projectGroupHistoryPath(scope.projectId, scope.groupId);
  return (
    <HeadedSection title={strings.heading} help={strings.headingHelp}>
      <GroupHistoryPanel basePath={basePath} organizationId={scope.organizationId} refreshKey={refreshKey} api={api} />
    </HeadedSection>
  );
}
