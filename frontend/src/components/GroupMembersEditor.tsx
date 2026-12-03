/**
 * Module: components/GroupMembersEditor
 *
 * The one member editor of an organisation group or a project group, used by organisation administration, project
 * administration and the Groups I manage page: the group's users, each with a remove control, a search to add a
 * user, the organisation groups nested in it, each with a remove control, and a choice to nest another group.
 *
 * Responsibilities: draw the members under a "Members" heading and report adds and removals to the caller. A group
 * whose users come from a directory shows its users read-only with the reason, while its nested groups stay
 * editable.
 *
 * Design decisions: plain data and callbacks only; the caller makes every API call and reloads, so one editor serves
 * administrators and managers alike. An omitted callback removes that control, which is how a read-only caller is
 * drawn. Anything a screen adds beyond users and nested groups (another project's members, an invitation result) is
 * passed as `children` and drawn after them.
 *
 * Dependencies: `HeadedSection`, `ItemRowList`, `IconAction`, `UserAutocomplete`, `InlineSelect`.
 */
import { Lock, Plus, Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";

import type { OrgUser } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { HeadedSection } from "./HeadedSection";
import { IconAction } from "./IconAction";
import { InlineMessage } from "./InlineMessage";
import { ItemRowList } from "./ItemRowList";
import { InlineSelect } from "./LabeledSelect";
import { UserAutocomplete } from "./UserAutocomplete";

/** One member as the editor shows it: `detail` is a muted second part (an email address or a handle). */
export interface GroupMemberRow {
  id: string;
  label: string;
  detail?: string | null;
}

/** How the add-user search finds people; with `organizationId` it searches the server instead of `candidates`. */
export interface GroupUserSearch {
  candidates: OrgUser[];
  organizationId?: string;
  projectId?: string;
  placeholder?: string;
  /** Invites someone by email who is not yet a member of the organisation; omit to offer existing people only. */
  onSelectExternal?: (email: string) => void;
}

/**
 * @param users The group's user members.
 * @param nestedGroups The organisation groups nested in the group, labelled as the screen names them.
 * @param usersLocked The users come from a directory: drawn read-only, with the reason.
 * @param userSearch How the add search finds people; omit (or omit `onAddUser`) for no add control.
 * @param onAddUser Called with the chosen user's id.
 * @param onRemoveUser Called with a user member's id and label; omit for no remove control.
 * @param groupCandidates The groups that may be nested, as `{ id, label }`.
 * @param addGroupLabel The name of the nest choice, as the screen words it (default "Add a group…").
 * @param onAddGroup Called with the chosen group's id; resolves true when it was added, which clears the choice.
 * @param onRemoveGroup Called with a nested group's id and label; omit for no remove control.
 * @param groupError A refusal to show beside the nest control (a cycle, another organisation's group).
 * @param children Further member lists or results drawn after the nested groups.
 */
export function GroupMembersEditor({
  users,
  nestedGroups,
  usersLocked = false,
  userSearch,
  onAddUser,
  onRemoveUser,
  groupCandidates = [],
  addGroupLabel,
  onAddGroup,
  onRemoveGroup,
  groupError,
  children,
}: {
  users: GroupMemberRow[];
  nestedGroups: GroupMemberRow[];
  usersLocked?: boolean;
  userSearch?: GroupUserSearch;
  onAddUser?: (userId: string) => void;
  onRemoveUser?: (userId: string, label: string) => void;
  groupCandidates?: { id: string; label: string }[];
  addGroupLabel?: string;
  onAddGroup?: (groupId: string) => Promise<boolean> | boolean | void;
  onRemoveGroup?: (groupId: string, label: string) => void;
  groupError?: string | null;
  children?: ReactNode;
}) {
  const strings = useStrings();
  const [chosenGroup, setChosenGroup] = useState("");
  const canRemoveUsers = !usersLocked && !!onRemoveUser;
  const nestLabel = addGroupLabel ?? strings.groupManagers.addNestedGroup;

  async function nestChosenGroup() {
    if (!chosenGroup || !onAddGroup) return;
    const added = await onAddGroup(chosenGroup);
    if (added !== false) setChosenGroup("");
  }

  return (
    <HeadedSection title={strings.groupManagers.membersTitle} help={strings.help.groupMembers}>
      {usersLocked && (
        <p className="text-muted row" style={{ margin: 0, gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "flex-start" }}>
          <Lock size={14} aria-hidden="true" style={{ flex: "none", marginTop: "0.2rem" }} />
          <span style={{ minWidth: 0 }}>{strings.groupManagers.usersLocked}</span>
        </p>
      )}
      {users.length === 0 && nestedGroups.length === 0 && !children && (
        <p className="text-muted" style={{ margin: 0 }}>{strings.groupManagers.membersEmpty}</p>
      )}
      {users.length > 0 && (
        <ItemRowList
          label={strings.groupManagers.membersTitle}
          emptyName=""
          items={users.map((user) => ({
            id: user.id,
            name: user.label,
            detail: user.detail ?? undefined,
            actions: canRemoveUsers && onRemoveUser ? (
              <IconAction danger label={strings.groupManagers.removeMember(user.label)} onClick={() => onRemoveUser(user.id, user.label)}>
                <Trash2 size={14} aria-hidden="true" />
              </IconAction>
            ) : undefined,
          }))}
        />
      )}
      {!usersLocked && userSearch && onAddUser && (
        <UserAutocomplete
          users={userSearch.candidates}
          organizationId={userSearch.organizationId}
          projectId={userSearch.projectId}
          placeholder={userSearch.placeholder ?? strings.admin.addMemberPlaceholder}
          onSelect={onAddUser}
          onSelectExternal={userSearch.onSelectExternal}
        />
      )}
      {nestedGroups.length > 0 && (
        <ItemRowList
          label={strings.admin.groups}
          emptyName=""
          items={nestedGroups.map((group) => ({
            id: group.id,
            name: group.label,
            actions: onRemoveGroup ? (
              <IconAction danger label={strings.admin.removeNestedGroup(group.label)} onClick={() => onRemoveGroup(group.id, group.label)}>
                <Trash2 size={14} aria-hidden="true" />
              </IconAction>
            ) : undefined,
          }))}
        />
      )}
      {onAddGroup && groupCandidates.length > 0 && (
        <div className="row" style={{ flexWrap: "nowrap", minWidth: 0 }}>
          <InlineSelect
            ariaLabel={nestLabel}
            placeholder={nestLabel}
            value={chosenGroup}
            options={groupCandidates.map((group) => ({ value: group.id, label: group.label }))}
            onChange={setChosenGroup}
          />
          <IconAction label={strings.groupManagers.addNestedGroupButton} disabled={!chosenGroup} onClick={() => void nestChosenGroup()}>
            <Plus size={14} aria-hidden="true" />
          </IconAction>
        </div>
      )}
      <InlineMessage>{groupError}</InlineMessage>
      {children}
    </HeadedSection>
  );
}
