/**
 * Module: components/WatchingPanel
 *
 * The users and groups watching one record (users and groups on parity): each user, and each member of a watching group
 * who can view the project, is notified of the record's new comments. Every viewer subscribes or unsubscribes
 * themselves with the button at the top; project managers and administrators add and remove other watchers; everyone
 * else sees who is watching.
 *
 * A tab of the detail page's aside card (`DetailLayout`), compact by design: the Subscribe button, then watchers as
 * chips with a remove button each and one (+) button opening the picker in a popover, so a record nobody watches costs
 * two lines. `useRecordWatching` (hooks/useRecordWatching) builds the tab.
 */
import { Bell, BellOff } from "lucide-react";

import type { Principal } from "../api/types";
import type { Watchers } from "../hooks/useWatchers";
import { t } from "../i18n/strings";
import { AddPopoverButton } from "./AddPopoverButton";
import { ClearButton } from "./ClearButton";
import { FieldCaption } from "./FieldHelp";
import { PrincipalBadge } from "./PrincipalBadge";
import { PrincipalPicker } from "./PrincipalPicker";
import { ToggleButton } from "./ToggleButton";

const strings = t();

/**
 * The tab content: the watchers and, for a manager, the add and remove controls.
 *
 * @param state The record's watchers (`useWatchers`), already loaded.
 * @param organizationId The project's organisation, to list its groups and search its users.
 * @param projectId The record's project, to list its groups and scope the user search; absent for a record the organisation owns.
 * @param canManage Whether the viewer may add and remove watchers (project manager or administrator).
 * @param subscribed Whether the viewer follows the record themselves.
 * @param onToggleSubscription Subscribes the viewer, or unsubscribes them when they follow it.
 */
export function WatchingPanel({
  state, organizationId, projectId, canManage, subscribed, onToggleSubscription,
}: {
  state: Watchers;
  organizationId?: string;
  projectId?: string;
  canManage: boolean;
  subscribed: boolean;
  onToggleSubscription: () => void;
}) {
  const watchers = state.watchers ?? [];
  return (
    <div className="stack" style={{ gap: "var(--space-2)" }}>
      <div>
        <ToggleButton
          label={subscribed ? strings.watchers.unsubscribe : strings.watchers.subscribe} iconOnly={false}
          help={strings.help.subscribe} onClick={onToggleSubscription}
        >
          {subscribed ? <BellOff aria-hidden /> : <Bell aria-hidden />}
          {subscribed ? strings.watchers.unsubscribe : strings.watchers.subscribe}
        </ToggleButton>
      </div>
      <FieldCaption muted label={strings.watchers.caption} help={strings.help.watchers} />
      <div className="row" style={{ gap: "var(--space-2)", alignItems: "center", flexWrap: "wrap" }}>
        {watchers.length === 0 && <span className="text-muted">{strings.watchers.none}</span>}
        {watchers.map((watcher) => (
          <WatcherChip key={`${watcher.type}:${watcher.id}`} watcher={watcher} onRemove={canManage ? () => state.remove(watcher) : undefined} />
        ))}
        {canManage && (
          <AddPopoverButton label={strings.watchers.add}>
            {(close) => (
              <PrincipalPicker
                orgUsers={[]} organizationId={organizationId} projectId={projectId} value={null}
                onChange={(principal) => { void state.add(principal); close(); }}
                ariaLabel={strings.watchers.add}
              />
            )}
          </AddPopoverButton>
        )}
      </div>
    </div>
  );
}

/** One watcher: its badge and, for a manager, a button that stops it watching. */
function WatcherChip({ watcher, onRemove }: { watcher: Principal; onRemove?: () => void }) {
  const label = `${strings.watchers.stopWatching}: ${watcher.label}`;
  return (
    <span className="row" style={{ gap: "var(--space-1)", alignItems: "center" }}>
      <PrincipalBadge principal={watcher} />
      {onRemove && (
        <ClearButton label={label} onClick={onRemove} />
      )}
    </span>
  );
}
