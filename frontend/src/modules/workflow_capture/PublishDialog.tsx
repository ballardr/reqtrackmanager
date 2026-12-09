/**
 * Module: modules/workflow_capture/PublishDialog
 *
 * Publishing a project's workflow to the organisation: a preview of what is copied and of what an organisation copy
 * cannot keep, the choices that needs, and the publish.
 *
 * Responsibilities:
 * - Choose the content (the approved version or the draft) and, where there is a copy already, whether to replace it.
 * - Ask what to do with each call to a diagram the organisation does not own, and with linked steps a replacement drops.
 * - Say before publishing who will be able to read the copy and what is not copied.
 *
 * Design decisions: the publish quotes the versions of both workflows the preview was made from, so a change in
 * between is refused by the server instead of being published unseen.
 *
 * External dependencies: the module's API, `Modal`, `FormActions`, `LabeledSelect`.
 */
import { useEffect, useState } from "react";

import { FormActions } from "../../components/FormActions";
import { InlineMessage } from "../../components/InlineMessage";
import { LabeledSelect } from "../../components/LabeledSelect";
import { Modal } from "../../components/Modal";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage } from "../../context/ToastContext";
import { ACTOR_UNAVAILABLE_TEXT } from "./actorChoice";
import type { WorkflowApi } from "./api";
import { CALL_UNAVAILABLE_TEXT } from "./callChoice";
import { WORKFLOW_HELP } from "./help";
import {
  PUBLISH_CALL_CHOICE_LABEL, PUBLISH_MODE_LABEL, PUBLISH_SOURCE_LABEL, type PublishCall, type PublishCallChoice,
  type PublishMode, type PublishPreview, type PublishSource, type WorkflowDetail, type WorkflowRef,
} from "./types";
import { useOwnedCodes, useWorkflowCode } from "./useWorkflowCode";

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/** One call the organisation copy cannot keep, with the choice it needs where there is one. */
function CallChoice({
  item, value, onChange,
}: { item: PublishCall; value: PublishCallChoice | ""; onChange: (value: PublishCallChoice | "") => void }) {
  const copy = item.organization_copy;
  const codeOf = useOwnedCodes([item.call, ...(copy ? [copy] : [])]);
  const step = codeOf({ unique_code: item.step_code, organization_id: null });
  const called = item.call.locked
    ? CALL_UNAVAILABLE_TEXT.toLowerCase()
    : `${codeOf(item.call)} ${item.call.title} · ${item.call.diagram_name}`;
  const intro = `${step} ${item.step_name} calls ${called}.`;
  if (!copy) {
    return (
      <p style={{ margin: 0, overflowWrap: "anywhere" }}>
        {`${intro} The organisation has no copy of it, so the step is published without the call.`}
      </p>
    );
  }
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <p style={{ margin: 0, overflowWrap: "anywhere" }}>
        {`${intro} Organisation copy: ${codeOf(copy)} ${copy.title} · ${item.organization_diagram_name}.`}
      </p>
      <LabeledSelect
        required label={`Call from ${step}`} help={WORKFLOW_HELP.publishCalls} placeholder="Choose" value={value}
        onChange={(chosen) => onChange(chosen as PublishCallChoice | "")}
        options={(["organization", "task"] as const).map((choice) => ({ value: choice, label: PUBLISH_CALL_CHOICE_LABEL[choice] }))}
      />
    </div>
  );
}

/** The lanes whose actor belongs to the project, which the organisation copy cannot name. */
function ClearedActors({ items }: { items: PublishPreview["cleared_actors"] }) {
  const codeOf = useOwnedCodes(items.map((item) => ({ unique_code: item.actor.code, organization_id: item.actor.organization_id })));
  const named = ({ actor }: PublishPreview["cleared_actors"][number]) => (actor.locked
    ? ACTOR_UNAVAILABLE_TEXT.toLowerCase()
    : `${actor.type_label} ${codeOf({ unique_code: actor.code, organization_id: actor.organization_id })} ${actor.name}`);
  return (
    <div className="stack" style={{ gap: "var(--space-1)" }}>
      <p style={{ margin: 0 }}>
        These lanes name a record that belongs to this project. The copy keeps the lane name and has no actor.
      </p>
      <ul style={{ margin: 0, overflowWrap: "anywhere" }} aria-label="Actors left out">
        {items.map((item, index) => (
          <li key={index}>{`${item.diagram_name} · ${item.lane_name}: ${named(item)}`}</li>
        ))}
      </ul>
    </div>
  );
}

/**
 * @param client The module's API.
 * @param projectId The project the workflow belongs to.
 * @param workflow The workflow to publish.
 * @param onClose Closes the dialog.
 * @param onPublished Takes the organisation workflow written.
 */
