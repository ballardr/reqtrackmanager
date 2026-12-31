/**
 * Module: modules/context_strategy/FutureStateRedirects
 *
 * Redirects for the addresses a Future State page had before a Future State became a Strategy of the type "Future state":
 * the project list opens the Strategy list filtered to that type, and a record, project or organisation, opens as the
 * Strategy with the same id.
 *
 * Responsibilities: map each old address to its Strategy address with `Navigate` (replacing the history entry, so Back
 * does not return to the retired address).
 * Dependencies: `react-router-dom`, `types.ts` (`FUTURE_STATE_TYPE_NAME`), `strategyTypes.ts` (`strategyTypeKey`).
 */
import { Navigate, useParams } from "react-router-dom";

import { strategyTypeKey } from "./strategyTypes";
import { FUTURE_STATE_TYPE_NAME } from "./types";

/** The former project Future State list, opened as the Strategy list of that type. */
export function ProjectFutureStatesRedirect() {
  const { projectId } = useParams<{ projectId: string }>();
  return <Navigate replace to={`/projects/${projectId}/modules/context_strategy/strategies?type=${strategyTypeKey(FUTURE_STATE_TYPE_NAME)}`} />;
}

/** A former project Future State page, opened as the Strategy with the same id. */
export function ProjectFutureStateRedirect() {
  const { projectId, futureStateId } = useParams<{ projectId: string; futureStateId: string }>();
  return <Navigate replace to={`/projects/${projectId}/modules/context_strategy/strategies/${futureStateId}`} />;
}

/** A former organisation Future State page, opened as the Strategy with the same id. */
export function OrgFutureStateRedirect() {
  const { organizationId, futureStateId } = useParams<{ organizationId: string; futureStateId: string }>();
  return <Navigate replace to={`/orgs/${organizationId}/modules/context_strategy/strategies/${futureStateId}`} />;
}
