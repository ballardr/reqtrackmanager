/**
 * Module: components/ProjectDefinitionNotice
 *
 * What every project screen that defines a kind of policy says about the organisation's control of it: a warning while
 * the project may not define its own, and, for a project with child projects, the choice to share its own with them.
 * Nothing is drawn for a project that may define the kind and has nothing to share.
 *
 * Dependencies: `useProjectDefinition` (the caller reads the position and passes it in).
 */
import { useStrings } from "../context/TerminologyContext";
import type { ProjectDefinition } from "../hooks/useProjectDefinition";
import { CheckboxField } from "./FormFields";
import { InlineMessage } from "./InlineMessage";

/** @param definition The project's position on the screen's kind. */
export function ProjectDefinitionNotice({ definition }: { definition: ProjectDefinition }) {
  const strings = useStrings();
  const text = strings.projectDefinitions;
  const { status, offersSharing, setShared } = definition;
  if (!status || (status.allowed && !offersSharing)) return null;
  const parts = status.allowed
    ? []
    : [text.notAllowed(status.label, status.decided_by ?? ""), status.inherits ? text.inherits : "", status.has_own ? text.kept : ""];
  return (
    <div className="stack">
      <InlineMessage tone="warning">{parts.filter(Boolean).join(" ")}</InlineMessage>
      {offersSharing && (
        <CheckboxField
          label={text.share} help={strings.help.definitionSharing(status.label)} checked={status.shared}
          disabled={!status.can_share} onChange={(shared) => void setShared(shared)}
        />
      )}
    </div>
  );
}