export function PublishDialog({
  client, projectId, workflow, onClose, onPublished,
}: {
  client: WorkflowApi;
  projectId: string;
  workflow: Pick<WorkflowDetail, "id" | "unique_code">;
  onClose: () => void;
  onPublished: (copy: WorkflowRef) => void;
}) {
  const [source, setSource] = useState<PublishSource | undefined>(undefined);
  const [preview, setPreview] = useState<PublishPreview | null>(null);
  const [mode, setMode] = useState<PublishMode>("update");
  const [chosenCalls, setChosenCalls] = useState<Record<string, PublishCallChoice | "">>({});
  const [removed, setRemoved] = useState<"keep" | "delete" | "">("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const code = useWorkflowCode(null);
  const organizationCode = useWorkflowCode(preview?.target?.organization_id);

  useEffect(() => {
    let live = true;
    client.publishPreview(projectId, workflow.id, source)
      .then((found) => {
        if (live) setPreview(found);
      })
      .catch((err) => {
        if (live) setError(toErrorMessage(err, "The publish preview could not be loaded."));
      });
    return () => { live = false; };
  }, [client, projectId, workflow.id, source, refresh]);

  const target = preview?.target ?? null;
  const replaceable = target !== null && target.status !== "archived";
  const effectiveMode: PublishMode = replaceable ? mode : "new";
  const updating = effectiveMode === "update";
  const losing = updating ? target?.removed_linked_steps ?? [] : [];
  const loading = preview === null || (source !== undefined && preview.source !== source);
  const ready = !loading && !busy
    && preview.calls.every((item) => !item.organization_copy || chosenCalls[item.step_id])
    && (losing.length === 0 || removed !== "");

  async function publish() {
    if (!preview) return;
    setBusy(true);
    setError(null);
    try {
      const calls = Object.fromEntries(preview.calls.map((item) => [
        item.step_id, (item.organization_copy ? chosenCalls[item.step_id] : "task") as PublishCallChoice,
      ]));
      onPublished(await client.publish(projectId, workflow.id, {
        source: preview.source, mode: effectiveMode, row_version: preview.row_version,
        target_row_version: updating ? target?.row_version ?? null : null, calls,
        removed_steps: losing.length > 0 && removed ? removed : null,
      }));
    } catch (err) {
      setError(toErrorMessage(err, "The workflow could not be published."));
      setBusy(false);
      // A refusal may mean the preview is out of date.
      setRefresh((n) => n + 1);
    }
  }

  return (
    <Modal title={`Publish ${code(workflow.unique_code)} to the organisation`} size="lg" onClose={onClose}>
      <div className="stack">
        <FormActions
          error={error} onCancel={onClose} saveLabel="Publish" saveDisabled={!ready} onSave={() => void publish()}
        />
        <InlineMessage tone="warning">
          Everyone in the organisation who can open Workflow Capture will be able to read the title, purpose, description,
          diagrams, step text and copied pictures of the organisation copy.
        </InlineMessage>
        {preview === null && !error && <Spinner />}
        {preview && (
          <>
            {preview.sources.length > 1 && (
              <LabeledSelect
                label="Content" help={WORKFLOW_HELP.publishSource} placeholder={null} value={source ?? preview.source}
                onChange={(value) => setSource(value as PublishSource)}
                options={preview.sources.map((value) => ({ value, label: PUBLISH_SOURCE_LABEL[value] }))}
              />
            )}
            {preview.sources.length === 1 && <p style={{ margin: 0 }}>{`Content published: ${PUBLISH_SOURCE_LABEL[preview.source].toLowerCase()}.`}</p>}
            {target && replaceable && (
              <LabeledSelect
                label="Publish as" help={WORKFLOW_HELP.publishMode} placeholder={null} value={mode}
                onChange={(value) => setMode(value as PublishMode)}
                options={(["update", "new"] as const).map((value) => ({ value, label: PUBLISH_MODE_LABEL[value] }))}
              />
            )}
            {target && !replaceable && (
              <InlineMessage tone="warning">
                {`The organisation copy ${organizationCode(target.unique_code)} ${target.title} is archived, so a separate copy is made.`}
              </InlineMessage>
            )}
            {target && updating && (
              <p style={{ margin: 0, overflowWrap: "anywhere" }}>
                {`The content of ${organizationCode(target.unique_code)} ${target.title} is replaced and it returns to draft. Its present content is kept as a version.`}
              </p>
            )}
            {target && updating && target.changed_since_publish && (
              <InlineMessage tone="warning">
                {`The organisation copy has been changed since it was last published (${plural(target.versions_since_publish, "version")} kept since). Those changes are replaced.`}
              </InlineMessage>
            )}
            {!updating && <p style={{ margin: 0 }}>A new organisation workflow is created as a draft, with you as its owner.</p>}
            <p style={{ margin: 0 }}>
              {`Copied: ${plural(preview.diagrams, "diagram")}, ${plural(preview.steps, "step")}, ${plural(preview.flows, "connection")}, ${plural(preview.lanes, "lane")} and ${plural(preview.stages, "stage")}. Tags, links, comments and other attachments are not copied.`}
            </p>
            {preview.pictures.length > 0 && (
              <p style={{ margin: 0, overflowWrap: "anywhere" }}>{`Pictures copied: ${preview.pictures.join(", ")}.`}</p>
            )}
            {preview.cleared_actors.length > 0 && <ClearedActors items={preview.cleared_actors} />}
            {preview.calls.map((item) => (
              <CallChoice
                key={item.step_id} item={item} value={chosenCalls[item.step_id] ?? ""}
                onChange={(value) => setChosenCalls((prev) => ({ ...prev, [item.step_id]: value }))}
              />
            ))}
            {losing.length > 0 && (
              <div className="stack" style={{ gap: "var(--space-1)" }}>
                <p style={{ margin: 0, overflowWrap: "anywhere" }}>
                  {`These steps of the organisation copy have links or comments and are not in the new content: ${losing.join(", ")}.`}
                </p>
                <LabeledSelect
                  required label="These steps" help={WORKFLOW_HELP.publishRemovedSteps} placeholder="Choose" value={removed}
                  onChange={(value) => setRemoved(value as "keep" | "delete" | "")}
                  options={[{ value: "keep", label: "Keep them" }, { value: "delete", label: "Delete them and their links" }]}
                />
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
