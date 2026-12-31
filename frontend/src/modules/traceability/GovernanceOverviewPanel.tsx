/**
 * Module: modules/traceability/GovernanceOverviewPanel
 *
 * The starting page of a project's governance: every governance setting of the project in one table, with what is set,
 * where it comes from, whether an Enforced profile locks part of it and the people who can change it. Each row opens the
 * setting; a profile named as a source opens that profile as it applies to the project.
 *
 * Responsibilities:
 * - Read the project's settings through `projectGovernanceApi.overview` and draw them as a sortable table with a column
 *   chooser, in the order of the Governance group.
 * - List the project settings a profile locks, each opening the configuration requirements that lock it.
 * - Open `ProfilePolicyPanel` for a profile named in a source.
 *
 * Design decisions: the page only summarises and links; every setting keeps its own screen, so a setting is never edited
 * from two places. The padlock and its reason are in the row, never behind a dialog. What a source, a lock and a right mean
 * is in the column `(?)` help, not in permanent text.
 *
 * Dependencies: `projectGovernanceApi`, `DirectoryTable`, `GovernanceSourceBadges`, `ProfilePolicyPanel`, `overviewText`.
 */
import { Lock } from "lucide-react";
import { useCallback, useState } from "react";
import { Link } from "react-router-dom";

import { CellText } from "../../components/CellText";
import { DirectoryTable, type DirectoryColumn } from "../../components/DirectoryTable";
import { HeadedSection } from "../../components/HeadedSection";
import { HeadingToolbar } from "../../components/headingActions";
import { LoadFailed } from "../../components/LoadFailed";
import { Spinner } from "../../components/Spinner";
import { cycleSort } from "../../components/sortState";
import { Tooltip } from "../../components/Tooltip";
import { useStrings } from "../../context/TerminologyContext";
import { ADD_PARAM } from "../../hooks/useAddRequest";
import { useLoadOnChange } from "../../hooks/useLoadOnChange";
import { useOptionalColumns } from "../../hooks/useOptionalColumns";
import { useUrlSort } from "../../hooks/useUrlFilter";
import { sortRows, type SortValue } from "../../utils/sortRows";
import { projectGovernanceApi } from "./api";
import { GovernanceSourceBadges } from "./GovernanceSourceBadges";
import { GOVERNANCE_HELP } from "./help";
import { changersText, lockText, overviewSourceLabel } from "./overviewText";
import { governanceRowPath } from "./paths";
import { ProfilePolicyPanel } from "./ProfilePolicyPanel";
import { OVERVIEW_AREA_LABEL, type GovernanceOverview, type OverviewLockedSetting, type OverviewRow } from "./types";

const SORT_KEYS = ["name", "area", "summary", "source", "lock", "changers"] as const;
const LOCKED_SORT_KEYS = ["locked_name", "locked_by", "locked_value"] as const;

/** The row, and section key, of the project's traceability rules. */
const RULES_ROW = "traceability-rules";

const AREA_ORDER = Object.keys(OVERVIEW_AREA_LABEL);

const SORT_VALUES: Record<string, (row: OverviewRow) => SortValue> = {
  name: (row) => row.name,
  area: (row) => AREA_ORDER.indexOf(row.area),
  summary: (row) => row.summary,
  source: (row) => overviewSourceLabel(row.sources[0]),
  lock: (row) => (row.locked_by.length > 0 ? 0 : 1),
  changers: (row) => row.changers.names[0] ?? null,
};

const LOCKED_SORT_VALUES: Record<string, (row: OverviewLockedSetting) => SortValue> = {
  locked_name: (row) => row.name,
  locked_by: (row) => row.sources.join(", "),
  locked_value: (row) => row.required,
};

/**
 * @param projectId The project whose governance is summarised.
 */
