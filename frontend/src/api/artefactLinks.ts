/**
 * Module: api/artefactLinks
 *
 * Types and calls for the generic artefact link endpoints
 * (`/projects/{id}/artefacts/{type}/{id}/...`) behind the shared Links panel:
 * the link graph around one artefact, the link types usable from it, the
 * records a link could point at (a bounded search, optionally narrowed by a
 * record type's browse levels), those levels themselves, the projects a link
 * may reach (itself, its ancestors and descendants), and creating or removing
 * a link.
 *
 * Every function takes the page artefact's project; the server authorises each
 * end in its own project, so nothing here decides what a user may see.
 */
import { api } from "./client";
import { notifyRecordRelationsChanged } from "./recordChanges";

export type LinkFlow = "none" | "forward_is_upstream" | "forward_is_downstream";
export type LinkGraphFlow = "upstream" | "downstream" | "related";
export type LinkOrientation = "outgoing" | "incoming";

export interface LinkGraphNode {
  type: string;
  id: string;
  type_label: string;
  label: string;
  status: string | null;
  is_ended: boolean;
  depth: number;
  project_id: string | null;
  project_name: string | null;
  /** The owning project's code, which qualifies `label`'s record code outside the page's own project. */
  project_code?: string | null;
  /** Set for a record the organisation owns (no project): qualifies its code as `ACME-PER-001`. */
  organization_code?: string | null;
}

/** Why a link is marked for review: the record at its other end left force (`services/link_review.py`). */
export type LinkReviewKind = "withdrawn" | "rejected" | "abandoned";

/** The mark on a link whose other record left force; it stays until a person confirms, replaces or removes the link. */
export interface LinkReviewMark {
  kind: LinkReviewKind;
  /** The state the record entered (its own key). */
  state: string;
  marked_at: string;
  /** Which end of the edge left force: `from` (the page record) or `to`. */
  ended_side: "from" | "to";
  /** The record that replaced a Superseded one, named only when the viewer may open it. */
  successor_type?: string | null;
  successor_id?: string | null;
  successor_label?: string | null;
}

export interface LinkGraphEdge {
  id: string;
  from_type: string;
  from_id: string;
  to_type: string;
  to_id: string;
  link_type_id: string | null;
  phrase: string | null;
  flow: LinkGraphFlow;
  outgoing: boolean;
  cross_project: boolean;
  nesting_permitted: boolean;
  dedicated: boolean;
  /** Why the link exists when it was not authored directly (a carried-over link: "Copied from REQ-001"). */
  note?: string | null;
  /** What the module that keeps a dedicated link says about it (the lanes a record is the actor of). */
  detail?: string | null;
  /** Set while the record at the other end has left force and nobody has handled the link. */
  review?: LinkReviewMark | null;
}

export interface LinkGraph {
  root: LinkGraphNode;
  nodes: LinkGraphNode[];
  edges: LinkGraphEdge[];
  truncated: boolean;
  hidden_count: number;
  unavailable_count: number;
  /** The caller may add and remove links on the root now: `link`/`manage` (any state), or a
   * stakeholder, project administrator or manager role while the record is not approved. */
  can_link: boolean;
  /** The caller may link the root at all, including by proposing a link on a change request once it is approved. */
  can_propose: boolean;
  /** Why `can_link` is false: `approved` (a default role and an approved requirement) or `permission` (no right to link the type). */
  link_blocked_by?: "approved" | "permission" | null;
  /** Links of the root marked for review, including those to records the viewer cannot open. */
  review_count?: number;
  /** Of `review_count`, how many point to a record the viewer cannot open (named by nothing). */
  hidden_review_count?: number;
}

export interface ArtefactTypeRef {
  type: string;
  label: string;
}

/** A record type at the other end of a link option; `can_create` is the server's answer for the signed-in person. */
export interface ArtefactLinkOtherType extends ArtefactTypeRef {
  can_create: boolean;
}

