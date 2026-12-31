/**
 * Module: modules/traceability/MatricesTab
 *
 * The Matrices tab of the Traceability page: the matrices in effect for the project (built in, from profiles, the
 * project's own or an ancestor's), one of them or an unsaved one generated on screen, and their management.
 *
 * Responsibilities:
 * - Where the organisation does not allow the project its own matrices, say so, offer no new matrix and let the
 *   project's own, marked as not in effect, only be deleted.
 * - List the matrices, each with how far its first column reaches; open one (`?matrix=`), or generate a definition without saving it.
 * - Create (empty or from a built-in template), edit and delete the project's own; hide an optional one and show hidden
 *   ones again.
 *
 * Design decisions: an unsaved matrix is held only on the page, since it is a question and not a record. A person who may
 * not manage matrices can still generate any of them and an unsaved one, empty or from a template. The reach of the
 * matrices is computed from every link of the project, so it is read apart from the list, which is usable without it.
 *
 * Dependencies: `matrixApi`, `useCoveragePart`, `MatrixViewer`, `MatrixFormModal`, `TemplateChooserModal`.
 */
import { Plus } from "lucide-react";
import { useCallback, useMemo, useState, type ReactNode } from "react";

import { ActionMenu, type ActionMenuItem } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { ListMenuItems } from "../../components/ListActions";
import { LoadFailed } from "../../components/LoadFailed";
import { ProjectDefinitionNotice } from "../../components/ProjectDefinitionNotice";
import { RestoreOrgDefaultsButton } from "../../components/RestoreOrgDefaultsButton";
import { cycleSort } from "../../components/sortState";
import { Spinner } from "../../components/Spinner";
import { SplitButtonTrigger } from "../../components/SplitButtonTrigger";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useProjectDefinition } from "../../hooks/useProjectDefinition";
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { valueOptions } from "../../utils/valueOptions";
import { withCountingHelp } from "./countingHelp";
import { CountingNotice } from "./CountingNotice";
import { POLICY_KIND, usePolicyKindExport } from "./policyExport";
import { MatrixFormModal } from "./MatrixFormModal";
import { MatrixViewer } from "./MatrixViewer";
import {
  sourceText,
  type EffectiveMatrix,
  type MatrixCoverage,
  type MatrixDefinition,
  type MatrixOptions,
  type MatrixValues,
  type ProjectMatrices,
} from "./ruleTypes";
import { TemplateChooserModal } from "./TemplateChooserModal";
import { matrixTemplates } from "./templates";
import { matrixApi } from "./traceabilityApi";
import { useCoveragePart } from "./useCoveragePart";

type Dialog =
  | { kind: "create"; from?: Partial<MatrixValues> }
  | { kind: "adhoc"; from?: Partial<MatrixValues> }
  | { kind: "template"; adHoc: boolean }
  | { kind: "edit"; matrix: EffectiveMatrix }
  | { kind: "delete"; matrix: EffectiveMatrix }
  | { kind: "hide"; matrix: EffectiveMatrix };

const SORT_KEYS = ["name", "description", "source", "total", "reach"] as const;

const TOTAL_HELP = "How many records the first column of the matrix holds.";
const REACH_HELP = "For each further column of the matrix, how many of the first column's records have at least one record there.";

const reachText = (figures: MatrixCoverage) =>
  figures.columns
    .map((column) => {
      const share = column.percent_reached === null ? "—" : `${column.percent_reached}%`;
      return `${column.label}: ${column.reached} of ${figures.total} (${share})${column.inherited ? `, ${column.inherited} inherited` : ""}`;
    })
    .join("; ");

