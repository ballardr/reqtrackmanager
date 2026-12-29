/**
 * Module: components/LinkTypesPanel
 *
 * The link types of one scope (the organisation, or a project) and, on a second tab, which of them each artefact type may
 * use (docs/ux-style-guide.md, "Pattern: organisation defaults in a project").
 *
 * Responsibilities:
 * - Read the types and rules, and make every change to them, each confirmed with a toast.
 * - Draw the types the scope may edit as a grid of rows (`DefinitionList`), each with its settings folded under it, and the
 *   types a project only uses as a table (`ProjectLinkTypesTable`), under one search and one set of filters.
 * - Hold the organisation's switch that forbids project changes; while it is off a project's view is read-only.
 *
 * Design decisions:
 * - No permanent explanation: each heading and caption carries its own help, and a closed row shows its restrictions in brief.
 * - The rows keep their place while the list is narrowed, so moving is unavailable then: a move would pass rows not drawn.
 * - Deleting a type in use opens `DeleteInUseDialog` (usage counts, replacements, delete-the-links and, for a type other
 *   projects use, keeping it for them).
 *
 * Dependencies: `DefinitionList`, `FilteredRows`, `ProjectLinkTypesTable`, `ArtefactLinkRulesView`.
 */
import { ChevronDown, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "../api/client";
import {
  LINK_FLOW_LABEL,
  LINK_FLOW_VALUES,
  LINK_NESTING_SCOPE_LABEL,
  LINK_NESTING_SCOPE_VALUES,
  type ArtefactLinkRule,
  type ArtefactTypeOption,
  type LinkFlow,
  type LinkNestingImpact,
  type LinkNestingScope,
  type LinkTypeDefinition,
  type LinkTypeDeleteOutcome,
  type LinkTypeUsage,
  type ProjectArtefactLinkRule,
  type ProjectCustomisation,
  type ProjectLinkType,
  type ProjectLinkTypes,
} from "../api/types";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { useStrings } from "../context/TerminologyContext";
import { ArtefactLinkRulesView } from "./ArtefactLinkRulesView";
import { CellText } from "./CellText";
import { ConfirmDialog } from "./ConfirmDialog";
import { DefinitionList, type DeleteInUseConfig } from "./DefinitionList";
import { MultiSelectDropdown } from "./MultiSelectDropdown";
import { ProjectLinkTypesTable } from "./ProjectLinkTypesTable";
import { Spinner } from "./Spinner";
import { Tabs, tabPanelProps, type TabDef } from "./Tabs";
import { Badge } from "./Badge";
import { FieldCaption } from "./FieldHelp";
import { FilteredRows, type RowChoice } from "./FilteredRows";
import { ToggleField } from "./FormFields";
import { HeadedSection } from "./HeadedSection";
import { InlineSelect } from "./LabeledSelect";
import { useUrlChoice, useUrlText } from "../hooks/useUrlFilter";

type PanelTab = "types" | "rules";

/** Which vocabulary the panel administers: the organisation's own, or what one project sees and may change. */
export type LinkTypesScope =
  | { kind: "organization"; orgId: string }
  | { kind: "project"; orgId: string; projectId: string };

/** The label for an artefact type the registry no longer lists (a restriction
 * saved before its module was uninstalled), so a stored value never shows raw. */
function humaniseArtefactType(type: string): string {
  const text = type.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

interface PanelData {
  /** The types this scope may edit (all of the organisation's; the project's own). */
  editable: LinkTypeDefinition[];
  /** The types shown read-only (a project's organisation-wide and inherited types). */
  others: ProjectLinkType[];
  /** Every type a project reaches (its own included), for choosing in its rules. */
  reachable: ProjectLinkType[];
  /** The organisation forbids project-level changes. */
  locked: boolean;
  artefactTypes: ArtefactTypeOption[];
  rules: Array<ArtefactLinkRule | ProjectArtefactLinkRule>;
  /** Organisation scope only. */
  customisation: ProjectCustomisation | null;
}

const SOURCE_VALUES = ["organization", "inherited", "project"] as const;
const YES_NO = ["yes", "no"] as const;

/** @param scope Whose link types the panel administers. */
export function LinkTypesPanel({ scope }: { scope: LinkTypesScope }) {
  const strings = useStrings();
  const { showToast } = useToast();
  const [data, setData] = useState<PanelData | null>(null);
  const [tab, setTab] = useState<PanelTab>("types");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [confirmingLock, setConfirmingLock] = useState(false);
  // A narrowing of a type's nesting scope that would flag existing links, awaiting confirmation.
  const [narrowing, setNarrowing] = useState<{ item: LinkTypeDefinition; scope: LinkNestingScope; flagged: number } | null>(null);
  const [search, setSearch] = useUrlText("link_search");
  const [source, setSource] = useUrlChoice("link_source", SOURCE_VALUES);
  const [direction, setDirection] = useUrlChoice("link_direction", LINK_FLOW_VALUES);
  const [enabled, setEnabled] = useUrlChoice("link_enabled", YES_NO);
  const [restricted, setRestricted] = useUrlChoice("link_restricted", YES_NO);
  /** The types whose settings are open. */
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const errorFallback = strings.common.error;

  // Bumped to refetch after any mutation.
  const [version, setVersion] = useState(0);
  const reload = useCallback(async () => setVersion((v) => v + 1), []);

  const isProject = scope.kind === "project";
  const base = isProject ? `/api/v1/projects/${scope.projectId}/link-types` : `/api/v1/orgs/${scope.orgId}/link-types`;
  const rulesBase = isProject
    ? `/api/v1/projects/${scope.projectId}/artefact-link-rules`
    : `/api/v1/orgs/${scope.orgId}/artefact-link-rules`;
  const orgId = scope.orgId;

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      isProject ? api.get<ProjectLinkTypes>(base) : api.get<LinkTypeDefinition[]>(base),
      api.get<ArtefactTypeOption[]>(`/api/v1/orgs/${orgId}/artefact-types`),
      api.get<Array<ArtefactLinkRule | ProjectArtefactLinkRule>>(rulesBase),
      isProject ? Promise.resolve(null) : api.get<ProjectCustomisation>(`/api/v1/orgs/${orgId}/project-customisation`),
    ])
      .then(([types, artefacts, ruleList, customisation]) => {
        if (cancelled) return;
        const projectTypes = isProject ? (types as ProjectLinkTypes) : null;
        setData({
          editable: projectTypes ? projectTypes.items.filter((i) => i.editable) : (types as LinkTypeDefinition[]),
          others: projectTypes ? projectTypes.items.filter((i) => !i.editable) : [],
          reachable: projectTypes ? projectTypes.items : [],
          locked: projectTypes ? projectTypes.locked : false,
          artefactTypes: artefacts,
          rules: ruleList,
          customisation,
        });
        setLoadError(null);
      })
      .catch((err) => {
        if (!cancelled) setLoadError(toErrorMessage(err, errorFallback));
      });
    return () => {
      cancelled = true;
    };
  }, [base, rulesBase, orgId, isProject, version, errorFallback]);

  if (loadError) return <div style={{ color: "var(--color-danger)" }}>{loadError}</div>;
  if (!data) return <Spinner />;

  const { editable, others, reachable, locked, artefactTypes, rules, customisation } = data;
  const readOnly = isProject && locked;

  async function addLinkType(forward: string, reverse: string) {
    await api.post(base, { forward_name: forward, reverse_name: reverse });
    showToast(strings.orgAdmin.linkTypeAdded);
    await reload();
  }

  async function moveLinkType(id: string, direction: "up" | "down") {
    await api.post(`${base}/${id}/move`, { direction });
    await reload();
  }

  async function renameLinkType(id: string, forward: string, reverse: string) {
    await api.patch(`${base}/${id}`, { forward_name: forward, reverse_name: reverse });
    showToast(strings.orgAdmin.linkTypeRenamed);
    await reload();
  }

  async function setFlow(item: LinkTypeDefinition, flow: LinkFlow) {
    try {
      await api.patch(`${base}/${item.id}`, { forward_name: item.forward_name, reverse_name: item.reverse_name, flow });
      showToast(strings.orgAdmin.linkTypeFlowUpdated);
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.orgAdmin.linkTypeFlowFailed), "error");
    }
  }

  async function applyNestingScope(item: LinkTypeDefinition, scope: LinkNestingScope) {
    try {
      await api.patch(`${base}/${item.id}`, { forward_name: item.forward_name, reverse_name: item.reverse_name, nesting_scope: scope });
      showToast(strings.orgAdmin.linkTypeNestingUpdated);
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.orgAdmin.linkTypeNestingFailed), "error");
    }
  }

  /** Saves a new nesting scope; narrowing it first asks how many existing cross-project links would be flagged and, if any, confirms. */
  async function setNestingScope(item: LinkTypeDefinition, scope: LinkNestingScope) {
    const narrower = LINK_NESTING_SCOPE_VALUES.indexOf(scope) < LINK_NESTING_SCOPE_VALUES.indexOf(item.nesting_scope);
    if (narrower) {
      try {
        const impact = await api.get<LinkNestingImpact>(`${base}/${item.id}/nesting-impact?nesting_scope=${scope}`);
        if (impact.flagged_link_count > 0) {
          setNarrowing({ item, scope, flagged: impact.flagged_link_count });
          return;
        }
      } catch (err) {
        showToast(toErrorMessage(err, strings.orgAdmin.linkTypeNestingFailed), "error");
        return;
      }
    }
    await applyNestingScope(item, scope);
  }

  async function setRestriction(
    item: LinkTypeDefinition, field: "allowed_source_types" | "allowed_target_types", next: string[] | null
  ) {
    try {
      await api.patch(`${base}/${item.id}`, { forward_name: item.forward_name, reverse_name: item.reverse_name, [field]: next });
      showToast(strings.orgAdmin.linkTypeRestrictionUpdated);
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.orgAdmin.linkTypeRestrictionFailed), "error");
    }
  }

  async function setVisibility(item: ProjectLinkType, hidden: boolean) {
    try {
      await api.put(`${base}/${item.id}/visibility`, { hidden });
      showToast(strings.orgAdmin.linkTypeVisibilityUpdated);
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.orgAdmin.linkTypeVisibilityFailed), "error");
    }
  }

  async function deleteLinkType(id: string, reassignToId?: string, keep?: boolean) {
    const params: string[] = [];
    if (reassignToId) params.push("mode=reassign", `reassign_to_id=${reassignToId}`);
    if (keep) params.push("keep_in_projects=true");
    if (params.length === 0) {
      await api.delete(`${base}/${id}`);
      showToast(strings.orgAdmin.linkTypeDeleted);
    } else {
      const outcome = await api.delete<LinkTypeDeleteOutcome>(`${base}/${id}?${params.join("&")}`);
      showToast(strings.orgAdmin.linkTypeDeleteOutcome(outcome));
    }
    await reload();
  }

  async function loadInUse(item: LinkTypeDefinition, message: string, keep = true): Promise<DeleteInUseConfig> {
    const usage = await api.get<LinkTypeUsage>(`${base}/${item.id}/usage?keep_in_projects=${keep}`);
    const keepOption = usage.keep_available
      ? {
          label: strings.orgAdmin.linkTypeKeepLabel(usage.keep_project_count ?? 0),
          description: strings.orgAdmin.linkTypeKeepDescription,
          nothingElseToMove: usage.moved_link_count === 0,
        }
      : undefined;
    const keeping = keep && keepOption !== undefined;
    const details: string[] = [];
    if (usage.pending_change_requests > 0) details.push(strings.orgAdmin.linkTypeUsagePending(usage.pending_change_requests));
    if (usage.approved_requirement_links > 0) details.push(strings.orgAdmin.linkTypeUsageApproved(usage.approved_requirement_links));
    if (usage.rule_artefact_types.length > 0) {
      details.push(strings.orgAdmin.linkTypeUsageRules(usage.rule_artefact_types.map((a) => a.label).join(", ")));
    }
    const emptied = usage.emptied_rule_artefact_types.map((a) => a.label).join(", ");
    const unmanageable =
      !keeping && usage.unmanageable_project_count > 0
        ? strings.orgAdmin.linkTypeKeepUnmanageable(usage.unmanageable_project_count)
        : undefined;
    const blockedReason =
      unmanageable ??
      (usage.pending_change_requests > 0
        ? strings.orgAdmin.linkTypeUsagePending(usage.pending_change_requests)
        : usage.emptied_rule_artefact_types.length > 0
          ? strings.orgAdmin.linkTypeUsageEmptied(emptied)
          : undefined);
    return {
      summary: usage.link_count > 0 ? strings.orgAdmin.linkTypeUsageLinks(usage.link_count, usage.project_count) : message,
      details,
      candidates: usage.candidates.map((c) => ({
        id: c.id,
        label: c.forward_name,
        disabledReason: c.compatible ? undefined : (c.reason ?? undefined),
        warning: c.flow_differs ? strings.orgAdmin.linkTypeFlowDiffers : undefined,
      })),
      keep: keepOption,
      reload: (nextKeep) => loadInUse(item, message, nextKeep),
      moveBlockedReason: unmanageable,
      remove:
        usage.moved_link_count > 0
          ? {
              description: strings.orgAdmin.linkTypeRemoveDescription(usage.moved_link_count),
              blockedReason,
              confirmText: item.forward_name,
              confirmMessage: strings.orgAdmin.linkTypeRemoveConfirmMessage(item.forward_name, usage.moved_link_count),
              confirmLabel: strings.orgAdmin.linkTypeRemoveConfirmLabel,
              onRemove: async (keepForOthers) => {
                const outcome = await api.delete<LinkTypeDeleteOutcome>(
                  `${base}/${item.id}?mode=remove_links${keepForOthers ? "&keep_in_projects=true" : ""}`,
                );
                showToast(strings.orgAdmin.linkTypeDeleteOutcome(outcome));
                await reload();
              },
            }
          : undefined,
    };
  }

  /** Restriction options: every artefact type of the organisation, plus any type already stored on this link type that the registry no longer lists. */
  function restrictionOptions(item: LinkTypeDefinition, field: "allowed_source_types" | "allowed_target_types") {
    const current = item[field] ?? [];
    const known = new Set(artefactTypes.map((a) => a.type));
    const all = [...artefactTypes, ...current.filter((c) => !known.has(c)).map((c) => ({ type: c, label: humaniseArtefactType(c) }))];
    const ariaLabel = field === "allowed_source_types" ? strings.orgAdmin.linkTypeCanLinkFromLabel : strings.orgAdmin.linkTypeCanLinkToLabel;
    return all.map((a) => ({
      value: a.type,
      label: a.label,
      checked: current.includes(a.type),
      optionLabel: `${ariaLabel(item.forward_name)}: ${a.label}`,
      onToggle: () => {
        const next = current.includes(a.type) ? current.filter((x) => x !== a.type) : [...current, a.type];
        void setRestriction(item, field, next.length === 0 ? null : next);
      },
    }));
  }

  async function setLocked(nextLocked: boolean) {
    setConfirmingLock(false);
    try {
      await api.put(`/api/v1/orgs/${orgId}/project-customisation`, { locks: nextLocked ? ["link_types"] : [] });
      showToast(strings.orgAdmin.projectCustomisationUpdated);
      await reload();
    } catch (err) {
      showToast(toErrorMessage(err, strings.orgAdmin.projectCustomisationFailed), "error");
    }
  }

  const tabs: TabDef<PanelTab>[] = [
    { key: "types", label: strings.orgAdmin.linkTypesTab },
    { key: "rules", label: strings.orgAdmin.linkTypesByArtefactTab },
  ];

  const typeLabel = (type: string) => artefactTypes.find((a) => a.type === type)?.label ?? humaniseArtefactType(type);
  const typeLabels = (types: string[] | null) => (types && types.length > 0 ? types.map(typeLabel).join(", ") : null);

  /** A type's settings in a few words, for its closed row. */
  function restrictionSummary(item: LinkTypeDefinition): string {
    if (item.dedicated_endpoint) return strings.orgAdmin.linkTypeRestrictionsOwnAction;
    const from = typeLabels(item.allowed_source_types);
    const to = typeLabels(item.allowed_target_types);
    const parts = [
      from && strings.orgAdmin.linkTypeRestrictionsFrom(from),
      to && strings.orgAdmin.linkTypeRestrictionsTo(to),
      item.nesting_scope !== "ancestor_either_way" && LINK_NESTING_SCOPE_LABEL[item.nesting_scope],
    ].filter(Boolean);
    return parts.length > 0 ? parts.join("; ") : strings.orgAdmin.linkTypeRestrictionsNone;
  }

  function toggleOpen(id: string) {
    setOpen((current) => {
      const next = new Set(current);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  }

  /** The settings under an open row. */
  function settings(item: LinkTypeDefinition) {
    if (item.dedicated_endpoint) return <span className="text-muted">{strings.orgAdmin.linkTypeDedicatedNote}</span>;
    const restriction = (field: "allowed_source_types" | "allowed_target_types", caption: string, help: string, label: string) => (
      <div className="stack" style={{ gap: "var(--space-1)", width: "14rem", maxWidth: "100%" }}>
        <FieldCaption label={caption} help={help} />
        <MultiSelectDropdown triggerLabel={label} emptyLabel={strings.orgAdmin.anyArtefact} options={restrictionOptions(item, field)} />
      </div>
    );
    return (
      <div className="row" style={{ gap: "var(--space-5)", flexWrap: "wrap", alignItems: "flex-start" }}>
        {restriction(
          "allowed_source_types", strings.orgAdmin.linkTypeCanLinkFrom, strings.orgAdmin.linkTypeCanLinkFromHelp,
          strings.orgAdmin.linkTypeCanLinkFromLabel(item.forward_name),
        )}
        {restriction(
          "allowed_target_types", strings.orgAdmin.linkTypeCanLinkTo, strings.orgAdmin.linkTypeCanLinkToHelp,
          strings.orgAdmin.linkTypeCanLinkToLabel(item.forward_name),
        )}
        <div className="stack" style={{ gap: "var(--space-1)", width: "20rem", maxWidth: "100%" }}>
          <FieldCaption label={strings.orgAdmin.linkTypeNesting} help={strings.orgAdmin.linkTypeNestingHint} />
          {/* acts-at-once: a property of one row of the list */}
          <InlineSelect<LinkNestingScope>
            ariaLabel={strings.orgAdmin.linkTypeNestingLabel(item.forward_name)}
            inputProps={{ "aria-describedby": `nesting-hint-${item.id}` }}
            value={item.nesting_scope}
            placeholder={null}
            onChange={(scope) => void setNestingScope(item, scope)}
            options={LINK_NESTING_SCOPE_VALUES.map((value) => ({
              value,
              label: LINK_NESTING_SCOPE_LABEL[value],
              disabled: value === "upstream_in_ancestor" && item.flow === "none",
            }))}
          />
          <span id={`nesting-hint-${item.id}`} className="text-muted">
            {item.flow === "none" && item.nesting_scope !== "upstream_in_ancestor"
              ? `${strings.orgAdmin.linkTypeNestingExample[item.nesting_scope]} ${strings.orgAdmin.linkTypeNestingNeedsFlow}`
              : strings.orgAdmin.linkTypeNestingExample[item.nesting_scope]}
          </span>
        </div>
      </div>
    );
  }

  const narrowed = search.trim() !== "" || [source, direction, enabled, restricted].some((value) => value !== "");

  /** @param shown The scope's own types that match the search and filters. */
  const definitionList = (shown: LinkTypeDefinition[]) => (
    <>
      <DefinitionList
        layout="grid"
        addInHeading
        items={editable}
        shown={shown}
        moveBlockedReason={narrowed ? strings.orgAdmin.linkTypeMoveBlocked : undefined}
        fields={[
          { key: "forward", getValue: (i) => i.forward_name, placeholder: strings.orgAdmin.forwardName, ariaLabel: strings.orgAdmin.forwardName },
          { key: "reverse", getValue: (i) => i.reverse_name, placeholder: strings.orgAdmin.reverseName, ariaLabel: strings.orgAdmin.reverseName },
        ]}
        getReassignLabel={(i) => i.forward_name}
        onMove={moveLinkType}
        onRename={(id, values) => renameLinkType(id, values.forward, values.reverse)}
        onAdd={(values) => addLinkType(values.forward, values.reverse)}
        onDelete={deleteLinkType}
        loadInUse={(item, message) => loadInUse(item, message)}
        deleteLabel={strings.orgAdmin.deleteLinkType}
        addLabel={strings.orgAdmin.newLinkType}
        minItems={isProject ? 0 : 1}
        extraColumns={[
          {
            key: "flow", label: strings.orgAdmin.linkTypeDirection, help: strings.orgAdmin.linkTypeFlowHint, track: "13rem",
            render: (item) => (
              // acts-at-once: a property of one row of the list
              <InlineSelect<LinkFlow>
                fixedWidth="100%"
                ariaLabel={strings.orgAdmin.linkTypeFlowLabel(item.forward_name)}
                value={item.flow}
                placeholder={null}
                onChange={(flow) => void setFlow(item, flow)}
                options={LINK_FLOW_VALUES.map((flow) => ({ value: flow, label: LINK_FLOW_LABEL[flow] }))}
              />
            ),
          },
          {
            key: "restrictions", label: strings.orgAdmin.linkTypeRestrictions, help: strings.orgAdmin.linkTypeRestrictionsHelp,
            track: "minmax(8rem, 1fr)",
            render: (item) => {
              const summary = restrictionSummary(item);
              return (
                <button
                  type="button" className="disclosure-toggle" style={{ minWidth: 0, maxWidth: "100%" }} aria-expanded={open.has(item.id)}
                  aria-label={strings.orgAdmin.linkTypeRestrictionsLabel(item.forward_name, summary)} onClick={() => toggleOpen(item.id)}
                >
                  {open.has(item.id) ? <ChevronDown size={14} aria-hidden /> : <ChevronRight size={14} aria-hidden />}
                  <CellText>{summary}</CellText>
                </button>
              );
            },
          },
        ]}
        renderDetails={(item) => (open.has(item.id) ? settings(item) : null)}
      />
      {shown.length === 0 && editable.length > 0 && <p className="text-muted">{strings.orgAdmin.linkTypeNoMatch}</p>}
    </>
  );

  const names = (item: LinkTypeDefinition) => [item.forward_name, item.reverse_name];
  const directionChoice: RowChoice<LinkTypeDefinition> = {
    key: "direction", label: strings.orgAdmin.linkTypeDirection, help: strings.orgAdmin.linkTypeFlowHint,
    allLabel: strings.orgAdmin.linkTypeAllDirections, value: direction, onChange: setDirection,
    options: LINK_FLOW_VALUES.map((flow) => ({ value: flow, label: LINK_FLOW_LABEL[flow] })), of: (item) => item.flow,
  };

  const organisationTypes = (
    <FilteredRows
      sectionKey="orgAdmin.linkTypes" rows={editable} noun={strings.orgAdmin.linkTypeNoun} search={search} onSearch={setSearch}
      searchPlaceholder={strings.orgAdmin.linkTypeSearch} searchText={names} drawsNoMatch
      choices={[
        directionChoice,
        {
          key: "restricted", label: strings.orgAdmin.linkTypeRestricted, help: strings.orgAdmin.linkTypeRestrictedHelp,
          allLabel: strings.orgAdmin.linkTypeRestrictedAll, value: restricted, onChange: setRestricted,
          options: [
            { value: "yes", label: strings.orgAdmin.linkTypeRestrictedYes }, { value: "no", label: strings.orgAdmin.linkTypeRestrictedNo },
          ],
          of: (item) => (typeLabels(item.allowed_source_types) || typeLabels(item.allowed_target_types) ? "yes" : "no"),
        },
      ]}
    >
      {(matching) => definitionList(matching)}
    </FilteredRows>
  );

  const projectTypes = (
    <FilteredRows
      sectionKey="projectAdmin.linkTypes" rows={[...others, ...(readOnly ? [] : reachable.filter((item) => item.editable))]}
      noun={strings.orgAdmin.linkTypeNoun} search={search} onSearch={setSearch}
      searchPlaceholder={strings.orgAdmin.linkTypeSearch} searchText={names} drawsNoMatch
      choices={[
        {
          key: "source", label: strings.orgAdmin.linkTypeSource, help: strings.orgAdmin.linkTypeSourceHelp,
          allLabel: strings.orgAdmin.linkTypeAllSources, value: source, onChange: setSource,
          options: [
            { value: "organization", label: strings.orgAdmin.linkTypeScopeOrganization },
            { value: "inherited", label: strings.orgAdmin.linkTypeScopeInherited },
            { value: "project", label: strings.orgAdmin.linkTypeScopeProject },
          ],
          of: (item) => item.scope,
        },
        directionChoice,
        {
          key: "enabled", label: strings.orgAdmin.linkTypeEnabled, help: strings.orgAdmin.linkTypeEnabledHelp,
          allLabel: strings.orgAdmin.linkTypeEnabledAll, value: enabled, onChange: setEnabled,
          options: [
            { value: "yes", label: strings.orgAdmin.linkTypeEnabledYes }, { value: "no", label: strings.orgAdmin.linkTypeEnabledNo },
          ],
          of: (item) => (item.hidden || item.shadowed_by_scope !== null ? "no" : "yes"),
        },
      ]}
    >
      {(matching) => (
        <>
          <HeadedSection title={strings.orgAdmin.projectLinkTypesAvailableHeading} help={strings.orgAdmin.projectLinkTypesHint}>
            <ProjectLinkTypesTable
              items={matching.filter((item) => !item.editable)} empty={others.length === 0} narrowed={narrowed}
              typeLabels={typeLabels} lockedReason={readOnly ? strings.orgAdmin.projectLinkTypesLocked : null}
              onSetHidden={(item, hidden) => void setVisibility(item, hidden)}
            />
          </HeadedSection>
          {!readOnly && (
            <HeadedSection title={strings.orgAdmin.projectLinkTypesOwnHeading} help={strings.orgAdmin.projectLinkTypesOwnHint}>
              {definitionList(matching.filter((item) => item.editable))}
            </HeadedSection>
          )}
        </>
      )}
    </FilteredRows>
  );

  return (
    <div className="stack">
      <Tabs idPrefix="link-types" tabs={tabs} active={tab} onChange={setTab} />
      {tab === "types" && (
        <div className="stack" {...tabPanelProps("link-types", "types")}>
          {readOnly && (
            <Badge role="status">
              {strings.orgAdmin.projectLinkTypesLocked}
            </Badge>
          )}
          {!isProject && customisation && (
            <div className="stack" style={{ gap: "var(--space-1)" }}>
              {/* acts-at-once: a lone switch that asks for confirmation */}
              <ToggleField
                label={strings.orgAdmin.projectCustomisationLinkTypes} help={strings.orgAdmin.projectCustomisationHint}
                checked={!customisation.locks.includes("link_types")}
                onChange={(allowed) => (allowed ? void setLocked(false) : setConfirmingLock(true))}
              />
              <span className="text-muted">
                {strings.orgAdmin.projectCustomisationAffected(
                  customisation.local_link_type_count, customisation.local_link_type_project_count,
                )}
              </span>
            </div>
          )}
          {isProject ? projectTypes : organisationTypes}
        </div>
      )}
      {tab === "rules" && (
        <div {...tabPanelProps("link-types", "rules")}>
          <ArtefactLinkRulesView
            scope={scope}
            linkTypes={isProject ? reachable.filter((i) => i.shadowed_by_scope === null) : editable}
            rules={rules}
            readOnly={readOnly}
            onChanged={reload}
          />
        </div>
      )}
      {narrowing && (
        <ConfirmDialog
          title={strings.orgAdmin.linkTypeNestingNarrowTitle}
          message={strings.orgAdmin.linkTypeNestingNarrowMessage(narrowing.flagged)}
          confirmLabel={strings.orgAdmin.linkTypeNestingNarrowConfirm}
          onConfirm={() => {
            const { item, scope } = narrowing;
            setNarrowing(null);
            void applyNestingScope(item, scope);
          }}
          onCancel={() => setNarrowing(null)}
        />
      )}
      {confirmingLock && customisation && (
        <ConfirmDialog
          title={strings.orgAdmin.projectCustomisationLockTitle}
          message={strings.orgAdmin.projectCustomisationLockMessage(
            customisation.local_link_type_count, customisation.local_link_type_project_count,
          )}
          confirmLabel={strings.orgAdmin.projectCustomisationLockConfirm}
          onConfirm={() => void setLocked(true)}
          onCancel={() => setConfirmingLock(false)}
        />
      )}
    </div>
  );
}
