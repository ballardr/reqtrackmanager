/**
 * Module: components/ModuleUseWarning
 *
 * The warnings shown before a module is switched off while it is in use: the organisation's own switch (where something
 * keeps the module on in some projects) and a server-level change (which organisations actively use it).
 *
 * Responsibilities:
 * - `ModuleSwitchOffDialog`: what keeps the module on or asks for it, how many projects use it and a link to them.
 * - `ModuleUseLosses`: one line per organisation that would lose the module, with the count and link where the viewer
 *   administers that organisation.
 * - Link to the project list filtered to the projects using a module or part.
 *
 * Design decisions:
 * - Projects are never listed here, since the list can be long: the link opens the project list with its module filter,
 *   in a new tab so the pending change stays where it is.
 * - A server role reads no organisation content, so an organisation the viewer does not administer is only named.
 *
 * Dependencies: `ConfirmDialog`, `react-router`.
 */
import { Link } from "react-router-dom";

import type { ModuleUse, ModuleUseLoss } from "../api/types";
import { useStrings } from "../context/TerminologyContext";
import { ConfirmDialog } from "./ConfirmDialog";

const WRAP = { overflowWrap: "anywhere" } as const;

/** The number of organisations named before the rest are counted. */
export const LOSSES_SHOWN = 10;

/**
 * @param organizationId The organisation.
 * @param filterValue A module key, or `module:part`.
 * @returns The project list of that organisation, filtered to the projects using the module, including templates and
 * projects the viewer only administers.
 */
function moduleUseListPath(organizationId: string, filterValue: string): string {
  const query = new URLSearchParams({ org: organizationId, module: filterValue, not_member: "1", templates: "1" });
  return `/projects?${query.toString()}`;
}

/** The link to the projects using a module. */
function ShowProjectsLink({ organizationId, filterValue, count, of }: { organizationId: string; filterValue: string; count: number; of?: string }) {
  const strings = useStrings();
  return (
    <Link
      className="btn btn-sm" style={{ alignSelf: "flex-start" }} target="_blank" rel="noopener"
      to={moduleUseListPath(organizationId, filterValue)} aria-label={of ? strings.moduleUse.showProjectsOf(count, of) : undefined}
    >
      {strings.moduleUse.showProjects(count)}
    </Link>
  );
}

/**
 * @param what The name of the module or part being switched off.
 * @param organizationId The organisation.
 * @param filterValue The project list's module filter value for it.
 * @param use Who uses it and what keeps it on.
 * @param onConfirm Switches it off.
 * @param onCancel Leaves it on.
 */
export function ModuleSwitchOffDialog({
  what, organizationId, filterValue, use, onConfirm, onCancel,
}: {
  what: string;
  organizationId: string;
  filterValue: string;
  use: ModuleUse;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const strings = useStrings();
  return (
    <ConfirmDialog
      title={strings.moduleUse.switchOffTitle(what)}
      confirmLabel={strings.moduleUse.switchOffConfirm}
      onConfirm={onConfirm}
      onCancel={onCancel}
      message={
        <div className="stack">
          {use.kept_on_by.length > 0 && (
            <p style={{ margin: 0, ...WRAP }}>{strings.moduleUse.keptOn(what, use.kept_on_label ?? "", use.kept_on_by)}</p>
          )}
          {(use.required_by?.length ?? 0) > 0 && (
            <p style={{ margin: 0, ...WRAP }}>{strings.moduleUse.requiredBy(what, use.required_by_label ?? "", use.required_by ?? [])}</p>
          )}
          <p style={{ margin: 0 }}>{strings.moduleUse.inUse(use.project_count)}</p>
          <ShowProjectsLink organizationId={organizationId} filterValue={filterValue} count={use.project_count} />
        </div>
      }
    />
  );
}

/** @param losses The organisations that would lose a module they use. */
export function ModuleUseLosses({ losses }: { losses: ModuleUseLoss[] }) {
  const strings = useStrings();
  const hidden = losses.length - LOSSES_SHOWN;
  return (
    <div className="stack">
      <ul className="stack" aria-label={strings.moduleUse.lossesLabel} style={{ margin: 0, paddingLeft: "1.25rem", maxHeight: "40vh", overflowY: "auto" }}>
        {losses.slice(0, LOSSES_SHOWN).map((loss) => (
          <li key={`${loss.organization_id}:${loss.module_key}`} data-stress-row style={{ minWidth: 0 }}>
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              <span style={WRAP}>{strings.moduleUse.activeUse(loss.organization_name, loss.module_name)}</span>
              {loss.project_count !== null && (
                <ShowProjectsLink
                  organizationId={loss.organization_id} filterValue={loss.module_key} count={loss.project_count} of={loss.organization_name}
                />
              )}
            </div>
          </li>
        ))}
      </ul>
      {hidden > 0 && <p style={{ margin: 0 }}>{strings.moduleUse.more(hidden)}</p>}
    </div>
  );
}
