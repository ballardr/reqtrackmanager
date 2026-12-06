/**
 * Module: modules/traceability/MatrixViewer
 *
 * One matrix on screen, saved or not: its layout, the filters of its first column, the generated rows a page at a time
 * and the files of the same question.
 *
 * Responsibilities:
 * - Generate the matrix for the chosen layout, gap filter, project scope and first-column list filters.
 * - Download it in each format the server writes, with the same choices.
 *
 * Design decisions:
 * - The choices live in the address, so a matrix comes back as it was left after a visit to a record.
 * - The filter panel is on top because a matrix needs the page's width.
 * - Generating and downloading read every link, which takes seconds on a large project: each shows an indicator, the
 *   previous rows stay dimmed while the next are generated, and only the answer to the latest choice is drawn.
 *
 * Dependencies: `matrixApi`, `MatrixResult`, `TagFilterField`, `useProjectScope`.
 */
import { useRef, useState } from "react";

import { REPORT_FORMAT } from "../../api/reportFormats";
import type { ReportFileKind } from "../../api/reports";
import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { FilterCheckbox } from "../../components/FilterPanel";
import { FilteredList, type ActiveFilter } from "../../components/FilteredList";
import { FilterSelect } from "../../components/FilterSelect";
import { ProjectScopeFilter } from "../../components/ProjectScopeFilter";
import { Spinner } from "../../components/Spinner";
import { TagFilterField } from "../../components/TagFilterField";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectScope } from "../../hooks/useProjectScope";
import { useRecordFilterChips } from "../../hooks/useRecordFilterChips";
import { useTagFilter } from "../../hooks/useTagFilter";
import { useUrlChoice, useUrlFlag } from "../../hooks/useUrlFilter";
import { downloadBlob } from "../../utils/download";
import { labelOptions } from "../../utils/labelOptions";
import { addSharedListFilters } from "../../utils/listFilterParams";
import { MATRIX_HELP } from "./help";
import { ChainTable, GridTable } from "./MatrixResult";
import { MATRIX_LAYOUT_LABEL, type MatrixLayout, type MatrixView } from "./ruleTypes";
import { matrixApi, type MatrixTarget } from "./traceabilityApi";

const PAGE = 100;
/** The most rows a screen page may ask for (the server's limit). */
const MAX_ROWS = 500;

const FORMATS: readonly ReportFileKind[] = ["csv", "pdf", "docx", "odt", "html", "xlsx", "ods"];

const filename = (name: string, format: ReportFileKind) => `${name.replace(/[^\w -]+/g, "").trim() || "traceability-matrix"}.${format}`;

/**
 * @param projectId The project the matrix is generated in.
 * @param target The saved matrix or the definition.
 * @param name The matrix's name, used for downloaded files.
 * @param rowType The record type of the first column, which the list filters narrow.
 * @param gridAvailable Whether the matrix has one further column, so it can be a grid.
 */
