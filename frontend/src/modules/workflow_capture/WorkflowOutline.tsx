/**
 * Module: modules/workflow_capture/WorkflowOutline
 *
 * One diagram of a workflow as a card: its steps in order, each with its type and lane, and the connections between
 * them. Read-only. The step named by `highlightStepId` (a link or a search result pointing at a step) is marked.
 */
import { useEffect, useRef } from "react";

import { Badge } from "../../components/Badge";
import { BadgeList } from "../../components/BadgeList";
import { CellText } from "../../components/CellText";
import { DetailCard } from "../../components/DetailCard";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { ScopedRecordCode } from "../../components/ScopedRecordCode";
import { useListSort } from "../../hooks/useListSort";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { sortRows } from "../../utils/sortRows";
import { WORKFLOW_HELP } from "./help";
import { DIAGRAM_KIND_LABEL, FLOW_KIND_LABEL, STEP_TYPE_LABEL, codeRecord, type Diagram, type Step } from "./types";

const STEP_SORT_KEYS = ["order", "code", "name", "type", "lane"] as const;

const stepSortValues = {
  order: (s: Step) => s.position,
  code: (s: Step) => s.unique_code,
  name: (s: Step) => s.name,
  type: (s: Step) => STEP_TYPE_LABEL[s.step_type],
  lane: (s: Step) => s.lane_name,
};

/**
 * @param diagram The diagram with its lanes, steps and flows.
 * @param highlightStepId A step to mark and bring into view, if it is in this diagram.
 */
export function WorkflowOutline({ diagram, highlightStepId }: { diagram: Diagram; highlightStepId?: string | null }) {
  const listSort = useListSort("workflow_outline", STEP_SORT_KEYS, "order", true);
  const marked = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    marked.current?.scrollIntoView({ block: "center" });
  }, [highlightStepId]);

  const columns: DirectoryColumn<Step>[] = [
    { key: "order", label: "Order", sortable: true, render: (s) => s.position + 1 },
    { key: "code", label: "Code", sortable: true, render: (s) => <ScopedRecordCode record={codeRecord(s)} /> },
    {
      key: "name", label: "Name", sortable: true,
      render: (s) => (
        <span ref={s.id === highlightStepId ? marked : undefined} className="stack" style={{ gap: "var(--space-1)" }}>
          <CellText lines={2}>{s.name}</CellText>
          <BadgeList>{s.id === highlightStepId && <Badge tone="accent">Selected step</Badge>}</BadgeList>
        </span>
      ),
    },
    { key: "type", label: "Type", sortable: true, optional: true, render: (s) => STEP_TYPE_LABEL[s.step_type] },
    { key: "lane", label: "Lane", sortable: true, optional: true, render: (s) => <CellText lines={2}>{s.lane_name ?? "—"}</CellText> },
  ];
  const shown = useOptionalColumns("workflow_outline", columns);
  const names = new Map(diagram.steps.map((s) => [s.id, s.name]));

  return (
    <DetailCard
      heading={diagram.name}
      help={WORKFLOW_HELP.outline}
      action={<span className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}><Badge tone="muted">{DIAGRAM_KIND_LABEL[diagram.kind]}</Badge>{shown.chooser}</span>}
    >
      <DirectoryTable
        ariaLabel={`Steps of ${diagram.name}`}
        columns={shown.columns}
        rows={sortRows(diagram.steps, listSort.sort, stepSortValues)}
        sort={listSort.sort}
        onSort={listSort.onHeaderSort}
        rowKey={(s) => s.id}
        emptyState={<p className="text-muted">This diagram has no steps.</p>}
      />
      {diagram.flows.length > 0 && (
        <HeadedSection title="Connections">
          <ul className="stack" style={{ gap: "var(--space-1)", margin: 0 }} aria-label={`Connections of ${diagram.name}`}>
            {diagram.flows.map((flow) => {
              const text = [
                `${names.get(flow.source_step_id) ?? ""} → ${names.get(flow.target_step_id) ?? ""}`,
                flow.flow_kind === "sequence" ? "" : FLOW_KIND_LABEL[flow.flow_kind],
                flow.label,
              ].filter(Boolean).join(" · ");
              return <li key={flow.id} style={{ minWidth: 0 }}><CellText lines={2}>{text}</CellText></li>;
            })}
          </ul>
        </HeadedSection>
      )}
    </DetailCard>
  );
}
