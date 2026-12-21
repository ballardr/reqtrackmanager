/**
 * Module: modules/context_strategy/strategyTypes
 *
 * The Strategy type list as the Strategy screens read it.
 *
 * Responsibilities:
 * - `strategyTypeKey`: the key a list filter and a report link carry for a type name, the client twin of the backend's
 *   `strategy_types.type_key` (case-folded, each run of blanks an underscore).
 * - `useStrategyTypeChoices`: the types a form offers for a new or edited Strategy, from the project's effective list
 *   (enabled entries) or the organisation's list (active entries).
 *
 * Dependencies: `api.ts` (`projectStrategyTypeApi`, `orgStrategyTypeApi`).
 */
import { useEffect, useState } from "react";

import { orgStrategyTypeApi, projectStrategyTypeApi } from "./api";
import { STRATEGY_TYPE_NAME, type StrategyTypeChoice } from "./types";

/**
 * The key of a Strategy type name, as the list's `type` filter takes it ("Future state" is `future_state`).
 *
 * @param name The type's display name.
 * @returns The key.
 */
export function strategyTypeKey(name: string): string {
  return name.trim().toLowerCase().split(/\s+/).join("_");
}

/**
 * The type a new Strategy takes when the person has not chosen one: the type named "Strategy", else the first.
 *
 * @param choices The types on offer.
 * @returns The default type's id, or an empty string when there is none.
 */
export function defaultStrategyTypeId(choices: readonly StrategyTypeChoice[]): string {
  return (choices.find((c) => c.name === STRATEGY_TYPE_NAME) ?? choices[0])?.id ?? "";
}

/**
 * Loads the types a Strategy form offers in a scope.
 *
 * @param scope The project (its effective list) or, for an organisation Strategy, the organisation.
 * @returns The types, `null` while loading, and the names of every entry the owner's list holds (enabled or not).
 */
export function useStrategyTypeChoices(scope: { projectId?: string; organizationId?: string }): {
  choices: StrategyTypeChoice[] | null;
  names: string[];
} {
  const { projectId, organizationId } = scope;
  const [state, setState] = useState<{ choices: StrategyTypeChoice[]; names: string[] } | null>(null);

  useEffect(() => {
    let active = true;
    const load = projectId
      ? projectStrategyTypeApi.list(projectId).then((rows) => ({
          choices: [...rows].sort((a, b) => a.display_order - b.display_order).filter((r) => r.is_enabled).map((r) => ({ id: r.id, name: r.name })),
          names: rows.map((r) => r.name),
        }))
      : organizationId
        ? orgStrategyTypeApi.list(organizationId).then((rows) => ({
            choices: [...rows].sort((a, b) => a.sort_order - b.sort_order).filter((r) => r.is_active).map((r) => ({ id: r.id, name: r.name })),
            names: rows.map((r) => r.name),
          }))
        : null;
    if (load === null) return undefined;
    load.then((next) => { if (active) setState(next); }).catch(() => { if (active) setState({ choices: [], names: [] }); });
    return () => { active = false; };
  }, [projectId, organizationId]);

  return { choices: state?.choices ?? null, names: state?.names ?? [] };
}
