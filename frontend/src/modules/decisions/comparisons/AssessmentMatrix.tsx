/**
 * Module: modules/decisions/comparisons/AssessmentMatrix
 *
 * The evaluation matrix: options against criteria with a value in each cell, for scoring, for an evaluator's own scores and for
 * reading a version.
 *
 * Responsibilities:
 * - Draw the criteria as rows and the options as columns, or turned, with the first column and the heading row in view while the
 *   matrix scrolls in its own box.
 * - Edit a score, a number or a result in its cell, and open a cell, an option or a criterion.
 * - Move between cells: Tab as in any form, Enter and Shift+Enter down and up, and the up and down arrows in a score.
 * - Change the order of what stands in the rows.
 *
 * Design decisions:
 * - It holds no values: the caller gives each cell and receives each change, so one matrix serves agreed scores, an evaluator's
 *   and a version's.
 * - Every row and column has a fixed size, so only the part in view is drawn without measuring, and a long name cannot change the
 *   shape of the matrix. A small matrix is drawn whole.
 * - A note about a cell ("Proposed by AI") is words under its value; the tint of a changed cell repeats its left edge mark.
 *
 * External dependencies: `RowReorder`, the shared inline fields, `matrix.css`.
 */
import { FileText, NotebookPen } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../../components/ActionMenu";
import { Badge } from "../../../components/Badge";
import { CellText } from "../../../components/CellText";
import { InlineTextInput } from "../../../components/FormFields";
import { IconAction } from "../../../components/IconAction";
import { InlineSelect } from "../../../components/LabeledSelect";
import { flatRows } from "../../../components/reorderSlots";
import { ReorderGrip, RowReorder } from "../../../components/RowReorder";
import { labelOptions } from "../../../utils/labelOptions";
import { ASSESSMENT_RESULT_LABEL } from "./partTypes";
import { OPTION_STATE_LABEL } from "./types";
import type { AssessmentScale } from "../../../utils/assessment";
import "./matrix.css";

/** Sizes in pixels. Each holds a name and its line in two lines of text. A row of options holds a line more than a row of criteria, and a narrow box puts the buttons under the name. */
const CRITERION_ROW_PX = 92;
const OPTION_ROW_PX = 116;
const NARROW_ROW_PX = 144;
const COLUMN_PX = 156;
const NAME_PX = 248;
const OPTION_NAME_PX = 288;
const NARROW_NAME_PX = 150;
/** The box's width from which the first column has its full width. */
const ROOMY_PX = 640;
/** More rows or columns than this are drawn only where they are in view. */
const DRAW_ALL = 24;
/** Rows and columns drawn beyond the edge, so a scroll does not show a gap. */
const SPARE = 3;

/** One option or criterion as its heading shows it. */
export interface MatrixHeading {
  id: string;
  name: string;
  /** The line under the name: the rank and total of an option, what a criterion requires and its share. */
  line: string;
  /** An option's rating elsewhere ("Rated High"), which the matrix does not use. */
  rating?: string;
  isRecommended?: boolean;
  /** An option that does not meet a mandatory criterion, marked in place of its rank. */
  isRuledOut?: boolean;
  /** A small mark beside the name, such as the padlock of an enforced criterion. */
  mark?: ReactNode;
  /** The actions of its menu; none draws no menu. */
  actions?: ActionMenuItem[];
}

/** One cell as it is shown. */
export interface MatrixCellView {
  /** The score, the number, the result's key, the words of a cell that is read, or an empty string for none. */
  value: string;
  /** `score`, `number` and `result` are edited in the cell; `text` is read. */
  control: "score" | "number" | "result" | "text";
  isChanged?: boolean;
  /** The lowest and highest score the cell takes, which each criterion can set for itself. */
  scale: AssessmentScale;
  /** Why the value cannot be stored ("Between 1 and 5"); null when it can. */
  problem?: string | null;
  /** A short state in words ("Proposed by AI"). */
  note?: string | null;
  /** Whether a rationale or evidence is recorded. */
  hasDetails?: boolean;
  /** An evaluator's value the reader may not see yet, so the cell cannot be opened. */
  isSealed?: boolean;
}

