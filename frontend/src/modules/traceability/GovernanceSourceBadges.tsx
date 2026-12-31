/**
 * Module: modules/traceability/GovernanceSourceBadges
 *
 * The pills that say where a setting comes from (a profile, this project, a parent project, the organisation or the
 * built-in default). A profile pill opens that profile's view in the project when the screen offers one.
 *
 * Design decisions: pills are a `BadgeList`, so a long profile name wraps under the setting and never changes the row's
 * shape; a profile pill is a button with a tooltip, never a native `title`.
 *
 * Dependencies: `Badge`, `BadgeList`, `Tooltip`, `overviewText`.
 */
import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { Tooltip } from "../../components/Tooltip";
import { overviewSourceLabel, overviewSourceTone } from "./overviewText";
import type { OverviewSource } from "./types";

/**
 * @param sources Where the setting comes from.
 * @param onOpenProfile Opens a profile by id; without it a profile pill is plain.
 */
export function GovernanceSourceBadges({ sources, onOpenProfile }: { sources: OverviewSource[]; onOpenProfile?: (profileId: string) => void }) {
  return (
    <div data-wrap-ok="the sources of a setting are pills that wrap one under the other"><BadgeList>
      {sources.map((source) => {
        const pill = <Badge tone={overviewSourceTone(source)}>{overviewSourceLabel(source)}</Badge>;
        const profileId = source.profile_id;
        if (source.kind !== "profile" || profileId === null || !onOpenProfile) return <span key={`${source.kind}:${source.name}`}>{pill}</span>;
        return (
          <Tooltip key={`${source.kind}:${source.name}`} label="Read what this profile sets in this project">
            <button type="button" className="link-button" aria-label={`Open profile ${source.name}`} onClick={() => onOpenProfile(profileId)}>
              {pill}
            </button>
          </Tooltip>
        );
      })}
    </BadgeList></div>
  );
}
