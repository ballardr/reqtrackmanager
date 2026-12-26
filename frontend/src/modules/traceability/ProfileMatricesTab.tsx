/**
 * Module: modules/traceability/ProfileMatricesTab
 *
 * The Matrices tab of a governance profile: the matrix definitions every project the profile applies to is offered.
 *
 * Responsibilities: create (empty or from a built-in template), edit and delete the profile's matrices. A matrix is
 * generated from a project, so this tab defines and never generates.
 *
 * Dependencies: `profileMatrixApi`, `MatrixFormModal`, `TemplateChooserModal`.
 */
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { CellText } from "../../components/CellText";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { cycleSort } from "../../components/sortState";
import { Spinner } from "../../components/Spinner";
import { SplitButtonTrigger } from "../../components/SplitButtonTrigger";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useAddRequest } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useMutation } from "../../hooks/useMutation";
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows } from "../../utils/sortRows";
import { MatrixFormModal } from "./MatrixFormModal";
import type { Matrix, MatrixOptions, MatrixValues } from "./ruleTypes";
import { TemplateChooserModal } from "./TemplateChooserModal";
import { matrixTemplates } from "./templates";
import { profileMatrixApi } from "./traceabilityApi";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, useProfileKindExport } from "./policyExport";

type Dialog =
  | { kind: "create"; draft?: MatrixValues }
  | { kind: "template" }
  | { kind: "edit"; matrix: Matrix }
  | { kind: "delete"; matrix: Matrix };

const SORT_KEYS = ["name", "description"] as const;

/**
 * @param orgId The organisation.
 * @param profileId The profile.
 */
export function ProfileMatricesTab({ orgId, profileId }: { orgId: string; profileId: string }) {
  const exportItems = useProfileKindExport(orgId, profileId, [POLICY_KIND.matrices], "matrices");
  const run = useMutation();
  const { showToast } = useToast();
  const [matrices, setMatrices] = useState<Matrix[] | null>(null);
  const [options, setOptions] = useState<MatrixOptions | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const addRequest = useAddRequest();
  const [dialog, setDialog] = useState<Dialog | null>(addRequest === "matrix" ? { kind: "create" } : null);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [search, setSearch] = useUrlText("matrix_search");

  const load = useCallback(async () => {
    try {
      const [loaded, offered] = await Promise.all([profileMatrixApi.list(orgId, profileId), profileMatrixApi.options(orgId)]);
      setMatrices(loaded);
      setOptions(offered);
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The profile's matrices could not be loaded."));
    }
  }, [orgId, profileId]);
  useLoadOnChange(load, [orgId, profileId]);

  async function save(values: MatrixValues) {
    if (dialog?.kind === "edit") await profileMatrixApi.update(orgId, profileId, dialog.matrix.id, values);
    else await profileMatrixApi.create(orgId, profileId, values);
    showToast(dialog?.kind === "edit" ? "Matrix saved." : "Matrix created.");
    await load();
  }

  async function remove(matrix: Matrix) {
    setDialog(null);
    if (await run(() => profileMatrixApi.remove(orgId, profileId, matrix.id), { success: "Matrix deleted.", failure: "Could not delete the matrix." })) {
      await load();
    }
  }

  if (failure && !matrices) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!matrices || !options) return <Spinner />;

  const columns: DirectoryColumn<Matrix>[] = [
    {
      key: "name", label: "Matrix", sortable: true, minWidth: "10rem",
      render: (matrix) => (
        <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", minWidth: 0 }}>
          <CellText lines={2}>{matrix.name}</CellText>
          {matrix.problems.length > 0 && <Badge tone="warning">Unavailable</Badge>}
        </span>
      ),
    },
    { key: "description", label: "Description", sortable: true, render: (matrix) => <CellText lines={2}>{matrix.description || "—"}</CellText> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (matrix) => (
        <ActionMenu
          triggerLabel={`Actions for ${matrix.name}`}
          items={[
            { label: "Edit matrix", onSelect: () => setDialog({ kind: "edit", matrix }) },
            { label: "Delete matrix", danger: true, onSelect: () => setDialog({ kind: "delete", matrix }) },
          ]}
        />
      ),
    },
  ];

  return (
    <div className="stack">
      <HeadingToolbar>
        <SplitButtonTrigger
          icon={<Plus size={16} aria-hidden="true" />} label="New matrix" onDefaultAction={() => setDialog({ kind: "create" })}
          menuTitle="Add a matrix" moreOptionsLabel="More ways to add a matrix"
          alternatives={[{ label: "New matrix from template", onSelect: () => setDialog({ kind: "template" }) }]}
        />
        <ListMenuItems items={exportItems} />
      </HeadingToolbar>
      <FilteredRows
        sectionKey="traceability.profileMatrices" rows={matrices} noun="matrices" search={search} onSearch={setSearch}
        searchPlaceholder="Search by name or description" searchText={(matrix) => [matrix.name, matrix.description]}
      >
        {(matching) => (
          <DirectoryTable
            ariaLabel="Profile matrices" columns={columns} rowKey={(m) => m.id}
            rows={sortRows(matching, sort, { name: (m) => m.name, description: (m) => m.description || null })}
            sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof SORT_KEYS)[number]))}
            emptyState={<p className="text-muted">This profile holds no matrix.</p>}
          />
        )}
      </FilteredRows>
      {(dialog?.kind === "create" || dialog?.kind === "edit") && (
        <MatrixFormModal
          options={options} title={dialog.kind === "edit" ? "Edit matrix" : "New matrix"}
          initial={dialog.kind === "edit" ? dialog.matrix : dialog.draft} editing={dialog.kind === "edit"}
          onSave={save} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "template" && (
        <TemplateChooserModal
          title="New matrix from template" templates={matrixTemplates(options)}
          onChoose={(draft) => setDialog({ kind: "create", draft })} onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "delete" && (
        <ConfirmDialog
          title={`Delete "${dialog.matrix.name}"?`} message="The definition is removed from every project the profile applies to."
          confirmLabel="Delete" onConfirm={() => void remove(dialog.matrix)} onCancel={() => setDialog(null)}
        />
      )}
    </div>
  );
}