/** The first and last index drawn on one axis. */
interface Span {
  first: number;
  last: number;
}

/** What of `count` items of `size` pixels is in view at `offset` of a box `length` long. */
function spanInView(count: number, size: number, offset: number, length: number): Span {
  if (count <= DRAW_ALL) return { first: 0, last: count - 1 };
  const first = Math.max(0, Math.floor(offset / size) - SPARE);
  return { first, last: Math.min(count - 1, Math.ceil((offset + length) / size) + SPARE) };
}

const indexes = ({ first, last }: Span) => Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => first + i);
const sameSpan = (a: Span, b: Span) => a.first === b.first && a.last === b.last;

/** The words of a cell that is read, not edited. */
function readText({ value, control }: MatrixCellView): string {
  if (value === "") return "–";
  return control === "result" ? ASSESSMENT_RESULT_LABEL[value as keyof typeof ASSESSMENT_RESULT_LABEL] ?? value : value;
}

/**
 * @param label The table's accessible name.
 * @param criteria / options The headings, in order.
 * @param turned Whether the options are the rows.
 * @param cell One option under one criterion.
 * @param onChange Receives a new value; left out for a matrix that is read.
 * @param onOpenCell Opens a cell's rationale and evidence.
 * @param onOpenOption / onOpenCriterion Opens the option or criterion behind a heading.
 * @param onVisibleOptions Told which options are drawn, so their texts can be read from the server.
 * @param reorder Moves a row: `options` and `criteria` receive the ids in the new order; left out where the order is fixed.
 */
