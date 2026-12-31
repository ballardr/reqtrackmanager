/**
 * Module: modules/architecture/RecordDiagramsCard
 *
 * The "Diagrams" card of an element or connection page: every block diagram that draws the record and, for an element, every
 * state machine diagram that describes it, in one list (code, name, type, how it appears, status), each a link to its editor.
 * The page places it directly under its details card, because it is the way to move to another view of the record.
 *
 * Responsibilities: an element's own box on a block diagram (`placed`) carries a **Remove from diagram** row in its actions
 * menu, asked first at Tier 1 and ended with a toast; the row is offered while the element is in use (`removable`).
 *
 * Design decisions: one read per record (`diagrams` on the element or connection API) answers both diagram types after the
 * server has applied visibility, so the card draws what it is given and holds no access rule of its own (a refused removal
 * is reported from the server). A failed read leaves the card out. A caller that changes the list from elsewhere (the Add to
 * a diagram dialog) passes a new `reloadKey` to read it again.
 */
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DetailCard } from "../../components/DetailCard";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useCreatedToast } from "../../hooks/useCreatedToast";
import { projectConnectionApi, projectDiagramApi, projectElementApi } from "./api";
import {
  ARCHITECTURE_STATUS_LABEL, ARCHITECTURE_STATUS_TONE, DIAGRAM_KIND_LABEL, RECORD_DIAGRAM_USAGE_LABEL, type RecordDiagram,
} from "./types";

/** The editor's address for a listed diagram. */
function editorPath(projectId: string, diagram: RecordDiagram): string {
  const folder = diagram.kind === "block" ? "diagrams" : "state-machine-diagrams";
  return `/projects/${projectId}/modules/architecture/${folder}/${diagram.id}`;
}

/** How the record appears on the diagram: "Placed", "Inside <ancestor>", "Drawn", "Rolled up" or "Describes this element". */
function Appearance({ diagram }: { diagram: RecordDiagram }) {
  if (diagram.usage !== "inside") return <>{RECORD_DIAGRAM_USAGE_LABEL[diagram.usage]}</>;
  return (
    <>
      Inside {diagram.via_element_code && <ScopedRecordCode record={{ unique_code: diagram.via_element_code }} />} {diagram.via_element_name}
    </>
  );
}

/**
 * @param projectId The record's project.
 * @param record The element or connection the card is for (its kind picks the read).
 * @param action A control on the heading's line (an element's New state machine diagram button).
 * @param removable Whether an element's own box may be taken off a diagram from this card (false for a connection and for an
 *   element that is out of use).
 * @param reloadKey Changes when the list is to be read again.
 */
export function RecordDiagramsCard({
  projectId, record, action, removable = false, reloadKey = 0,
}: {
  projectId: string;
  record: { kind: "element" | "connection"; id: string };
  action?: ReactNode;
  removable?: boolean;
  reloadKey?: number;
}) {
  const [diagrams, setDiagrams] = useState<RecordDiagram[] | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [removing, setRemoving] = useState<RecordDiagram | null>(null);
  const { showToast } = useToast();
  const announce = useCreatedToast(projectId, "architecture_diagram");

  useEffect(() => {
    let live = true;
    const read = record.kind === "element" ? projectElementApi(projectId).diagrams(record.id) : projectConnectionApi(projectId).diagrams(record.id);
    read.then((list) => { if (live) setDiagrams(list); }).catch(() => { if (live) setDiagrams(null); });
    return () => { live = false; };
  }, [projectId, record.kind, record.id, reloadKey, refresh]);

  /** Takes the element off the diagram it was asked to leave, quoting the diagram's version, then reads the list again. */
  async function removeFromDiagram(diagram: RecordDiagram) {
    setRemoving(null);
    try {
      const api = projectDiagramApi(projectId);
      const updated = await api.removePlacement(diagram.id, (await api.get(diagram.id)).version, record.id);
      announce("Diagram", updated, "no longer shows this element");
      setRefresh((k) => k + 1);
    } catch (err) {
      showToast(toErrorMessage(err, "Could not remove the element from the diagram."), "error");
    }
  }

  if (diagrams === null) return null;
  return (
    <DetailCard heading="Diagrams" action={action}>
      {diagrams.length === 0 ? <p className="text-muted" style={{ margin: 0 }}>Not on any diagram.</p> : (
        <ul style={{ margin: 0, paddingLeft: 0, listStyle: "none" }} className="stack">
          {diagrams.map((d) => (
            <li key={`${d.kind}-${d.id}`} className="row" style={{ gap: "var(--space-3)" }} data-stress-row>
              <div style={{ flex: "1 1 0", minWidth: 0 }}>
                <CellText lines={2} plain={`${d.unique_code} ${d.name} · ${DIAGRAM_KIND_LABEL[d.kind]}`}>
                  <Link to={editorPath(projectId, d)}>
                    <ScopedRecordCode record={{ unique_code: d.unique_code }} /> {d.name}
                  </Link>{" "}
                  <span className="text-muted">{DIAGRAM_KIND_LABEL[d.kind]} · <Appearance diagram={d} /></span>
                </CellText>
              </div>
              <Badge tone={ARCHITECTURE_STATUS_TONE[d.status]}>{ARCHITECTURE_STATUS_LABEL[d.status]}</Badge>
              {removable && d.kind === "block" && d.usage === "placed" && (
                <ActionMenu
                  triggerLabel={`${d.unique_code} ${d.name} actions`}
                  items={[{ label: "Remove from diagram", danger: true, onSelect: () => setRemoving(d) }]}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {removing && (
        <ConfirmDialog
          title="Remove this element from the diagram?"
          message={`${removing.name} no longer shows this element. The element itself is kept, and so are its connections; you can add it to a diagram again at any time.`}
          confirmLabel="Remove" onConfirm={() => void removeFromDiagram(removing)} onCancel={() => setRemoving(null)}
        />
      )}
    </DetailCard>
  );
}