/** @param projectId The project. */
export function MatricesTab({ projectId }: { projectId: string }) {
  const exportItems = usePolicyKindExport("project", projectId, [POLICY_KIND.matrices], "matrices");
  const run = useMutation();
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectMatrices | null>(null);
  const [options, setOptions] = useState<MatrixOptions | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [adHoc, setAdHoc] = useState<MatrixDefinition | null>(null);
  const [openId, setOpenId] = useUrlText("matrix");
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("matrix_search");
  const [source, setSource] = useUrlText("matrix_source");
  const definition = useProjectDefinition(projectId, "traceability_matrix");
  const coverage = useCoveragePart(projectId, "matrices");

  const load = useCallback(async () => {
    try {
      const [matrices, offered] = await Promise.all([matrixApi.list(projectId), matrixApi.options(projectId)]);
      setData(matrices);
      setOptions(offered);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The matrices could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);
  const canManage = data?.can_manage === true;
  const menuItems = useMemo<ActionMenuItem[]>(() => [
    { label: "Generate an unsaved matrix", onSelect: () => setDialog({ kind: "adhoc" }) },
    { label: "Generate from a template", onSelect: () => setDialog({ kind: "template", adHoc: true }) },
    ...(canManage ? exportItems : []),
  ], [canManage, exportItems]);

  const mayAdd = canManage && definition.allowed;
  const rowMenu = (matrix: EffectiveMatrix): ActionMenuItem[] => [
    ...(matrix.can_edit ? [{ label: "Edit matrix", onSelect: () => setDialog({ kind: "edit", matrix }) }] : []),
    ...(mayAdd ? [{ label: "Copy as a new matrix", onSelect: () => setDialog({ kind: "create", from: { definition: matrix.definition } }) }] : []),
    ...(matrix.can_edit || (matrix.in_effect === false && canManage)
      ? [{ label: "Delete matrix", danger: true, onSelect: () => setDialog({ kind: "delete", matrix }) }]
      : []),
    ...(matrix.can_hide ? [{ label: "Hide in this project", onSelect: () => setDialog({ kind: "hide", matrix }) }] : []),
  ];

  const visible = (data?.matrices ?? []).filter((matrix) => !matrix.hidden);
  /** The matrix's figures; `undefined` while they are read, `null` where it has none. */
  const figuresOf = (matrix: EffectiveMatrix): MatrixCoverage | null | undefined => {
    if (matrix.problems.length > 0 || matrix.in_effect === false) return null;
    if (!coverage.answer) return coverage.failure ? null : undefined;
    const found = coverage.answer.matrices.find((one) => one.matrix_id === matrix.id);
    return found && found.problems.length === 0 ? found : null;
  };
  const figure = (matrix: EffectiveMatrix, show: (figures: MatrixCoverage) => ReactNode) => {
    const figures = figuresOf(matrix);
    if (figures === undefined) return <span className="text-muted">Measuring…</span>;
    return figures === null ? "—" : show(figures);
  };
  const values: Record<string, (matrix: EffectiveMatrix) => SortValue> = {
    name: (matrix) => matrix.name,
    description: (matrix) => matrix.description || null,
    source: (matrix) => sourceText(matrix.source, matrix.source_name),
    total: (matrix) => figuresOf(matrix)?.total ?? null,
    reach: (matrix) => figuresOf(matrix)?.columns[0]?.percent_reached ?? null,
  };
  const columns: DirectoryColumn<EffectiveMatrix>[] = [
    {
      key: "name", label: "Matrix", sortable: true, minWidth: "10rem",
      render: (matrix) => (
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
          <CellText lines={2}>{matrix.name}</CellText>
          {matrix.problems.length > 0 && <Badge tone="warning">Unavailable</Badge>}
          {matrix.in_effect === false && <Badge tone="warning">Not in effect</Badge>}
        </span>
      ),
    },
    { key: "description", label: "Description", sortable: true, optional: true, render: (matrix) => <CellText lines={2}>{matrix.description || "—"}</CellText> },
    { key: "source", label: "Source", sortable: true, optional: true, render: (matrix) => <CellText lines={2}>{sourceText(matrix.source, matrix.source_name)}</CellText> },
    {
      key: "total", label: "First-column records", sortable: true, optional: true, help: TOTAL_HELP,
      render: (matrix) => figure(matrix, (figures) => figures.total),
    },
    {
      key: "reach", label: "Reach", sortable: true, optional: true, minWidth: "10rem",
      help: withCountingHelp(REACH_HELP, coverage.answer?.cross_project_counting),
      render: (matrix) => figure(matrix, (figures) => <CellText lines={3}>{reachText(figures)}</CellText>),
    },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (matrix) => {
        const items = rowMenu(matrix);
        return items.length > 0 ? <ActionMenu triggerLabel={`Actions for ${matrix.name}`} items={items} /> : null;
      },
    },
  ];

  const shown = useOptionalColumns("traceability_matrices", columns, { empty: visible.length === 0 });

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data || !options) return <Spinner />;

  const open = data.matrices.find((matrix) => matrix.id === openId && !matrix.hidden && matrix.in_effect !== false);

  async function save(values: MatrixValues) {
    if (dialog?.kind === "edit") {
      await matrixApi.update(projectId, dialog.matrix.id, values);
      showToast("Matrix saved.");
    } else {
      const created = await matrixApi.create(projectId, values);
      showToast("Matrix created.");
      setAdHoc(null);
      setOpenId(created.id);
    }
    coverage.reload();
    await load();
    await definition.reload();
  }

  async function generate(values: MatrixValues) {
    setOpenId("");
    setAdHoc(values.definition);
  }

  async function remove(matrix: EffectiveMatrix, hide: boolean) {
    setDialog(null);
    const ok = await run(
      () => (hide ? matrixApi.hide(projectId, matrix.id) : matrixApi.remove(projectId, matrix.id)),
      hide
        ? { success: "Matrix hidden in this project.", failure: "Could not hide the matrix." }
        : { success: "Matrix deleted.", failure: "Could not delete the matrix." },
    );
    if (ok) {
      if (openId === matrix.id) setOpenId("");
      await load();
      await definition.reload();
    }
  }

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      <CountingNotice leftOut={coverage.answer?.links_left_out} />
      {coverage.failure && <LoadFailed message={coverage.failure} onRetry={coverage.reload} />}
      {!coverage.answer && !coverage.failure && visible.length > 0 && (
        <span role="status" className="sr-only">Measuring the matrices. A large project can take a minute or more.</span>
      )}
      <section aria-label="Matrices">
        <FilteredRows
          toolbar={(
            <>
              <RestoreOrgDefaultsButton
                noun="matrices"
                hidden={data.can_manage ? data.matrices.filter((m) => m.hidden).map((m) => ({ id: m.id, name: m.name })) : []}
                onRestore={async (ids) => {
                  await matrixApi.restore(projectId, ids);
                  showToast("Matrices shown again.");
                  coverage.reload();
                  await load();
                }}
              />
              {mayAdd && (
                <SplitButtonTrigger
                  icon={<Plus size={16} aria-hidden="true" />} label="New matrix" onDefaultAction={() => setDialog({ kind: "create" })}
                  menuTitle="Add a matrix" moreOptionsLabel="More ways to add a matrix"
                  alternatives={[{ label: "New matrix from template", onSelect: () => setDialog({ kind: "template", adHoc: false }) }]}
                />
              )}
              <ListMenuItems items={menuItems} />
              {shown.chooser}
            </>
          )}
          sectionKey="traceability.projectMatrices" rows={visible} noun="matrices" search={search} onSearch={setSearch}
          searchPlaceholder="Search by name or description" searchText={(matrix) => [matrix.name, matrix.description]}
          choices={[{
            key: "source", label: "Source", allLabel: "All sources", value: source, onChange: setSource,
            options: valueOptions(visible.map((matrix) => sourceText(matrix.source, matrix.source_name))),
            of: (matrix) => sourceText(matrix.source, matrix.source_name),
          }]}
        >
          {(matching) => (
            <DirectoryTable
              ariaLabel="Traceability matrices" columns={shown.columns} rows={sortRows(matching, sort, values)} rowKey={(m) => m.id}
              sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof SORT_KEYS)[number]))}
              onRowClick={(matrix) => { if (matrix.in_effect !== false) { setAdHoc(null); setOpenId(matrix.id); } }}
              emptyState={<p className="text-muted">No matrix is available for this project.</p>}
            />
          )}
        </FilteredRows>
      </section>
      {open && open.problems.length > 0 && <p role="alert">{open.problems.join(" ")}</p>}
      {open && open.problems.length === 0 && (
        <section className="stack card" aria-label={open.name}>
          <h2 style={{ margin: 0 }}>{open.name}</h2>
          <MatrixViewer
            key={open.id} projectId={projectId} target={{ id: open.id }} name={open.name}
            rowType={open.definition.rows.artefact_type} gridAvailable={open.grid_available}
          />
        </section>
      )}
      {!open && adHoc && (
        <section className="stack card" aria-label="Unsaved matrix">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <h2 style={{ margin: 0 }}>Unsaved matrix</h2>
            {mayAdd && (
              <button type="button" className="btn" onClick={() => setDialog({ kind: "create", from: { definition: adHoc } })}>Save as a matrix</button>
            )}
          </div>
          <MatrixViewer
            key={JSON.stringify(adHoc)} projectId={projectId} target={{ definition: adHoc }} name="Traceability matrix"
            rowType={adHoc.rows.artefact_type} gridAvailable={adHoc.levels.length === 1}
          />
        </section>
      )}
      {(dialog?.kind === "create" || dialog?.kind === "edit") && (
        <MatrixFormModal
          options={options} title={dialog.kind === "edit" ? "Edit matrix" : "New matrix"}
          initial={dialog.kind === "edit" ? dialog.matrix : dialog.from} editing={dialog.kind === "edit"}
          onSave={save} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "adhoc" && (
        <MatrixFormModal
          adHoc options={options} title="Unsaved matrix" initial={dialog.from ?? (adHoc ? { definition: adHoc } : undefined)}
          onSave={generate} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "template" && (
        <TemplateChooserModal
          title={dialog.adHoc ? "Unsaved matrix from template" : "New matrix from template"} templates={matrixTemplates(options)}
          onChoose={(from) => setDialog({ kind: dialog.adHoc ? "adhoc" : "create", from })} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={`Delete "${dialog.matrix.name}"?`} message="The saved definition is removed. Records and links are not changed."
          confirmLabel="Delete" onConfirm={() => void remove(dialog.matrix, false)} onCancel={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "hide" && (
        <ConfirmDialog
          title={`Hide "${dialog.matrix.name}" in this project?`}
          message="The matrix is no longer listed here. Other projects are unaffected, and it can be shown again."
          confirmLabel="Hide" onConfirm={() => void remove(dialog.matrix, true)} onCancel={() => setDialog(null)}
        />
      )}
    </div>
  );
}