export function AssessmentMatrix({
  label, criteria, options, turned, cell, onChange, onOpenCell, onOpenOption, onOpenCriterion, onVisibleOptions, reorder,
}: {
  label: string;
  criteria: MatrixHeading[];
  options: MatrixHeading[];
  turned: boolean;
  cell: (optionId: string, criterionId: string) => MatrixCellView;
  onChange?: (optionId: string, criterionId: string, value: string) => void;
  onOpenCell?: (optionId: string, criterionId: string) => void;
  onOpenOption?: (optionId: string) => void;
  onOpenCriterion?: (criterionId: string) => void;
  onVisibleOptions?: (first: number, last: number) => void;
  reorder?: { options: (ids: string[]) => void; criteria: (ids: string[]) => void };
}) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ top: 0, left: 0, width: 0, height: 0 });
  /** The cell to focus once it is drawn. */
  const wanted = useRef<{ row: number; column: number } | null>(null);

  const rows = turned ? options : criteria;
  const columns = turned ? criteria : options;
  const isNarrow = view.width > 0 && view.width < ROOMY_PX;
  const roomyName = turned ? OPTION_NAME_PX : NAME_PX;
  const roomyRow = turned ? OPTION_ROW_PX : CRITERION_ROW_PX;
  const nameWidth = isNarrow ? NARROW_NAME_PX : roomyName;
  const rowHeight = isNarrow ? NARROW_ROW_PX : roomyRow;
  const rowSpan = spanInView(rows.length, rowHeight, view.top, view.height);
  const columnSpan = spanInView(columns.length, COLUMN_PX, view.left, Math.max(0, view.width - nameWidth));
  const drawnRows = indexes(rowSpan);
  const drawnColumns = indexes(columnSpan);

  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const measure = () => setView((was) => {
      const next = { top: element.scrollTop, left: element.scrollLeft, width: element.clientWidth, height: element.clientHeight };
      const unchanged = was.width === next.width && was.height === next.height
        && sameSpan(spanInView(rows.length, rowHeight, was.top, was.height), spanInView(rows.length, rowHeight, next.top, next.height))
        && sameSpan(spanInView(columns.length, COLUMN_PX, was.left, was.width), spanInView(columns.length, COLUMN_PX, next.left, next.width));
      return unchanged ? was : next;
    });
    measure();
    let frame = 0;
    // Reported on the next frame, because a new size changes what is drawn in the observed box.
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    });
    observer.observe(element);
    element.addEventListener("scroll", measure, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      element.removeEventListener("scroll", measure);
    };
  }, [rows.length, columns.length, rowHeight]);

  const optionSpan = turned ? rowSpan : columnSpan;
  useEffect(() => {
    if (optionSpan.last >= optionSpan.first) onVisibleOptions?.(optionSpan.first, optionSpan.last);
  }, [optionSpan.first, optionSpan.last, onVisibleOptions]);

  const control = (row: number, column: number) => (
    box.current?.querySelector<HTMLElement>(`[data-cell="${row}:${column}"] :is(input, select, button)`) ?? null
  );
  useEffect(() => {
    if (!wanted.current) return;
    const target = control(wanted.current.row, wanted.current.column);
    if (!target) return;
    wanted.current = null;
    target.focus();
  });

  function move(event: KeyboardEvent, row: number, column: number) {
    const target = event.target as HTMLElement;
    const isField = target.tagName === "INPUT" || target.tagName === "SELECT";
    const arrow = target.tagName === "INPUT" && (event.key === "ArrowDown" || event.key === "ArrowUp");
    if (!isField || (event.key !== "Enter" && !arrow)) return;
    event.preventDefault();
    const next = row + (event.key === "ArrowUp" || event.shiftKey ? -1 : 1);
    if (next < 0 || next >= rows.length) return;
    const there = control(next, column);
    if (there) {
      there.focus();
      return;
    }
    wanted.current = { row: next, column };
    box.current?.scrollTo({ top: Math.max(0, next * rowHeight - view.height / 2) });
  }

  const openRow = turned ? onOpenOption : onOpenCriterion;
  const openColumn = turned ? onOpenCriterion : onOpenOption;
  const place = turned ? reorder?.options : reorder?.criteria;
  const noun = turned ? "option" : "criterion";

  const gap = (width: number) => (width > 0 ? <td aria-hidden="true" className="assessment-matrix__gap" style={{ width }} /> : null);
  const before = columnSpan.first * COLUMN_PX;
  const after = Math.max(0, columns.length - 1 - columnSpan.last) * COLUMN_PX;
  const rowGap = (height: number) => (
    height > 0 ? <tr aria-hidden="true"><td className="assessment-matrix__gap" style={{ height }} colSpan={drawnColumns.length + 3} /></tr> : null
  );

  const table = (
    <div ref={box} className="assessment-matrix-box">
      <table
        className={isNarrow ? "assessment-matrix assessment-matrix--narrow" : "assessment-matrix"} aria-label={label} aria-rowcount={rows.length + 1} aria-colcount={columns.length + 1}
        style={{ width: nameWidth + columns.length * COLUMN_PX }}
      >
        <thead>
          <tr aria-rowindex={1}>
            <th scope="col" className="assessment-matrix__corner" style={{ width: nameWidth }}>{turned ? "Option" : "Criterion"}</th>
            {gap(before)}
            {drawnColumns.map((index) => (
              <th key={columns[index].id} scope="col" aria-colindex={index + 2} style={{ width: COLUMN_PX }}>
                <Heading heading={columns[index]} onOpen={openColumn} />
              </th>
            ))}
            {gap(after)}
          </tr>
        </thead>
        <tbody>
          {rowGap(rowSpan.first * rowHeight)}
          {drawnRows.map((row) => (
            <tr key={rows[row].id} aria-rowindex={row + 2} data-reorder-row="">
              <th scope="row" aria-colindex={1} style={{ height: rowHeight }}>
                <Heading isRow heading={rows[row]} onOpen={openRow} grip={place ? <ReorderGrip id={rows[row].id} /> : undefined} />
              </th>
              {gap(before)}
              {drawnColumns.map((column) => {
                const option = turned ? rows[row] : columns[column];
                const criterion = turned ? columns[column] : rows[row];
                const shown = cell(option.id, criterion.id);
                return (
                  <td
                    key={columns[column].id} data-cell={`${row}:${column}`} aria-colindex={column + 2}
                    className={shown.isChanged ? "assessment-matrix__changed" : undefined} onKeyDown={(event) => move(event, row, column)}
                  >
                    <MatrixCell
                      view={shown} subject={`${option.name} under ${criterion.name}`}
                      onChange={onChange && ((value) => onChange(option.id, criterion.id, value))}
                      onOpen={onOpenCell && (() => onOpenCell(option.id, criterion.id))}
                    />
                  </td>
                );
              })}
              {gap(after)}
            </tr>
          ))}
          {rowGap(Math.max(0, rows.length - 1 - rowSpan.last) * rowHeight)}
        </tbody>
      </table>
    </div>
  );

  if (!place) return table;
  return (
    <RowReorder
      rows={flatRows(drawnRows.map((row) => rows[row].id))} nest={false} enabled noun={noun}
      labelOf={(id) => rows.find((r) => r.id === id)?.name ?? ""}
      onMove={({ id, position }) => {
        const ids = rows.map((r) => r.id).filter((other) => other !== id);
        ids.splice(rowSpan.first + position, 0, id);
        place(ids);
      }}
    >
      {table}
    </RowReorder>
  );
}