export function MatrixViewer({
  projectId, target, name, rowType, gridAvailable,
}: { projectId: string; target: MatrixTarget; name: string; rowType: string; gridAvailable: boolean }) {
  const { showToast } = useToast();
  const [layoutParam, setLayout] = useUrlChoice("layout", ["chain", "grid"] as const);
  const layout: MatrixLayout = gridAvailable && layoutParam === "grid" ? "grid" : "chain";
  const [gapsOnly, setGapsOnly] = useUrlFlag("gaps");
  const tagFilter = useTagFilter();
  const projectScope = useProjectScope(projectId);
  const recordChips = useRecordFilterChips(tagFilter, projectScope);
  const [limit, setLimit] = useState(PAGE);
  const [view, setView] = useState<MatrixView | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [generating, setGenerating] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const latestRequest = useRef(0);

  const filters = addSharedListFilters(new URLSearchParams(), tagFilter, projectScope).toString();
  const query = { layout, gapsOnly, filters };
  const targetKey = JSON.stringify(target);

  useLoadOnChange(async () => {
    // A large matrix takes seconds, so an answer to an earlier choice can arrive after a later one: only the latest counts.
    const request = (latestRequest.current += 1);
    setGenerating(true);
    try {
      const generated = await matrixApi.view(projectId, target, { ...query, limit });
      if (request !== latestRequest.current) return;
      setView(generated);
      setFailure(null);
    } catch (err) {
      if (request !== latestRequest.current) return;
      setView(null);
      setFailure(toErrorMessage(err, "The matrix could not be generated."));
    }
    setGenerating(false);
  }, [projectId, targetKey, layout, gapsOnly, filters, limit]);

  async function download(format: ReportFileKind) {
    setDownloading(true);
    try {
      downloadBlob(await matrixApi.export(projectId, target, query, format), filename(name, format));
      showToast(`Matrix downloaded as ${REPORT_FORMAT[format].label}.`);
    } catch (err) {
      showToast(toErrorMessage(err, "The matrix could not be downloaded."), "error");
    } finally {
      setDownloading(false);
    }
  }

  const items: ActionMenuItem[] = FORMATS.map((format) => ({
    key: format, label: REPORT_FORMAT[format].label, title: REPORT_FORMAT[format].title, group: "Download",
    onSelect: () => void download(format), disabled: downloading,
  }));
  const filterChips: ActiveFilter[] = [
    ...(layout === "grid" ? [{ key: "layout", label: `Layout: ${MATRIX_LAYOUT_LABEL.grid}`, onRemove: () => setLayout("") }] : []),
    ...(gapsOnly ? [{ key: "gaps", label: "Gaps only", onRemove: () => setGapsOnly(false) }] : []),
    ...recordChips,
  ];
  function clearFilters() {
    setLayout("");
    setGapsOnly(false);
    tagFilter.setTags([]);
    tagFilter.setComponents([]);
    tagFilter.setCategories([]);
    tagFilter.setReferenceSystems([]);
    tagFilter.setReferenceKey("");
    tagFilter.setRecordFilters([]);
    projectScope.setScope("this");
  }
  const total = view?.total_rows ?? 0;
  const shown = view?.rows.length ?? 0;

  return (
    <div className="stack">
      <FilteredList
        sectionKey="traceability.matrix" activeFilters={filterChips} onClearFilters={clearFilters}
        toolbar={<ActionMenu triggerLabel="Matrix actions" items={items} />}
        filters={(
          <>
            {gridAvailable && (
              <FilterSelect
                label="Layout" help={MATRIX_HELP.layout} value={layout} options={labelOptions(MATRIX_LAYOUT_LABEL)}
                onChange={(next) => setLayout(next === "grid" ? "grid" : "chain")}
              />
            )}
            <FilterCheckbox label="Gaps only" help={MATRIX_HELP.gapsOnly} checked={gapsOnly} onChange={setGapsOnly} />
            <ProjectScopeFilter scope={projectScope} />
            <TagFilterField projectId={projectId} artefactType={rowType} filter={tagFilter} />
          </>
        )}
      >
      {failure && <p role="alert">{failure}</p>}
      {generating && !failure && <Spinner label="Generating the matrix…" />}
      {downloading && <Spinner label="Preparing the download…" />}
      <div className="stack" aria-busy={generating} style={generating && view ? { opacity: 0.55 } : undefined}>
      {view?.layout === "chain" && (
        <>
          <p className="text-muted" style={{ margin: 0 }}>
            {`${view.first_column_records} first-column records, ${view.total_rows} rows, ${view.gap_rows} with a gap.`}
          </p>
          <ChainTable view={view} projectId={projectId} />
        </>
      )}
      {view?.layout === "grid" && (
        <>
          <p className="text-muted" style={{ margin: 0 }}>{`${view.total_rows} rows by ${view.total_columns} columns.`}</p>
          {view.unreadable_types.length > 0 && (
            <p className="text-muted" style={{ margin: 0 }}>{`Not shown, for lack of permission: ${view.unreadable_types.join(", ")}.`}</p>
          )}
          <GridTable view={view} projectId={projectId} />
        </>
      )}
      </div>
      {view && shown < total && limit < MAX_ROWS && (
        <button type="button" className="btn" style={{ alignSelf: "center" }} onClick={() => setLimit((current) => Math.min(MAX_ROWS, current + PAGE))}>
          Show more ({shown}/{total})
        </button>
      )}
      {view && shown < total && limit >= MAX_ROWS && (
        <p className="text-muted">{`The first ${shown} of ${total} rows are shown. Download a file for the whole matrix.`}</p>
      )}
      </FilteredList>
    </div>
  );
}
