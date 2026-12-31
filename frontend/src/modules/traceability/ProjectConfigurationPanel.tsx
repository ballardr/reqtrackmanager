/**
 * Module: modules/traceability/ProjectConfigurationPanel
 *
 * The "Configuration requirements" section of Project Administration: how each requirement stands now, the requirements in
 * force with where each comes from, and whether the project holds its own or follows its parent project.
 *
 * Responsibilities:
 * - For a person who may manage the project's governance, show how each requirement stands (met, not met, module not
 *   enabled) with what is missing, naming records by code.
 * - Show the requirements in force with their sources (a governance profile, this project or the parent project) and what
 *   each does (report only, apply once, apply and lock).
 * - For a person who may manage the project's governance, offer Apply now, which writes the requirements that apply a value
 *   again, including a value the project has changed.
 * - For a person who may manage the project's governance, edit the project's own rows (`ConfigurationSettingsFields`), or
 *   return to the parent project's rows. Read-only for everyone else.
 *
 * Dependencies: `projectGovernanceApi`, `ConfigurationSettingsFields`, `useProjectDefinition`.
 */
import { useCallback, useState } from "react";

import { ActionMenu } from "../../components/ActionMenu";
import { DEFAULT_LIST_CAP } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { OverridePill } from "../../components/OverridePill";
import { ProjectDefinitionNotice } from "../../components/ProjectDefinitionNotice";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useProjectDefinition } from "../../hooks/useProjectDefinition";
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { projectGovernanceApi } from "./api";
import { ConfigurationSettingsFields } from "./ConfigurationSettingsFields";
import { applySummary, requirementName, requirementValueText, sameConfiguration, sourceLabel } from "./policyText";
import {
  CONFIGURATION_LEVEL_LABEL, CONFIGURATION_STATE_LABEL, enforcementLabel, type ConfigurationRequirement, type ConfigurationResult,
  type ConfigurationSourcedRow, type ProjectConfiguration,
} from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, usePolicyKindExport } from "./policyExport";

/**
 * @param projectId The project whose configuration requirements are shown.
 */
export function ProjectConfigurationPanel({ projectId }: { projectId: string }) {
  const exportItems = usePolicyKindExport("project", projectId, [POLICY_KIND.configuration], "configuration requirements");
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectConfiguration | null>(null);
  const [draft, setDraft] = useState<ConfigurationRequirement[]>([]);
  const [failure, setFailure] = useState<string | null>(null);
  const [confirmApply, setConfirmApply] = useState(false);
  const definition = useProjectDefinition(projectId, "configuration_requirements");

  const adopt = useCallback((loaded: ProjectConfiguration) => {
    setData(loaded);
    setDraft(loaded.own ?? []);
  }, []);

  const load = useCallback(async () => {
    try {
      adopt(await projectGovernanceApi.configuration(projectId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The configuration requirements could not be loaded."));
    }
  }, [projectId, adopt]);
  useLoadOnChange(load, [projectId]);

  async function save() {
    adopt(await projectGovernanceApi.setConfiguration(projectId, draft));
    await definition.reload();
  }

  async function followParent() {
    try {
      adopt(await projectGovernanceApi.setConfiguration(projectId, null));
      showToast("The project now follows the configuration requirements it inherits.");
      await definition.reload();
    } catch (err) {
      showToast(toErrorMessage(err, "The configuration requirements could not be changed."), "error");
    }
  }

  async function applyNow() {
    setConfirmApply(false);
    try {
      const applied = await projectGovernanceApi.applyConfiguration(projectId);
      showToast(applySummary(applied));
      await load();
    } catch (err) {
      showToast(toErrorMessage(err, "The configuration requirements could not be applied."), "error");
    }
  }

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      {data.can_manage && <HeadingToolbar><ListMenuItems items={exportItems} /></HeadingToolbar>}
      {data.can_manage && (
        <StatusNow results={data.results} onApply={() => setConfirmApply(true)} />
      )}
      <RequirementsInForce data={data} />
      {data.can_manage && (definition.allowed || data.own !== null) && (
        <HeadedSection
          title="Project requirements"
          titleExtra={(
            <OverridePill
              custom={data.own !== null} onReset={() => void followParent()} resetLabel="Use inherited value"
              defaultLabel={data.inherited_from ? `Inherited from ${data.inherited_from}` : "No requirement set by this project"}
            />
          )}
        >
          {definition.allowed ? (
            <SettingsForm dirty={!sameConfiguration(draft, data.own ?? [])} onSave={save} successMessage="Configuration requirements saved.">
              <ConfigurationSettingsFields
                rows={draft} onChange={setDraft} modules={data.modules} checks={data.checks} settings={data.settings} types={data.types}
                demands={data.rule_demands} nested
              />
            </SettingsForm>
          ) : (
            <p style={{ margin: 0 }}>This project's own configuration requirements are kept and are not in effect.</p>
          )}
        </HeadedSection>
      )}
      {confirmApply && (
        <ConfirmDialog
          title="Apply configuration requirements" confirmLabel="Apply now" onConfirm={() => void applyNow()} onCancel={() => setConfirmApply(false)}
          message="Every requirement in force that turns a module on, adds a type name or sets a value is applied to this project again, replacing a value the project has changed since it was applied."
        />
      )}
    </div>
  );
}

/**
 * How each requirement stands now, with what is missing.
 *
 * @param results One result per requirement in force.
 * @param onApply Opens the Apply now confirmation; the menu is drawn only where a requirement writes a value.
 */
function StatusNow({ results, onApply }: { results: ConfigurationResult[]; onApply: () => void }) {
  const keys = ["status_name", "status_level", "status_action", "status_value", "status_state", "status_missing"] as const;
  const [sort, setSort] = useUrlSort(keys);
  const [search, setSearch] = useUrlText("status_search");
  const missing = (row: ConfigurationResult) => row.failures.map((f) => (f.code ? `${f.code}: ${f.message}` : f.message)).join(" ");
  const values: Record<string, (row: ConfigurationResult) => SortValue> = {
    status_name: (row) => row.name,
    status_level: (row) => row.level === "required" ? 2 : row.level === "warning" ? 1 : 0,
    status_action: (row) => row.kind === "check" ? "" : enforcementLabel(row.kind, row.enforcement),
    status_value: (row) => row.required,
    status_state: (row) => CONFIGURATION_STATE_LABEL[row.state],
    status_missing: (row) => missing(row),
  };
  const columns: DirectoryColumn<ConfigurationResult>[] = [
    { key: "status_name", label: "Requirement", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.name}</CellText> },
    { key: "status_level", label: "Level", sortable: true, render: (row) => CONFIGURATION_LEVEL_LABEL[row.level] },
    {
      key: "status_action", label: "Action", sortable: true, optional: true,
      render: (row) => row.kind === "check" ? "" : enforcementLabel(row.kind, row.enforcement),
    },
    {
      key: "status_value", label: "Required value", sortable: true, optional: true,
      render: (row) => <CellText lines={2}>{row.required}</CellText>,
    },
    { key: "status_state", label: "State", sortable: true, render: (row) => CONFIGURATION_STATE_LABEL[row.state] },
    { key: "status_missing", label: "Missing", sortable: true, render: (row) => <CellText lines={3}>{missing(row)}</CellText> },
  ];
  const shown = useOptionalColumns("configuration_status", columns, { empty: results.length === 0, size: "sm" });
  const writes = results.some((r) => r.enforcement !== "check");
  return (
    <HeadedSection
      title="Status now"
      actions={(
        <>
          {shown.chooser}
          {writes && <ActionMenu size="sm" triggerLabel="Status actions" items={[{ label: "Apply now", onSelect: onApply }]} />}
        </>
      )}
    >
    <FilteredRows
      sectionKey="traceability.configurationStatus" rows={results} noun="requirements" search={search} onSearch={setSearch}
      searchPlaceholder="Search by requirement" searchText={(row) => [row.name, row.required]} searchAbove={DEFAULT_LIST_CAP}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Configuration requirement status" columns={shown.columns} rows={sortRows(matching, sort, values)}
          rowKey={(row) => `${row.kind}/${row.key}/${row.sub_component ?? ""}`}
          sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key as (typeof keys)[number]))}
          emptyState={<p className="text-muted">No requirement is set for this project.</p>}
        />
      )}
    </FilteredRows>
    </HeadedSection>
  );
}