/** The name of an option or criterion with its line, its menu and, in a row, its grip. A row has the width for the rating in the
 * line; a column has the height for a line of its own. */
function Heading({ heading, onOpen, grip, isRow = false }: {
  heading: MatrixHeading;
  onOpen?: (id: string) => void;
  grip?: ReactNode;
  isRow?: boolean;
}) {
  const lines = isRow ? [[heading.line, heading.rating].filter(Boolean).join(" · ")] : [heading.line, heading.rating];
  return (
    <div className="assessment-matrix__heading">
      {grip}
      <div className="assessment-matrix__names">
        <span className="assessment-matrix__name">
          {onOpen
            ? <button type="button" className="link-button" onClick={() => onOpen(heading.id)}><CellText lines={2}>{heading.name}</CellText></button>
            : <CellText lines={2}>{heading.name}</CellText>}
          {heading.mark}
        </span>
        {lines.map((line) => line && <CellText key={line} lines={2} className="text-muted assessment-matrix__line">{line}</CellText>)}
        {heading.isRuledOut && <Badge tone="danger">{OPTION_STATE_LABEL.ruled_out}</Badge>}
        {heading.isRecommended && <Badge tone="accent">Recommended</Badge>}
      </div>
      {heading.actions && heading.actions.length > 0 && (
        <ActionMenu size="sm" triggerLabel={`Actions for ${heading.name}`} items={heading.actions} />
      )}
    </div>
  );
}

/** A cell's value, or the field that changes it, and the button that opens its rationale and evidence. */
function MatrixCell({ view, subject, onChange, onOpen }: {
  view: MatrixCellView;
  subject: string;
  onChange?: (value: string) => void;
  onOpen?: () => void;
}) {
  const edits = onChange !== undefined && view.control !== "text";
  return (
    <>
      <div className="assessment-matrix__value">
        {edits && view.control === "score" && (
          <InlineTextInput type="number" ariaLabel={`Score of ${subject}`} placeholder={`${view.scale.min}–${view.scale.max}`} value={view.value} onChange={onChange} />
        )}
        {edits && view.control === "number" && (
          <InlineTextInput type="number" ariaLabel={`Number of ${subject}`} value={view.value} onChange={onChange} />
        )}
        {edits && view.control === "result" && (
          <InlineSelect
            ariaLabel={`Result of ${subject}`} fixedWidth="100%" placeholder="–" value={view.value} onChange={onChange}
            options={labelOptions(ASSESSMENT_RESULT_LABEL)}
          />
        )}
        {!edits && <CellText lines={2} className="assessment-matrix__text">{readText(view)}</CellText>}
        {onOpen && !view.isSealed && (
          <IconAction label={`Details of ${subject}`} help={view.hasDetails ? "A rationale or evidence is recorded." : undefined} onClick={onOpen}>
            {view.hasDetails ? <FileText /> : <NotebookPen />}
          </IconAction>
        )}
      </div>
      {(view.problem ?? view.note) && (
        <CellText className={`assessment-matrix__note${view.problem ? " assessment-matrix__note--problem" : ""}`}>{view.problem ?? view.note ?? ""}</CellText>
      )}
    </>
  );
}
