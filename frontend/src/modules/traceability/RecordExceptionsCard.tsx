/**
 * Module: modules/traceability/RecordExceptionsCard
 *
 * The Exceptions card a record's page shows: the traceability exceptions raised against the record and whether each
 * covers it, with the button that requests another.
 *
 * Responsibilities:
 * - Show nothing where the exceptions part is off, or where no rule applies and no exception was ever raised.
 * - Request an exception for this record (`ExceptionRequestModal`).
 *
 * Design decisions: an exception names its record through its own field and takes no links, so without this card the
 * record's page would show nothing of it.
 *
 * Dependencies: `exceptionApi`, `statusApi`.
 */
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { useRecordRelationsVersion } from "../../api/recordChanges";
import { Badge } from "../../components/Badge";
import { CardHeaderAction } from "../../components/CardHeaderAction";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { ItemRow } from "../../components/ItemRow";
import { RecordCode } from "../../components/RecordCode";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { exceptionApi } from "./exceptionApi";
import { ExceptionRequestModal } from "./ExceptionFormModal";
import { exceptionPath } from "./paths";
import { statusApi } from "./traceabilityApi";
import { exceptionCoverLabel, EXCEPTION_STATUS_LABEL, EXCEPTION_STATUS_TONE, type TraceabilityException } from "./types";

/**
 * @param projectId The record's project.
 * @param artefactType The record's type.
 * @param artefactId The record.
 */
export function RecordExceptionsCard({ projectId, artefactType, artefactId }: { projectId: string; artefactType: string; artefactId: string }) {
  const version = useRecordRelationsVersion();
  const [found, setFound] = useState<{ id: string; exceptions: TraceabilityException[]; judged: boolean } | null>(null);
  const [requesting, setRequesting] = useState(false);

  useLoadOnChange(async () => {
    try {
      const exceptions = await exceptionApi.list(projectId, { record_id: artefactId, include_archived: true });
      // A record no rule applies to has nothing to be excepted from.
      const status = await statusApi.record(projectId, artefactType, artefactId).catch(() => null);
      setFound({ id: artefactId, exceptions, judged: (status?.rules.length ?? 0) > 0 });
    } catch {
      setFound(null);
    }
  }, [projectId, artefactType, artefactId, version]);

  if (!found || found.id !== artefactId || (found.exceptions.length === 0 && !found.judged)) return null;

  return (
    <DetailCard heading="Exceptions">
      {found.judged && (
        <CardHeaderAction>
          <button type="button" className="btn btn-sm row" onClick={() => setRequesting(true)}>
            <Plus size={14} aria-hidden="true" /> New exception
          </button>
        </CardHeaderAction>
      )}
      {found.exceptions.length === 0 ? (
        <p className="text-muted" style={{ margin: 0 }}>No exception has been raised for this record.</p>
      ) : (
        found.exceptions.map((exception) => (
          <ItemRow
            key={exception.id}
            actions={
              <>
                {exception.is_archived && <Badge tone="muted">Archived</Badge>}
                <Badge tone={exception.covers ? "accent" : "muted"}>{exceptionCoverLabel(exception)}</Badge>
                <Badge tone={EXCEPTION_STATUS_TONE[exception.status]}>{EXCEPTION_STATUS_LABEL[exception.status]}</Badge>
              </>
            }
          >
            <Link to={exceptionPath(projectId, exception.id)}>
              <CellText lines={2}>{exception.title}</CellText>
            </Link>
            {" "}
            <span className="text-muted" style={{ fontSize: "0.8rem" }}><RecordCode code={exception.unique_code} /></span>
          </ItemRow>
        ))
      )}
      {requesting && (
        <ExceptionRequestModal
          projectId={projectId} record={{ artefactType, artefactId }} onClose={() => setRequesting(false)}
          onCreated={() => setRequesting(false)}
        />
      )}
    </DetailCard>
  );
}
