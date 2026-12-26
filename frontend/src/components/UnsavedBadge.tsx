/**
 * Module: components/UnsavedBadge
 *
 * The pill that marks a record type added to a per-type policy that has no rule yet: such a row is not kept until a
 * rule is set, so it is marked "Not saved" with the reason in its tooltip. Used by every screen that offers
 * "Add record type" (`PolicyTable` and the project panels), so the marker reads the same everywhere.
 */
import { useStrings } from "../context/TerminologyContext";
import { Badge } from "./Badge";

/** A "Not saved" pill with the explanation as its title. */
export function UnsavedBadge() {
  const copy = useStrings().policyTable;
  return <Badge tone="warning" title={copy.unsavedHelp}>{copy.unsaved}</Badge>;
}