/**
 * The requirements in force, each with where it comes from.
 *
 * @param data The project's configuration.
 */
function RequirementsInForce({ data }: { data: ProjectConfiguration }) {
  const keys = ["requirement_name", "requirement_level", "requirement_action", "requirement_value", "requirement_source"] as const;
  const [sort, setSort] = useUrlSort(keys);
  const [search, setSearch] = useUrlText("requirement_search");
  const name = (row: ConfigurationSourcedRow) => requirementName(row.requirement, data.modules, data.checks, data.settings, data.types);
  const action = (row: ConfigurationSourcedRow) => row.requirement.kind === "check" ? "" : enforcementLabel(row.requirement.kind, row.requirement.enforcement);
  const value = (row: ConfigurationSourcedRow) => requirementValueText(row.requirement, data.settings);
  const values: Record<string, (row: ConfigurationSourcedRow) => SortValue> = {
    requirement_name: (row) => name(row),
    requirement_level: (row) => row.requirement.level === "required" ? 2 : row.requirement.level === "warning" ? 1 : 0,
    requirement_action: (row) => action(row),
    requirement_value: (row) => value(row),
    requirement_source: (row) => sourceLabel(row.source),
  };
  const columns: DirectoryColumn<ConfigurationSourcedRow>[] = [
    { key: "requirement_name", label: "Requirement", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{name(row)}</CellText> },
    { key: "requirement_level", label: "Level", sortable: true, render: (row) => CONFIGURATION_LEVEL_LABEL[row.requirement.level] },
    { key: "requirement_action", label: "Action", sortable: true, optional: true, defaultHidden: true, render: (row) => action(row) },
    { key: "requirement_value", label: "Required value", sortable: true, optional: true, render: (row) => <CellText lines={2}>{value(row)}</CellText> },
    { key: "requirement_source", label: "Source", sortable: true, render: (row) => <CellText lines={2}>{sourceLabel(row.source)}</CellText> },
  ];
  const shown = useOptionalColumns("configuration_in_force", columns, { empty: data.effective.length === 0, size: "sm" });
  return (
    <HeadedSection title="Requirements in force" actions={shown.chooser}>
    <FilteredRows
      sectionKey="traceability.configurationInForce" rows={data.effective} noun="requirements" search={search} onSearch={setSearch}
      searchPlaceholder="Search by requirement or source" searchText={(row) => [name(row), value(row), sourceLabel(row.source)]} searchAbove={DEFAULT_LIST_CAP}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Configuration requirements in force" columns={shown.columns} rows={sortRows(matching, sort, values)}
          rowKey={(row) => `${row.source}/${row.requirement.kind}/${row.requirement.key}/${row.requirement.sub_component ?? ""}`}
          sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key as (typeof keys)[number]))}
          emptyState={<p className="text-muted">No requirement is set for this project.</p>}
        />
      )}
    </FilteredRows>
    </HeadedSection>
  );
}
