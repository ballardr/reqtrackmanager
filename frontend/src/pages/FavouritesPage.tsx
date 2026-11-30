import { Star } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/client";
import type { ProjectListItem, ProjectTreeNode } from "../api/types";
import { collapseProjectRoles, PROJECT_ROLE_LABEL } from "../api/types";
import { stageBadgeText } from "../utils/stageBadge";
import { LoadMoreButton } from "../components/LoadMoreButton";
import { ProjectHierarchyLabels } from "../components/ProjectHierarchyLabels";
import { ProjectTree } from "../components/ProjectTree";
import { Spinner } from "../components/Spinner";
import { TileCard, TileGrid } from "../components/TileCard";
import { useViewMode, ViewToggle } from "../components/ViewToggle";
import { useOrgLabelCapitalized } from "../context/BrandingContext";
import { useFavourites } from "../context/FavouritesContext";
import { useStrings } from "../context/TerminologyContext";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { Badge } from "../components/Badge";
import { useResetOnChange } from "../hooks/useResetOnChange";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { useRequestSequence } from "../hooks/useRequestSequence";

const PAGE_SIZE = 30;

/** Quick jump list, shown in the nav only when at least one active project is favourited (Layout.tsx).
 * It shares ProjectListPage's server-side pagination/search shape (`favorite_only` on `/projects`). */
export function FavouritesPage() {
  const strings = useStrings();
  const { showToast } = useToast();
  const { refreshFavourites } = useFavourites();
  const orgLabelCap = useOrgLabelCapitalized();
  const [projects, setProjects] = useState<ProjectListItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [viewMode, setViewMode] = useViewMode("favourites");
  // Hierarchical projects (docs/decisions.md) — same gating/tree-fetch
  // pattern as ProjectListPage, scoped to whichever org the favourited
  // projects with a hierarchy relationship belong to.
  const [treeNodes, setTreeNodes] = useState<ProjectTreeNode[] | null>(null);
  const hasHierarchy = (projects ?? []).some((p) => p.parent_project_id || p.children.length > 0);
  const treeOrgId = (projects ?? []).find((p) => p.parent_project_id || p.children.length > 0)?.organization_id ?? "";

  useEffect(() => {
    if (!hasHierarchy && viewMode === "tree") setViewMode("tiles");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasHierarchy]);

  useEffect(() => {
    if (viewMode !== "tree" || !treeOrgId) return;
    api.get<ProjectTreeNode[]>(`/api/v1/projects/tree?organization_id=${treeOrgId}`).then(setTreeNodes);
  }, [viewMode, treeOrgId]);

  function listParams(offset: number): URLSearchParams {
    const params = new URLSearchParams({
      archived: "false", favorite_only: "true", include_templates: "true", limit: String(PAGE_SIZE), offset: String(offset),
    });
    if (search) params.set("search", search);
    return params;
  }

  // A slower answer to an earlier search never replaces a newer one.
  const beginLoad = useRequestSequence();

  async function load(offset: number, append: boolean) {
    const isLatest = beginLoad();
    const page = await api.getPage<ProjectListItem>(`/api/v1/projects?${listParams(offset).toString()}`);
    if (!isLatest()) return;
    setProjects((prev) => (append && prev ? [...prev, ...page.items] : page.items));
    setTotal(page.total);
  }

  useResetOnChange([search], () => setProjects(null));
  useLoadOnChange(() => load(0, false), [search]);

  async function unfavorite(project: ProjectListItem) {
    try {
      await api.delete(`/api/v1/projects/${project.id}/favorite`);
      load(0, false);
      refreshFavourites();
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    }
  }

  return (
    <div className="stack">
      <h1 style={{ margin: 0 }}>{strings.nav.favourites}</h1>

      <div className="row" style={{ justifyContent: "space-between" }}>
        <input
          className="input"
          style={{ maxWidth: 280 }}
          placeholder={strings.projects.search}
          aria-label={strings.projects.search}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <ViewToggle mode={viewMode} onChange={setViewMode} showTreeOption={hasHierarchy} />
      </div>

      {viewMode === "tree" && hasHierarchy && (
        <div className="card">
          {!treeNodes && <Spinner />}
          {treeNodes && <ProjectTree nodes={treeNodes} />}
        </div>
      )}

      {viewMode !== "tree" && !projects && <Spinner />}
      {viewMode !== "tree" && projects && projects.length === 0 && <p className="text-muted">{strings.projects.empty}</p>}
      {viewMode !== "tree" && projects && projects.length > 0 && viewMode === "tiles" && (
        <TileGrid>
          {projects.map((p) => (
            <TileCard
              key={p.id}
              title={p.name}
              to={`/projects/${p.id}`}
              actions={
                <button
                  className="btn"
                  onClick={() => unfavorite(p)}
                  title={strings.projects.unfavorite}
                  aria-label={strings.projects.unfavorite}
                >
                  <Star fill="currentColor" />
                </button>
              }
            >
              <div className="text-muted" style={{ fontSize: "0.8rem" }}>{p.organization_name}</div>
              <ProjectHierarchyLabels project={p} />
              {p.current_stage_name && (
                <Badge>
                  {stageBadgeText(p.current_stage_name, p.current_stage_phase_name)}
                </Badge>
              )}
              <p className="text-muted" style={{ margin: 0, flex: 1 }}>
                {p.summary || "—"}
              </p>
              <div className="text-muted" style={{ fontSize: "0.85rem" }}>
                {strings.projects.roles}: {collapseProjectRoles(p.my_roles).map((r) => PROJECT_ROLE_LABEL[r]).join(", ") || "—"}
              </div>
              <div className="text-muted" style={{ fontSize: "0.85rem" }}>
                {strings.projects.requirementCount}: {p.requirement_count}
              </div>
            </TileCard>
          ))}
        </TileGrid>
      )}
      {viewMode !== "tree" && projects && projects.length > 0 && viewMode === "list" && (
        <div className="card" style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                <th />
                <th>Name</th>
                <th>{strings.projects.organisation(orgLabelCap)}</th>
                <th>{strings.projects.stage}</th>
                <th>{strings.projects.roles}</th>
                <th>{strings.projects.requirementCount}</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.id}>
                  <td>
                    <button
                      className="btn"
                      onClick={() => unfavorite(p)}
                      title={strings.projects.unfavorite}
                      aria-label={strings.projects.unfavorite}
                    >
                      <Star fill="currentColor" />
                    </button>
                  </td>
                  <td>
                    <Link to={`/projects/${p.id}`}>{p.name}</Link>
                    <div className="text-muted" style={{ fontSize: "0.85rem" }}>
                      {p.summary || "—"}
                    </div>
                    <ProjectHierarchyLabels project={p} />
                  </td>
                  <td className="text-muted">{p.organization_name}</td>
                  <td>
                    {p.current_stage_name && (
                      <Badge>{stageBadgeText(p.current_stage_name, p.current_stage_phase_name)}</Badge>
                    )}
                  </td>
                  <td className="text-muted">{collapseProjectRoles(p.my_roles).map((r) => PROJECT_ROLE_LABEL[r]).join(", ") || "—"}</td>
                  <td className="text-muted">{p.requirement_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {viewMode !== "tree" && projects && (
        <LoadMoreButton loaded={projects.length} total={total} onClick={() => load(projects.length, true)} />
      )}
    </div>
  );
}