export interface ArtefactLinkTypeOption {
  link_type_id: string;
  forward_name: string;
  reverse_name: string;
  flow: LinkFlow;
  nesting_scope: string;
  direction: LinkOrientation;
  phrase: string;
  other_types: ArtefactLinkOtherType[];
}

export interface ArtefactLinkCandidate {
  type: string;
  id: string;
  type_label: string;
  label: string;
  status: string | null;
  project_id: string | null;
}

export interface ArtefactLinkCandidates {
  items: ArtefactLinkCandidate[];
  truncated: boolean;
}

/** One choice at a browse level (a standard, a version, a status, a component). */
export interface ArtefactLinkBrowseOption {
  id: string;
  label: string;
}

/** The next level of a record type's scoped finder, with the options the earlier choices leave. */
export interface ArtefactLinkBrowseStep {
  key: string;
  label: string;
  options: ArtefactLinkBrowseOption[];
  truncated: boolean;
}

/** What narrows a finder read: the record type, the project, the chosen browse options and the text. */
export interface ArtefactLinkFinderParams {
  /** Omit to search every record type (needs 2+ characters of `query`). */
  otherType?: string;
  otherProjectId?: string;
  /** `{level key: option id}` chosen so far, in level order. */
  selected?: Array<[string, string]>;
  query?: string;
}

export interface LinkCandidateProject {
  id: string;
  name: string;
  relation: "same" | "ancestor" | "descendant";
  distance: number;
  label: string;
  is_archived: boolean;
}

export interface LinkCandidateProjects {
  items: LinkCandidateProject[];
  truncated: boolean;
}

export interface NewArtefactLink {
  link_type_id: string;
  direction: LinkOrientation;
  other_type: string;
  other_id: string;
  other_project_id?: string;
}

/** A link chosen in the "Add a link" dialog but not created, with what is needed to show it:
 * the rows of a change request's proposed links before the request is submitted. */
export interface CollectedLink extends NewArtefactLink {
  /** The relationship as the page record reads it ("Depends on"). */
  phrase: string;
  otherLabel: string;
  otherTypeLabel: string;
  /** The label of the other record's {project}, when it is not the page record's own. */
  otherProjectLabel?: string;
}

/** The id that stands for a record not created yet (the requirement a new-requirement
 * change request would create); the finder reads accept it, writes never do. */
export const DRAFT_ARTEFACT_ID = "00000000-0000-0000-0000-000000000000";

/** The calls the Links panel makes; injectable so stories need no network. */
export interface ArtefactLinksApi {
  /** The link graph around a record, `depth` hops out (1 by default; the server allows up to 3). */
  graph(projectId: string, type: string, id: string, depth?: number): Promise<LinkGraph>;
  options(
    projectId: string, type: string, id: string, params?: { otherType?: string; otherProjectId?: string },
  ): Promise<ArtefactLinkTypeOption[]>;
  candidates(projectId: string, type: string, id: string, params: ArtefactLinkFinderParams): Promise<ArtefactLinkCandidates>;
  /** The next browse level of `params.otherType` given `params.selected`, or `null` when the chain is complete. */
  browse(
    projectId: string, type: string, id: string, params: ArtefactLinkFinderParams & { otherType: string },
  ): Promise<ArtefactLinkBrowseStep | null>;
  projects(projectId: string): Promise<LinkCandidateProjects>;
  create(projectId: string, type: string, id: string, link: NewArtefactLink): Promise<void>;
  /** Creates every link or none (a create form's quick-link chips); a refusal names which link failed. */
  createMany(projectId: string, type: string, id: string, links: NewArtefactLink[]): Promise<void>;
  remove(projectId: string, type: string, id: string, linkId: string): Promise<void>;
  /** Confirms a carried-over link: removes its note, so it counts as a link a person stands behind. */
  confirm(projectId: string, type: string, id: string, linkId: string): Promise<void>;
  /** Asks the people who hold the Link permission to remove or confirm a link the caller may not change. */
  requestChange(projectId: string, type: string, id: string, linkId: string, request: LinkChangeRequest): Promise<void>;
  /** Replaces a link marked for review with a link of the same type and direction to another record. */
  replace(projectId: string, type: string, id: string, linkId: string, other: ReplacementLink): Promise<void>;
}

