/**
 * Module: modules/traceability/RulesTab
 *
 * The Rules tab of the Traceability page: the rules in effect in the project as a table, as the tree they describe or as one
 * diagram.
 *
 * Responsibilities:
 * - Table: a rule's results, the rule itself and the status of the records it applies to (on the Coverage tab).
 * - Tree: each kind of record with the kinds required to link to it, the rule that requires it and a warning where a
 *   higher-ranked requirement type is made to link to a lower one. It is derived on each read and never stored.
 * - Diagram: the same rules with the alternatives and conditions the tree cannot show.
 * - Keep the view in the address (`rules_view`) and as the person's preference.
 *
 * Design decisions: the table stands on the page, as on every list page; the tree and the diagram are drawings in a card. A
 * rule is named in words from the editors' choices, which a person who cannot manage rules reads with the
 * matrices part; where they cannot be read the diagram and the rule's own dialog are not offered.
 *
 * Dependencies: `ruleApi`, `matrixApi.options`, `hierarchyTree`, `TreeView`, `RulesDiagram`, `RuleCountsDialog`.
 */
import { GitBranch, Table2, Workflow } from "lucide-react";
import { useCallback, useState } from "react";
import { useNavigate } from "react-router-dom";

import { ActionMenu } from "../../components/ActionMenu";
import { Badge } from "../../components/Badge";
import { DEFAULT_LIST_CAP } from "../../components/CappedList";
import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { FilteredRows } from "../../components/FilteredRows";
import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { cycleSort } from "../../components/sortState";
import { Spinner } from "../../components/Spinner";
import { TreeView } from "../../components/TreeView";
import { ViewSwitch } from "../../components/ViewSwitch";
import { toErrorMessage } from "../../context/ToastContext";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useUiPreference } from "../../hooks/useUiPreference";
import { useUrlChoice, useUrlSort, useUrlText } from "../../hooks/useUrlFilter";
import { sortRows } from "../../utils/sortRows";
import { hierarchyTree, kindText, type HierarchyTreeNode } from "./hierarchyTree";
import { governanceRowPath, traceabilityPagePath } from "./paths";
import { RuleCountsDialog } from "./RuleCountsDialog";
import { asksNow } from "./ruleFacts";
import { RulesDiagram } from "./RulesDiagram";
import { RuleSummaryDialog } from "./RuleSummaryDialog";
import {
  LINK_PROJECT_LABEL, RULE_LEVEL_LABEL, RULE_LEVEL_TONE, type EditorOptions, type EffectiveRule, type Hierarchy, type ProjectRules,
} from "./ruleTypes";
import { matrixApi, ruleApi } from "./traceabilityApi";

type RulesView = "table" | "tree" | "diagram";
const VIEWS: readonly RulesView[] = ["table", "tree", "diagram"];

const RULE_KEYS = ["rule_name", "rule_level", "rule_type"] as const;

/** The rules in effect, one row each, with a rule's results, the status of the records it applies to and the rule itself. */
function RulesInEffectTable({ rules, onResults, onShowStatus, onOpen }: {
  rules: EffectiveRule[];
  onResults: (rule: EffectiveRule) => void;
  onShowStatus: (artefactType: string) => void;
  onOpen?: (rule: EffectiveRule) => void;
}) {
  const [sort, setSort] = useUrlSort(RULE_KEYS);
  const [search, setSearch] = useUrlText("rule_search");
  const columns: DirectoryColumn<EffectiveRule>[] = [
    { key: "rule_name", label: "Rule", sortable: true, minWidth: "10rem", render: (rule) => <CellText lines={2}>{rule.name}</CellText> },
    { key: "rule_type", label: "Record type", sortable: true, render: (rule) => <CellText lines={2}>{rule.source_type_label}</CellText> },
    { key: "rule_level", label: "Level", sortable: true, render: (rule) => <Badge tone={RULE_LEVEL_TONE[rule.level]}>{RULE_LEVEL_LABEL[rule.level]}</Badge> },
    {
      key: "actions", label: <span className="sr-only">Actions</span>,
      render: (rule) => (
        <ActionMenu
          triggerLabel={`Actions for ${rule.name}`}
          items={[
            ...(onOpen ? [{ label: "Show rule", onSelect: () => onOpen(rule) }] : []),
            { label: "Show results", onSelect: () => onResults(rule) },
            { label: "Show record status", onSelect: () => onShowStatus(rule.source_type) },
          ]}
        />
      ),
    },
  ];
  return (
    <FilteredRows
      sectionKey="traceability.rulesInEffect" rows={rules} noun="rules" search={search} onSearch={setSearch}
      searchPlaceholder="Search by rule or record type" searchText={(rule) => [rule.name, rule.source_type_label]} searchAbove={DEFAULT_LIST_CAP}
    >
      {(matching) => (
        <DirectoryTable
          ariaLabel="Rules in effect" columns={columns}
          rows={sortRows(matching, sort, { rule_name: (r) => r.name, rule_type: (r) => r.source_type_label, rule_level: (r) => RULE_LEVEL_LABEL[r.level] })}
          rowKey={(rule) => rule.id} sort={sort} onSort={(key) => setSort(cycleSort(sort, key as (typeof RULE_KEYS)[number]))}
          emptyState={<p className="text-muted">No traceability rule is in effect for this project.</p>}
        />
      )}
    </FilteredRows>
  );
}

