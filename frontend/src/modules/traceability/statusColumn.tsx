/**
 * Module: modules/traceability/statusColumn
 *
 * The "Traceability" column the module adds to every record list: each judged record's status, with an excepted record
 * shown apart from a complete one.
 *
 * Design decisions: a record no rule applies to has no cell, so the column is offered only on a list holding a judged
 * record; a project with rules off, or a type no rule judges, answers nothing.
 *
 * Dependencies: `statusApi`.
 */
import type { ReactNode } from "react";

import { Badge } from "../../components/Badge";
import { RECORD_STATUS_LABEL, RECORD_STATUS_TONE } from "./ruleTypes";
import { statusApi } from "./traceabilityApi";

/** `RecordListColumnDef.load`: the status badge of each record a rule applies to. */
export async function loadStatusCells(projectId: string, artefactType: string, recordIds: string[]): Promise<Record<string, ReactNode>> {
  if (recordIds.length === 0) return {};
  const found = await statusApi.type(projectId, artefactType, { recordIds });
  return Object.fromEntries(
    found.records
      .filter((record) => record.status !== "not_applicable")
      .map((record) => [
        record.record_id,
        <Badge key={record.record_id} tone={RECORD_STATUS_TONE[record.status]}>{RECORD_STATUS_LABEL[record.status]}</Badge>,
      ]),
  );
}