/** What a request to the Link holders asks and why. */
export interface LinkChangeRequest {
  action: "remove" | "confirm";
  reason: string;
}

/** The record a link marked for review is pointed at instead. */
export interface ReplacementLink {
  other_type: string;
  other_id: string;
  other_project_id?: string;
}

function base(projectId: string, type: string, id: string): string {
  return `/api/v1/projects/${projectId}/artefacts/${encodeURIComponent(type)}/${id}`;
}

function query(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value) search.set(key, value);
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** `level:option,level:option`, the wire form of the browse choices made so far. */
function selectedParam(selected: Array<[string, string]> | undefined): string | undefined {
  return selected && selected.length > 0 ? selected.map(([key, option]) => `${key}:${option}`).join(",") : undefined;
}

/** The live implementation of {@link ArtefactLinksApi}. */
export const artefactLinksApi: ArtefactLinksApi = {
  graph: (projectId, type, id, depth = 1) =>
    api.get<LinkGraph>(`${base(projectId, type, id)}/link-graph?depth=${depth}&direction=both`),
  options: (projectId, type, id, params = {}) =>
    api.get<ArtefactLinkTypeOption[]>(
      `${base(projectId, type, id)}/link-types${query({ other_type: params.otherType, other_project_id: params.otherProjectId })}`,
    ),
  candidates: (projectId, type, id, params) =>
    api.get<ArtefactLinkCandidates>(
      `${base(projectId, type, id)}/link-candidates${query({
        other_type: params.otherType, other_project_id: params.otherProjectId, selected: selectedParam(params.selected),
        q: params.query,
      })}`,
    ),
  browse: (projectId, type, id, params) =>
    api.get<ArtefactLinkBrowseStep | null>(
      `${base(projectId, type, id)}/link-browse${query({
        other_type: params.otherType, other_project_id: params.otherProjectId, selected: selectedParam(params.selected),
        q: params.query,
      })}`,
    ),
  projects: (projectId) => api.get<LinkCandidateProjects>(`/api/v1/projects/${projectId}/link-candidate-projects`),
  create: async (projectId, type, id, link) => {
    await api.post(`${base(projectId, type, id)}/links`, link);
    notifyRecordRelationsChanged();
  },
  createMany: async (projectId, type, id, links) => {
    await api.post(`${base(projectId, type, id)}/links/bulk`, { links });
    notifyRecordRelationsChanged();
  },
  remove: async (projectId, type, id, linkId) => {
    await api.delete(`${base(projectId, type, id)}/links/${linkId}`);
    notifyRecordRelationsChanged();
  },
  confirm: async (projectId, type, id, linkId) => {
    await api.post(`${base(projectId, type, id)}/links/${linkId}/confirm`);
    notifyRecordRelationsChanged();
  },
  requestChange: async (projectId, type, id, linkId, request) => {
    await api.post(`${base(projectId, type, id)}/links/${linkId}/request`, request);
  },
  replace: async (projectId, type, id, linkId, other) => {
    await api.post(`${base(projectId, type, id)}/links/${linkId}/replace`, other);
    notifyRecordRelationsChanged();
  },
};

/** Something an approver should know before approving a record. It never stops the approval. */
export interface ApprovalAdvisory {
  code: string;
  text: string;
  /** The record it is about, when it is about one. */
  record_type: string | null;
  record_id: string | null;
  project_id: string | null;
}

/** What an approver should know before approving the record; empty for most. */
export function getApprovalAdvisories(projectId: string, artefactType: string, recordId: string): Promise<ApprovalAdvisory[]> {
  return api.get<ApprovalAdvisory[]>(`/api/v1/projects/${projectId}/artefacts/${artefactType}/${recordId}/approval-advisories`);
}