function HierarchyRow({ entry, onOpen }: { entry: HierarchyTreeNode; onOpen?: (ruleId: string) => void }) {
  return (
    <span data-stress-row="" className="stack" style={{ gap: "var(--space-1)", minWidth: 0, paddingBottom: "var(--space-2)" }}>
      <span className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
        <strong>{kindText(entry.node)}</strong>
        {entry.node.rank !== null && <span className="text-muted">{`Rank ${entry.node.rank}`}</span>}
        {entry.repeated && <span className="text-muted">Shown above</span>}
      </span>
      {entry.edges.map((edge) => (
        <span key={`${edge.rule_id}:${edge.minimum}`} className="row" style={{ gap: "var(--space-2)", alignItems: "center" }}>
          <Badge tone={RULE_LEVEL_TONE[edge.level]}>{RULE_LEVEL_LABEL[edge.level]}</Badge>
          <span className="text-muted">
            {"Required by "}
            {onOpen ? <button type="button" className="link-button" onClick={() => onOpen(edge.rule_id)}>{edge.rule_name}</button> : edge.rule_name}
            {`: at least ${edge.minimum}`}
            {edge.optional ? ", as one of several alternatives" : ""}
            {edge.projects.length > 0 ? ` (${edge.projects.map((p) => LINK_PROJECT_LABEL[p].toLowerCase()).join(", ")})` : ""}
          </span>
          {edge.rank_conflict && <Badge tone="warning">Rank conflict</Badge>}
        </span>
      ))}
    </span>
  );
}

/** The tree the rules describe, read when it is first shown. */
function RuleTree({ projectId, onOpen }: { projectId: string; onOpen?: (ruleId: string) => void }) {
  const [hierarchy, setHierarchy] = useState<Hierarchy | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setHierarchy(await ruleApi.hierarchy(projectId));
      setFailure(null);
    } catch (err) {
      setFailure(toErrorMessage(err, "The rule hierarchy could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  if (failure && !hierarchy) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!hierarchy) return <Spinner />;
  return (
    <TreeView
      nodes={hierarchyTree(hierarchy)} nodeLabel={(entry) => kindText(entry.node)} renderNode={(entry) => <HierarchyRow entry={entry} onOpen={onOpen} />}
      emptyText="No rule requires one kind of record to link to another, so there is no hierarchy to show."
    />
  );
}

/** @param projectId The project. */
export function RulesTab({ projectId }: { projectId: string }) {
  const navigate = useNavigate();
  const [found, setFound] = useState<ProjectRules | null>(null);
  // `null` where the person may not read the choices.
  const [options, setOptions] = useState<EditorOptions | null | undefined>(undefined);
  const [failure, setFailure] = useState<string | null>(null);
  const [opened, setOpened] = useState<EffectiveRule | null>(null);
  const [results, setResults] = useState<EffectiveRule | null>(null);
  const [asked, setAsked] = useUrlChoice("rules_view", VIEWS);
  const [preferred, setPreferred] = useUiPreference<string>("view_mode:traceability_rules_tab", "table");

  const load = useCallback(async () => {
    try {
      const rules = await ruleApi.list(projectId);
      setFound(rules);
      setFailure(null);
      setOptions(await (rules.can_manage ? ruleApi.options(projectId) : matrixApi.options(projectId)).catch(() => null));
    } catch (err) {
      setFailure(toErrorMessage(err, "The rules could not be loaded."));
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  if (failure && !found) return <LoadFailed message={failure} onRetry={() => void load()} />;
  if (!found) return <Spinner />;

  const rules = found.rules.filter(asksNow);
  const chosen = asked || (VIEWS.find((view) => view === preferred) ?? "table");
  const view: RulesView = chosen === "diagram" && options === null ? "table" : chosen;
  const openById = (ruleId: string) => setOpened(found.rules.find((rule) => rule.id === ruleId) ?? null);
  const showStatus = (artefactType: string) =>
    void navigate(`${traceabilityPagePath(projectId)}?${new URLSearchParams({ view: "coverage", type: artefactType })}`);

  return (
    <div className="stack">
      <section className="stack" aria-label="Rules in effect">
        <HeadingToolbar>
          <ViewSwitch<RulesView>
            label="Rules view" active={view} onChange={(next) => { setAsked(next); setPreferred(next); }}
            options={[
              { key: "table", label: "Table", icon: Table2 },
              { key: "tree", label: "Tree", icon: GitBranch },
              ...(options === null ? [] : [{ key: "diagram" as const, label: "Diagram", icon: Workflow }]),
            ]}
          />
        </HeadingToolbar>
        {view === "table" && (
          <RulesInEffectTable rules={rules} onResults={setResults} onShowStatus={showStatus} onOpen={options ? setOpened : undefined} />
        )}
        {view !== "table" && (
          <div className="card">
            {view === "tree" && <RuleTree projectId={projectId} onOpen={options ? openById : undefined} />}
            {view === "diagram" && (options
              ? (
                <RulesDiagram
                  rules={rules} options={options} ariaLabel="Rules in effect" onOpen={(rule) => openById(rule.id)}
                  emptyText="No traceability rule is in effect for this project."
                />
              )
              : <Spinner />)}
          </div>
        )}
      </section>
      {opened && options && (
        <RuleSummaryDialog
          rule={opened} options={options} onClose={() => setOpened(null)}
          editPath={found.can_manage && opened.can_edit ? governanceRowPath(projectId, "traceability-rules") : undefined}
        />
      )}
      {results && <RuleCountsDialog projectId={projectId} ruleId={results.id} ruleName={results.name} sourceType={results.source_type} onClose={() => setResults(null)} />}
    </div>
  );
}
