/**
 * Module: modules/traceability/ProjectLinkReviewPanel
 *
 * The "Link review policy" section of Project Administration: the rows in force for the project, where each comes from,
 * and whether the project holds its own rows or follows its parent project.
 *
 * Responsibilities:
 * - Show the rows in force with their sources (a governance profile, this project or the parent project).
 * - For a person who may manage the project's governance, edit the project's own rows (`LinkReviewSettingsFields`), or return
 *   to the parent project's rows.
 * - Read-only for everyone else.
 *
 * Dependencies: `projectGovernanceApi`, `LinkReviewSettingsFields`, `useProjectDefinition`.
 */
import { useCallback, useState } from "react";

import { DEFAULT_LIST_CAP } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadedSection } from "../../components/HeadedSection";
import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { OverridePill } from "../../components/OverridePill";
import { ProjectDefinitionNotice } from "../../components/ProjectDefinitionNotice";
import { SettingsForm } from "../../components/SettingsForm";
import { Spinner } from "../../components/Spinner";
import { toErrorMessage, useToast } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useProjectDefinition } from "../../hooks/useProjectDefinition";
import { useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { cycleSort } from "../../components/sortState";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { projectGovernanceApi } from "./api";
import { LinkReviewSettingsFields } from "./LinkReviewSettingsFields";
import { sameLinkReview, sourceLabel } from "./policyText";
import type { LinkReviewRule, LinkReviewSourcedRule, ProjectLinkReview } from "./types";
import { ListMenuItems } from "../../components/ListActions";
import { POLICY_KIND, usePolicyKindExport } from "./policyExport";

/**
 * @param projectId The project whose link review policy is shown.
 */
export function ProjectLinkReviewPanel({ projectId }: { projectId: string }) {
  const exportItems = usePolicyKindExport("project", projectId, [POLICY_KIND.linkReview], "link review policy");
  const { showToast } = useToast();
  const [data, setData] = useState<ProjectLinkReview | null>(null);
  const [draft, setDraft] = useState<LinkReviewRule[]>([]);
  const [failure, setFailure] = useState<string | null>(null);
  const definition = useProjectDefinition(projectId, "link_review");

  const adopt = useCallback((loaded: ProjectLinkReview) => {
    setData(loaded);
    setDraft(loaded.own ?? []);
  }, []);

  const load = useCallback(async () => {
    try {
      adopt(await projectGovernanceApi.linkReview(projectId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The link review policy could not be loaded."));
    }
  }, [projectId, adopt]);
  useLoadOnChange(load, [projectId]);

  async function save() {
    adopt(await projectGovernanceApi.setLinkReview(projectId, draft));
    await definition.reload();
  }

  async function followParent() {
    try {
      adopt(await projectGovernanceApi.setLinkReview(projectId, null));
      showToast("The project now follows the link review policy it inherits.");
      await definition.reload();
    } catch (err) {
      showToast(toErrorMessage(err, "The link review policy could not be changed."), "error");
    }
  }

  if (failure && !data) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!data) return <Spinner />;
  const recordLabel = (type: string | null) =>
    type === null ? "Every record type" : data.record_types.find((t) => t.artefact_type === type)?.label ?? type;
  const linkLabel = (id: string | null) =>
    id === null ? "Every link type" : data.link_types.find((t) => t.id === id)?.forward_name ?? "A link type that no longer exists";

  return (
    <div className="stack">
      <ProjectDefinitionNotice definition={definition} />
      {data.can_manage && <HeadingToolbar><ListMenuItems items={exportItems} /></HeadingToolbar>}
      <HeadedSection title="Rules in force">
        <RulesInForce rows={data.effective} recordLabel={recordLabel} linkLabel={linkLabel} />
      </HeadedSection>
      {data.can_manage && (definition.allowed || data.own !== null) && (
        <HeadedSection
          title="Project policy"
          titleExtra={(
            <OverridePill
              custom={data.own !== null} onReset={() => void followParent()} resetLabel="Use inherited value"
              defaultLabel={data.inherited_from ? `Inherited from ${data.inherited_from}` : "No policy set by this project"}
            />
          )}
        >
          {definition.allowed ? (
            <SettingsForm dirty={!sameLinkReview(draft, data.own ?? [])} onSave={save} successMessage="Link review policy saved.">
              <LinkReviewSettingsFields rules={draft} onChange={setDraft} recordTypes={data.record_types} linkTypes={data.link_types} nested />
            </SettingsForm>
          ) : (
            <p style={{ margin: 0 }}>This project's own link review policy is kept and is not in effect.</p>
          )}
        </HeadedSection>
      )}
    </div>
  );
}

/**
 * The rows in force, each with what it causes and where it comes from.
 *
 * @param rows The effective rows with their sources.
 * @param recordLabel A record type's name.
 * @param linkLabel A link type's name.
 */
function RulesInForce({
  rows, recordLabel, linkLabel,
}: { rows: LinkReviewSourcedRule[]; recordLabel: (type: string | null) => string; linkLabel: (id: string | null) => string }) {
  const keys = ["rule_type", "rule_link", "rule_effect", "rule_source"] as const;
  const [sort, setSort] = useUrlSort(keys);
  const [search, setSearch] = useUrlText("rule_search");
  const effect = (row: LinkReviewSourcedRule) => [
    row.rule.review_required ? "Review required" : null, row.rule.not_valid ? "Not valid" : null,
    row.rule.notify === false ? "Not notified" : "Notified",
  ].filter((text): text is string => text !== null).join(" · ");
  const values: Record<string, (row: LinkReviewSourcedRule) => SortValue> = {
    rule_type: (row) => recordLabel(row.rule.artefact_type),
    rule_link: (row) => linkLabel(row.rule.link_type_id),
    rule_effect: (row) => effect(row),
    rule_source: (row) => sourceLabel(row.source),
  };
  const columns: DirectoryColumn<LinkReviewSourcedRule>[] = [
    { key: "rule_type", label: "Record type", sortable: true, minWidth: "8rem", render: (row) => <CellText lines={2}>{recordLabel(row.rule.artefact_type)}</CellText> },
    { key: "rule_link", label: "Link type", sortable: true, render: (row) => <CellText lines={2}>{linkLabel(row.rule.link_type_id)}</CellText> },
    { key: "rule_effect", label: "Effect", sortable: true, render: (row) => <CellText lines={2}>{effect(row)}</CellText> },
    { key: "rule_source", label: "Source", sortable: true, render: (row) => <CellText lines={2}>{sourceLabel(row.source)}</CellText> },
  ];
  return (
    <FilteredRows
      sectionKey="traceability.linkReviewInForce" rows={rows} noun="rules" search={search} onSearch={setSearch}
      searchPlaceholder="Search by record type, link type or source" searchAbove={DEFAULT_LIST_CAP}
      searchText={(row) => [recordLabel(row.rule.artefact_type), linkLabel(row.rule.link_type_id), sourceLabel(row.source)]}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Link review rules in force" columns={columns} rows={sortRows(matching, sort, values)}
          rowKey={(row) => `${row.source}/${row.rule.artefact_type ?? ""}/${row.rule.link_type_id ?? ""}`}
          sort={sort} onSort={(key) => setSort((current) => cycleSort(current, key as (typeof keys)[number]))}
          emptyState={<p className="text-muted">No rule is set: a marked link is reported and its owner and project managers are told.</p>}
        />
      )}
    </FilteredRows>
  );
}