export function GovernanceOverviewPanel({ projectId }: { projectId: string }) {
  const strings = useStrings();
  const [data, setData] = useState<GovernanceOverview | null>(null);
  const [failed, setFailed] = useState(false);
  const [sort, setSort] = useUrlSort(SORT_KEYS);
  const [lockedSort, setLockedSort] = useUrlSort(LOCKED_SORT_KEYS);
  const [profileId, setProfileId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await projectGovernanceApi.overview(projectId));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [projectId]);
  useLoadOnChange(load, [projectId]);

  const organisation = data?.organisation_changers ?? null;

  const columns: DirectoryColumn<OverviewRow>[] = [
    {
      key: "name", label: "Setting", sortable: true, minWidth: "11rem",
      render: (row) => <CellText lines={2}>{row.name}</CellText>,
    },
    { key: "area", label: "Area", sortable: true, optional: true, defaultHidden: true, render: (row) => OVERVIEW_AREA_LABEL[row.area] },
    { key: "summary", label: "What is set", sortable: true, minWidth: "14rem", render: (row) => <CellText lines={3}>{row.summary}</CellText> },
    {
      key: "source", label: "Set by", sortable: true, minWidth: "10rem", help: GOVERNANCE_HELP.overviewSource,
      render: (row) => <GovernanceSourceBadges sources={row.sources} onOpenProfile={setProfileId} />,
    },
    {
      key: "lock", label: "Lock", sortable: true, optional: true, minWidth: "10rem", help: GOVERNANCE_HELP.overviewLock,
      render: (row) =>
        row.locked_by.length === 0 ? (
          <span className="text-muted">Not locked</span>
        ) : (
          <span className="row" style={{ gap: "var(--space-2)", flexWrap: "nowrap", alignItems: "flex-start" }} data-stress-row>
            <Lock size={14} aria-hidden="true" style={{ flex: "none", marginTop: "0.2em" }} />
            <CellText lines={3} detail={lockText(row.locked_by)}>{`Enforced by ${row.locked_by.join(", ")}`}</CellText>
          </span>
        ),
    },
    {
      key: "changers", label: "Who can change it", sortable: true, optional: true, minWidth: "13rem", help: GOVERNANCE_HELP.overviewChangers,
      render: (row) => (
        <span className="stack" style={{ gap: "var(--space-1)", minWidth: 0 }}>
          <CellText lines={3} detail={`Right: ${row.changers.right}`}>{changersText(row.changers, row.can_change)}</CellText>
          {row.locked_by.length > 0 && organisation && (
            <CellText lines={2} className="text-muted" detail={`Right: ${organisation.right}`}>{`Enforced part: ${changersText(organisation)}`}</CellText>
          )}
        </span>
      ),
    },
  ];
  const shown = useOptionalColumns("project_governance_overview", columns, { empty: data?.rows.length === 0 });

  if (failed && !data) {
    return <LoadFailed message={strings.requestFailure.loadFailed("The governance settings")} onRetry={() => { setFailed(false); void load(); }} />;
  }
  if (!data) return <Spinner />;

  const lockedColumns: DirectoryColumn<OverviewLockedSetting>[] = [
    { key: "locked_name", label: "Locked setting", sortable: true, minWidth: "11rem", render: (row) => <CellText lines={2}>{row.name}</CellText> },
    { key: "locked_by", label: "Locked by", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.sources.join(", ")}</CellText> },
    { key: "locked_value", label: "Value held", sortable: true, minWidth: "10rem", render: (row) => <CellText lines={2}>{row.required}</CellText> },
  ];

  return (
    <div className="stack">
      <HeadingToolbar>
        {data.rows.some((row) => row.key === RULES_ROW && row.can_change) && (
          <Link className="btn" to={`${governanceRowPath(projectId, RULES_ROW)}?${ADD_PARAM}=rule`}>Add a rule for a record type</Link>
        )}
        {shown.chooser}
      </HeadingToolbar>
      {/* filter-not-needed: one row per governance setting, a fixed set */}
      <DirectoryTable
        ariaLabel="Governance settings of this project"
        columns={shown.columns}
        rows={sortRows(data.rows, sort, SORT_VALUES)}
        rowKey={(row) => row.key}
        rowHref={(row) => governanceRowPath(projectId, row.key)}
        sort={sort}
        onSort={(key) => setSort((current) => cycleSort(current, key as (typeof SORT_KEYS)[number]))}
        emptyState={<p className="text-muted">No governance setting is available for this project.</p>}
      />
      {data.locked_settings.length > 0 && (
        <HeadedSection
          title="Locked project settings"
          help="Project settings a profile requires to hold a value. The setting's own screen shows the lock and the profile that holds it; only a person who can change the profile can lift it."
          titleExtra={<Tooltip label="Locked by an Enforced or applied profile"><Lock size={14} aria-hidden="true" /></Tooltip>}
        >
          {/* filter-not-needed: the project settings a profile can lock, a fixed set */}
          <DirectoryTable
            ariaLabel="Project settings locked by a profile"
            columns={lockedColumns}
            rows={sortRows(data.locked_settings, lockedSort, LOCKED_SORT_VALUES)}
            rowKey={(row) => row.key}
            rowHref={() => governanceRowPath(projectId, "governance-configuration")}
            sort={lockedSort}
            onSort={(key) => setLockedSort((current) => cycleSort(current, key as (typeof LOCKED_SORT_KEYS)[number]))}
            emptyState={null}
          />
        </HeadedSection>
      )}
      {profileId !== null && <ProfilePolicyPanel projectId={projectId} profileId={profileId} onClose={() => setProfileId(null)} />}
    </div>
  );
}
