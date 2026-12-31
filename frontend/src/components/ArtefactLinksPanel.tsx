/**
 * Module: components/ArtefactLinksPanel
 *
 * The one Links panel every artefact detail page shows in `DetailLayout`'s aside: the record's direct links grouped
 * by the type at the other end, each phrased by its link type, with where it lives, its status and whether it is
 * archived; an "Add link" dialog and a remove action for those who may change links, and a "Confirm link" action on
 * a carried-over link (one with a note) or on a link marked for review (the record at its other end left force), which can
 * also be replaced, by the Superseded record's successor in one step or by any record the finder offers. Link kinds come from the
 * server (`link-types`, restriction- and rule-filtered), so a new type needs no change here; dedicated actions
 * (Supersede) come from the page through `actions`.
 *
 * - Loads the depth-1 link graph (`artefactLinksApi.graph`); the server hides what the user may not see and counts
 *   it. Links to other projects carry a badge; a link its type no longer permits is flagged, not hidden.
 * - "Add link" is a menu: link an existing record or, where another module can create one (`CreateLinkedRecord`),
 *   create and link in one step. Trace opens in a modal. Removal needs Tier-1 confirmation, or goes through a change
 *   request when links are locked (`changeRequest`). `projectId` is undefined for an organisation-owned record,
 *   which shows a note instead of an add control. Statuses use `getArtefactStatusLabel` (no label, no badge).
 * - `compact` is the variant inside another record's card; `hideLinkedTypes` omits types the page already shows.
 *   A group is a record type (chevron, count when more than one link or collapsed; `collapsedTypes` starts them
 *   collapsed). Relationship labels are off by default; "View options" toggles them, remembered per viewer.
 * - A search box (`filterLabel`) narrows the links by record title, type and relationship. It appears once the
 *   panel is taller than the window, so a short list stays uncluttered, and stays for the visit.
 * - `api` is injectable so stories and tests need no network.
 */
import { Check, ChevronDown, ChevronRight, FilePlus, GitBranch, Link2, Plus, Replace, Send, SlidersHorizontal, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { artefactLinksApi, type ArtefactLinksApi, type LinkGraph, type LinkGraphEdge, type LinkGraphNode } from "../api/artefactLinks";
import { useRecordRelationsVersion } from "../api/recordChanges";
import { useStrings } from "../context/TerminologyContext";
import { useCreatableRecordTypes } from "../hooks/useCreatableRecordTypes";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { ActionMenu, type ActionMenuItem } from "./ActionMenu";
import { AddPopoverButton } from "./AddPopoverButton";
import { AddArtefactLinkModal, type LinksChangeRequestMode } from "./AddArtefactLinkModal";
import { ConfirmDialog } from "./ConfirmDialog";
import { CreateLinkedRecordDialog } from "./CreateLinkedRecord";
import { ItemRow } from "./ItemRow";
import { LinkedRecordSummary } from "./LinkedRecordSummary";
import { LinkTraceModal } from "./LinkTraceModal";
import { MenuButton } from "./MenuButton";
import { useInDetailAside } from "./detailAsideContext";
import { TextAreaField, TextField } from "./FormFields";
import { LinkChangeRequestDialog } from "./LinkChangeRequestDialog";
import { Tooltip } from "./Tooltip";

export type { LinksChangeRequestMode } from "./AddArtefactLinkModal";

const RELATIONSHIPS_KEY = "reqtrack.links.showRelationships";

/** The viewer's remembered "show relationships" choice; absent or unreadable storage means hidden. */
function readStoredRelationships(): boolean {
  try {
    return localStorage.getItem(RELATIONSHIPS_KEY) === "1";
  } catch {
    return false;
  }
}

function storeRelationships(show: boolean): void {
  try {
    localStorage.setItem(RELATIONSHIPS_KEY, show ? "1" : "0");
  } catch {
    // Storage can be blocked; the choice then lasts for this panel only.
  }
}

interface LinkRow {
  edge: LinkGraphEdge;
  node: LinkGraphNode;
}

export function ArtefactLinksPanel({
  projectId,
  artefactType,
  artefactId,
  refreshToken = 0,
  onChanged,
  actions,
  changeRequest,
  hideStructuralLinks = false,
  compact = false,
  hideLinkedTypes,
  collapsedTypes,
  showRelationships: showRelationshipsDefault,
  api = artefactLinksApi,
}: {
  /** The project the page is in; `undefined` for an organisation-owned record. */
  projectId: string | undefined;
  /** The registered artefact type of the page's record (`"decision"`, `"requirement"`, …). */
  artefactType: string;
  artefactId: string;
  /** Change to make the panel reload (e.g. after the page changed something that affects links). */
  refreshToken?: number;
  /** Called after a link is added or removed, so the page can refresh anything derived from links. */
  onChanged?: () => void;
  /** Page-supplied controls shown beside "Add link" (e.g. a Supersede action). A function
   * receives `reload`, to refresh the panel after the control changed a link. */
  actions?: ReactNode | ((controls: { reload: () => void }) => ReactNode);
  /** Set when link changes must go through a change request (approved requirement, locked project). */
  changeRequest?: LinksChangeRequestMode;
  /** Leave out untyped structural links (an action's membership of a requirement) for a page that
   * already lists them in a section of its own, so the same record is not shown twice. */
  hideStructuralLinks?: boolean;
  /** Render without card chrome, with a caption-sized title and icon buttons, for a panel inside another card. */
  compact?: boolean;
  /** Artefact types whose links are left out of the list (still part of the trace). */
  hideLinkedTypes?: readonly string[];
  /** Artefact types whose group starts collapsed; opening or closing a group is the viewer's choice from then on. */
  collapsedTypes?: readonly string[];
  /** Start with the relationship labels shown (default: the viewer's remembered choice, else hidden). */
  showRelationships?: boolean;
  api?: ArtefactLinksApi;
}) {
  const strings = useStrings();
  const { showToast } = useToast();
  // Inside a detail page's aside the card and the title belong to the aside (its tab strip), not to this panel.
  const inAside = useInDetailAside();
  const [graph, setGraph] = useState<LinkGraph | null>(null);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  // A link made elsewhere on the page (a withdrawal that names a successor) changes this panel's rows.
  const relationsVersion = useRecordRelationsVersion();
  const [adding, setAdding] = useState(false);
  const [creating, setCreating] = useState(false);
  const [tracing, setTracing] = useState(false);
  const [removing, setRemoving] = useState<LinkRow | null>(null);
  const [replacing, setReplacing] = useState<LinkRow | null>(null);
  const [removeReason, setRemoveReason] = useState("");
  const [asking, setAsking] = useState<{ row: LinkRow; action: "remove" | "confirm" } | null>(null);
  // The viewer's explicit open/close per record type; a type not in here follows `collapsedTypes`.
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  // View options. `compact` is a per-panel default the viewer can flip; the relationship choice is remembered.
  const [compactView, setCompactView] = useState(compact);
  const [showRelationships, setShowRelationships] = useState(showRelationshipsDefault ?? readStoredRelationships());
  const [query, setQuery] = useState("");
  // Whether the panel (without its search box) has been taller than the window, which is when searching it is useful.
  // It is kept for the record's visit, so narrowing the list does not remove the box being typed in.
  const [tall, setTall] = useState(false);
  const panelRef = useRef<HTMLElement>(null);
  const searchRef = useRef<HTMLDivElement>(null);
  function chooseRelationships(next: boolean) {
    setShowRelationships(next);
    storeRelationships(next);
  }

  useEffect(() => {
    if (!projectId) return;
    let active = true;
    api.graph(projectId, artefactType, artefactId)
      .then((result) => {
        if (!active) return;
        setGraph(result);
        setFailed(false);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [api, projectId, artefactType, artefactId, refreshToken, reload, relationsVersion]);

  useEffect(() => {
    const panel = panelRef.current;
    if (!panel) return;
    const measure = () => {
      if (panel.offsetHeight - (searchRef.current?.offsetHeight ?? 0) > window.innerHeight) setTall(true);
    };
    setTall(false);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(panel);
    window.addEventListener("resize", measure);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [projectId, artefactType, artefactId]);

  // Creating needs a project, the right to link and plain links (a locked record would have to propose the new record).
  const mayCreate = !!projectId && !changeRequest && (graph?.can_link ?? false);
  const creatable = useCreatableRecordTypes(projectId ?? "", artefactType, artefactId, api, mayCreate);

  const needle = query.trim().toLowerCase();
  const groups = useMemo(() => {
    if (!graph) return [];
    const nodes = new Map(graph.nodes.map((n) => [`${n.type}:${n.id}`, n]));
    const byLabel = new Map<string, LinkRow[]>();
    const typeOf = new Map<string, string>();
    for (const edge of graph.edges) {
      if (hideStructuralLinks && edge.link_type_id === null) continue;
      const node = nodes.get(`${edge.to_type}:${edge.to_id}`);
      if (!node || hideLinkedTypes?.includes(node.type)) continue;
      if (needle && ![node.label, node.type_label, edge.phrase ?? ""].some((text) => text.toLowerCase().includes(needle))) continue;
      byLabel.set(node.type_label, [...(byLabel.get(node.type_label) ?? []), { edge, node }]);
      typeOf.set(node.type_label, node.type);
    }
    return [...byLabel]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([label, rows]) => {
        const sorted = rows.sort(
          (a, b) => (a.edge.phrase ?? "").localeCompare(b.edge.phrase ?? "") || a.node.label.localeCompare(b.node.label),
        );
        // The rows of one relationship, in order, under one label.
        const phrases: { phrase: string | null; rows: LinkRow[] }[] = [];
        for (const row of sorted) {
          const last = phrases[phrases.length - 1];
          if (last && last.phrase === row.edge.phrase) last.rows.push(row);
          else phrases.push({ phrase: row.edge.phrase, rows: [row] });
        }
        return { label, type: typeOf.get(label) ?? label, rows: sorted, phrases };
      });
  }, [graph, hideStructuralLinks, hideLinkedTypes, needle]);

  function changed() {
    setReload((n) => n + 1);
    onChanged?.();
  }

  // Confirming changes no link, so it needs the direct right to link even where changes go through a change request.
  async function confirmLink(row: LinkRow) {
    if (!projectId) return;
    try {
      await api.confirm(projectId, artefactType, artefactId, row.edge.id);
      showToast(strings.artefactLinks.confirmed);
      changed();
    } catch (err) {
      showToast(toErrorMessage(err, strings.artefactLinks.confirmFailed), "error");
    }
  }

  // A person who may not change the link asks the people who may; nothing about the link changes.
  async function sendRequest(row: LinkRow, action: "remove" | "confirm", reason: string) {
    if (!projectId) return;
    try {
      await api.requestChange(projectId, artefactType, artefactId, row.edge.id, { action, reason });
      setAsking(null);
      showToast(strings.artefactLinks.requestSent);
    } catch (err) {
      showToast(toErrorMessage(err, strings.artefactLinks.requestFailed), "error");
    }
  }

  // The successor of a Superseded record takes the link's place in one step.
  async function replaceWithSuccessor(row: LinkRow) {
    const review = row.edge.review;
    if (!projectId || !review?.successor_type || !review.successor_id) return;
    try {
      await api.replace(projectId, artefactType, artefactId, row.edge.id, {
        other_type: review.successor_type, other_id: review.successor_id,
      });
      showToast(strings.artefactLinks.replaced);
      changed();
    } catch (err) {
      showToast(toErrorMessage(err, strings.artefactLinks.replaceFailed), "error");
    }
  }

  async function removeLink(row: LinkRow) {
    if (!projectId) return;
    const reason = removeReason.trim();
    setRemoving(null);
    try {
      if (changeRequest) {
        await changeRequest.onProposeRemove(row.edge.id, reason);
      } else {
        await api.remove(projectId, artefactType, artefactId, row.edge.id);
        showToast(strings.artefactLinks.removed);
      }
      changed();
    } catch (err) {
      showToast(toErrorMessage(err, strings.artefactLinks.removeFailed), "error");
    }
  }

  if (!projectId) {
    return (
      <section className={compactView ? "stack artefact-links--compact" : inAside ? "stack" : "card stack"} aria-label={strings.artefactLinks.title}>
        {!inAside && <h2 className="artefact-links__title">{strings.artefactLinks.title}</h2>}
        <p className="text-muted" style={{ margin: 0 }}>{strings.artefactLinks.orgScopedNote}</p>
        {actions && <div className="row">{typeof actions === "function" ? actions({ reload: changed }) : actions}</div>}
      </section>
    );
  }

  // Changing links on a locked record goes through a change request, which anyone allowed to link it at all may propose.
  const canLink = (changeRequest ? graph?.can_propose : graph?.can_link) ?? false;
  // A person who cannot change a link directly asks the people who can. A removal that a change request already
  // carries is not asked; confirming is never part of a change request, so it is always asked.
  const requestFor = (row: LinkRow): LinkRequestOptions | undefined => {
    if (!graph || graph.can_link) return undefined;
    const confirmable = !!(row.edge.note || row.edge.review);
    const removable = !canLink && !row.edge.dedicated;
    if (!confirmable && !removable) return undefined;
    return {
      blockedBy: graph.link_blocked_by ?? "permission",
      onRemoval: removable ? () => setAsking({ row, action: "remove" }) : undefined,
      onConfirmation: confirmable ? () => setAsking({ row, action: "confirm" }) : undefined,
    };
  };
  const addItems = [
    { key: "existing", label: strings.artefactLinks.linkExisting, icon: <Link2 aria-hidden="true" />, onSelect: () => setAdding(true) },
    { key: "new", label: strings.artefactLinks.createNewRecord, icon: <FilePlus aria-hidden="true" />, onSelect: () => setCreating(true) },
  ];
  const viewOptions = (
    <AddPopoverButton label={strings.artefactLinks.viewOptions} icon={SlidersHorizontal} size={compactView ? "sm" : "md"}>
      {() => (
        <div className="stack" style={{ gap: "var(--space-3)" }}>
          <label className="checkbox-label">
            <input type="checkbox" aria-label={strings.artefactLinks.viewCompact} checked={compactView} onChange={(e) => setCompactView(e.target.checked)} />
            <span>{strings.artefactLinks.viewCompact}</span>
          </label>
          <label className="checkbox-label">
            <input type="checkbox" aria-label={strings.artefactLinks.viewRelationships} checked={showRelationships} onChange={(e) => chooseRelationships(e.target.checked)} />
            <span className="stack" style={{ gap: "0.15rem" }}>
              <span>{strings.artefactLinks.viewRelationships}</span>
              <span className="text-muted" style={{ fontSize: "0.78rem" }}>{strings.artefactLinks.viewRelationshipsHint}</span>
            </span>
          </label>
        </div>
      )}
    </AddPopoverButton>
  );
  return (
    <section ref={panelRef} id={`record-links-${artefactId}`} tabIndex={-1} className={compactView ? "stack artefact-links--compact" : inAside ? "stack" : "card stack"} aria-label={strings.artefactLinks.title}>
      <div className={`row artefact-links__header${inAside ? " artefact-links__header--untitled" : ""}`}>
        {!inAside && <h2 className="artefact-links__title">{strings.artefactLinks.title}</h2>}
        {/* One structure and one order for both layouts (Add, Trace, then View options at the end), so the
            buttons do not move when the layout flips and the View options popover stays open. */}
        <div className="row artefact-links__buttons">
          {canLink && (
            creatable.length > 0 ? (
              // The same "Add link" button, as a menu of the two ways to add one.
              compactView ? (
                <ActionMenu
                  triggerLabel={strings.artefactLinks.addLink} icon={<Plus aria-hidden="true" />} size="sm" items={addItems}
                />
              ) : (
                <MenuButton
                  primary label={<><Plus aria-hidden="true" /> {strings.artefactLinks.addLink}</>}
                  menuLabel={strings.artefactLinks.addLink} items={addItems}
                />
              )
            ) : compactView ? (
              <Tooltip label={strings.artefactLinks.addLink}>
                <button
                  className="btn btn-sm btn-icon" aria-label={strings.artefactLinks.addLink}
                  aria-haspopup="dialog" onClick={() => setAdding(true)}
                >
                  <Plus aria-hidden="true" />
                </button>
              </Tooltip>
            ) : (
              <button className="btn btn-primary" onClick={() => setAdding(true)}>
                <Plus /> {strings.artefactLinks.addLink}
              </button>
            )
          )}
          {(compactView ? graph !== null : groups.length > 0) && (
            compactView ? (
              <Tooltip label={strings.artefactLinks.traceButton}>
                <button
                  className="btn btn-sm btn-icon" aria-label={strings.artefactLinks.traceButton}
                  aria-haspopup="dialog" onClick={() => setTracing(true)}
                >
                  <GitBranch aria-hidden="true" />
                </button>
              </Tooltip>
            ) : (
              <button className="btn" onClick={() => setTracing(true)}>
                <GitBranch /> {strings.artefactLinks.traceButton}
              </button>
            )
          )}
          {viewOptions}
        </div>
      </div>
      {actions && canLink && (
        <div className="row artefact-links__actions">
          {typeof actions === "function" ? actions({ reload: changed }) : actions}
        </div>
      )}

      {(tall || query !== "") && graph !== null && (
        <div ref={searchRef}>
          <TextField
            label={strings.artefactLinks.filterLabel} helpNotNeeded value={query} onChange={setQuery}
            placeholder={strings.artefactLinks.filterPlaceholder}
          />
        </div>
      )}

      {failed ? (
        <p className="text-muted" style={{ margin: 0 }}>{strings.artefactLinks.loadError}</p>
      ) : graph === null ? (
        <p className="text-muted" style={{ margin: 0 }}>{strings.artefactLinks.loading}</p>
      ) : groups.length === 0 ? (
        <p className="text-muted" style={{ margin: 0 }}>{needle ? strings.artefactLinks.searchNone : strings.artefactLinks.none}</p>
      ) : (
        groups.map((group) => {
          const isCollapsed = collapsed[group.type] ?? (collapsedTypes?.includes(group.type) ?? false);
          const listId = `artefact-links-${artefactId}-${group.type}`;
          return (
            <div key={group.label} className="stack" style={{ gap: "var(--space-2)" }}>
              <div className="row artefact-links__group-row">
                <h3 className="artefact-links__group">
                  <button
                    type="button" className="artefact-links__toggle" aria-expanded={!isCollapsed} aria-controls={listId}
                    onClick={() => setCollapsed((current) => ({ ...current, [group.type]: !isCollapsed }))}
                  >
                    {isCollapsed ? <ChevronRight size={14} aria-hidden="true" /> : <ChevronDown size={14} aria-hidden="true" />}
                    {group.label}
                  </button>
                </h3>
                {(group.rows.length > 1 || isCollapsed) && (
                  <span className="artefact-links__count" aria-label={strings.artefactLinks.groupCount(group.rows.length)}>{group.rows.length}</span>
                )}
              </div>
              <div id={listId} className="stack artefact-links__phrases" hidden={isCollapsed}>
                {(showRelationships ? group.phrases : [{ phrase: null, rows: [...group.rows].sort((a, b) => a.node.label.localeCompare(b.node.label)) }]).map((entry) => (
                  <div key={entry.phrase ?? ""} className="stack artefact-links__phrase">
                    {showRelationships && (
                      <span className="artefact-links__phrase-label">
                        {entry.phrase ?? strings.artefactLinks.untyped}
                        {entry.rows.length > 1 && <span className="artefact-links__count" aria-label={strings.artefactLinks.groupCount(entry.rows.length)}>{entry.rows.length}</span>}
                      </span>
                    )}
                    <ul className="artefact-links__list">
                      {entry.rows.map((row) => (
                        <LinkRowView
                          key={row.edge.id}
                          row={row}
                          currentProjectId={projectId}
                          canRemove={canLink && !row.edge.dedicated}
                          onRemove={() => {
                            setRemoveReason("");
                            setRemoving(row);
                          }}
                          onConfirm={graph.can_link && (row.edge.note || row.edge.review) ? () => void confirmLink(row) : undefined}
                          request={requestFor(row)}
                          onReplace={graph.can_link && row.edge.review && !changeRequest ? () => setReplacing(row) : undefined}
                          onReplaceWithSuccessor={
                            graph.can_link && row.edge.review?.successor_id && !changeRequest ? () => void replaceWithSuccessor(row) : undefined
                          }
                        />
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </div>
          );
        })
      )}
      {graph && graph.hidden_count > 0 && (
        <p className="text-muted artefact-links__note">{strings.artefactLinks.hiddenNote(graph.hidden_count)}</p>
      )}
      {graph && graph.unavailable_count > 0 && (
        <p className="text-muted artefact-links__note">{strings.artefactLinks.unavailableNote(graph.unavailable_count)}</p>
      )}
      {graph && (graph.hidden_review_count ?? 0) > 0 && (
        <p className="text-muted artefact-links__note">{strings.artefactLinks.hiddenReviewNote(graph.hidden_review_count ?? 0)}</p>
      )}
      {graph?.truncated && <p className="text-muted artefact-links__note">{strings.artefactLinks.truncatedNote}</p>}

      {adding && (
        <AddArtefactLinkModal
          projectId={projectId}
          artefactType={artefactType}
          artefactId={artefactId}
          api={api}
          changeRequest={changeRequest}
          onAdded={() => {
            setAdding(false);
            changed();
          }}
          onClose={() => setAdding(false)}
        />
      )}
      {replacing && replacing.edge.review && (
        <AddArtefactLinkModal
          projectId={projectId}
          artefactType={artefactType}
          artefactId={artefactId}
          api={api}
          replace={{ edge: replacing.edge }}
          onAdded={() => {
            setReplacing(null);
            changed();
          }}
          onClose={() => setReplacing(null)}
        />
      )}
      {creating && creatable.length > 0 && (
        <CreateLinkedRecordDialog
          projectId={projectId} artefactType={artefactType} artefactId={artefactId} types={creatable} api={api}
          onLinked={changed} onClose={() => setCreating(false)}
        />
      )}
      {tracing && graph && (
        <LinkTraceModal
          projectId={projectId}
          artefactType={artefactType}
          artefactId={artefactId}
          rootLabel={graph.root.label}
          api={api}
          onClose={() => setTracing(false)}
        />
      )}
      {asking && (
        <LinkChangeRequestDialog
          action={asking.action} onClose={() => setAsking(null)}
          onSubmit={(reason) => sendRequest(asking.row, asking.action, reason)}
        />
      )}
      {removing && (
        <ConfirmDialog
          title={strings.artefactLinks.removeTitle}
          message={
            changeRequest ? (
              <span className="stack" style={{ gap: "var(--space-3)" }}>
                <span>{strings.artefactLinks.removeConfirmViaChangeRequest}</span>
                <TextAreaField plainText="A link's reason is one line shown beside the link" helpNotNeeded
                  label={strings.artefactLinks.reasonLabel}
                  value={removeReason}
                  onChange={setRemoveReason}
                  rows={2}
                />
              </span>
            ) : (
              strings.artefactLinks.removeConfirm
            )
          }
          confirmLabel={changeRequest ? strings.artefactLinks.removeActionViaChangeRequest : strings.artefactLinks.removeAction}
          confirmDisabled={!!changeRequest && !removeReason.trim()}
          onConfirm={() => void removeLink(removing)}
          onCancel={() => setRemoving(null)}
        />
      )}
    </section>
  );
}

/** What a person who cannot change a link may ask of the people who can: why it is unavailable to them, and the requests offered. */
interface LinkRequestOptions {
  blockedBy: "approved" | "permission";
  onRemoval?: () => void;
  onConfirmation?: () => void;
}

/**
 * One link: phrase, record (linked to its page), status, project, flags and the row's actions: remove, and for a
 * carried-over link `onConfirm`. Two actions share one menu.
 */
function LinkRowView({
  row,
  currentProjectId,
  canRemove,
  onRemove,
  onConfirm,
  onReplace,
  onReplaceWithSuccessor,
  request,
}: {
  row: LinkRow;
  currentProjectId: string;
  canRemove: boolean;
  onRemove: () => void;
  /** Given only for a carried-over link or a link marked for review that the viewer may confirm. */
  onConfirm?: () => void;
  /** Given only for a link marked for review that the viewer may point at another record. */
  onReplace?: () => void;
  /** Given only for a marked link whose record was Superseded and whose successor the viewer may open. */
  onReplaceWithSuccessor?: () => void;
  /** Given only when the viewer may not change the link directly: the requests they may make of the Link holders. */
  request?: LinkRequestOptions;
}) {
  const strings = useStrings();
  const { edge, node } = row;
  const phrase = edge.phrase ?? strings.artefactLinks.untyped;
  const confirmLabel = strings.artefactLinks.confirmLabel(phrase, node.label);
  let actions: ReactNode = null;
  const askItems: ActionMenuItem[] = [];
  if (request?.onConfirmation) {
    askItems.push({ label: strings.artefactLinks.requestConfirmation, icon: <Check aria-hidden="true" />, onSelect: request.onConfirmation });
  }
  if (request?.onRemoval) {
    askItems.push({ label: strings.artefactLinks.requestRemoval, icon: <Send aria-hidden="true" />, onSelect: request.onRemoval });
  }
  if (!canRemove && !onConfirm && request && askItems.length > 0) {
    // The menu's footer says why the link cannot be changed directly, so it is read where the person decides.
    actions = (
      <ActionMenu
        triggerLabel={strings.artefactLinks.rowActionsLabel(phrase, node.label)} size="sm" items={askItems}
        footer={strings.artefactLinks.requestBlocked[request.blockedBy]}
      />
    );
  } else if (canRemove && onConfirm) {
    const successor = edge.review?.successor_label;
    const items: ActionMenuItem[] = [{ label: strings.artefactLinks.confirmAction, icon: <Check aria-hidden="true" />, onSelect: onConfirm }];
    if (onReplaceWithSuccessor && successor) {
      items.push({ label: strings.artefactLinks.replaceWithSuccessor(successor), icon: <Replace aria-hidden="true" />, onSelect: onReplaceWithSuccessor });
    }
    if (onReplace) items.push({ label: strings.artefactLinks.replaceAction, icon: <Replace aria-hidden="true" />, onSelect: onReplace });
    items.push({ label: strings.artefactLinks.removeAction, icon: <Trash2 aria-hidden="true" />, danger: true, onSelect: onRemove });
    actions = <ActionMenu triggerLabel={strings.artefactLinks.rowActionsLabel(phrase, node.label)} size="sm" items={items} />;
  } else if (canRemove && request && askItems.length > 0) {
    // A change request carries the removal, so only confirming is asked of the Link holders.
    actions = (
      <ActionMenu
        triggerLabel={strings.artefactLinks.rowActionsLabel(phrase, node.label)} size="sm"
        items={[...askItems, { label: strings.artefactLinks.removeAction, icon: <Trash2 aria-hidden="true" />, danger: true, onSelect: onRemove }]}
        footer={strings.artefactLinks.requestBlocked[request.blockedBy]}
      />
    );
  } else if (canRemove) {
    actions = (
      <button
        className="btn btn-danger btn-sm btn-icon"
        title={strings.artefactLinks.removeAction}
        aria-label={strings.artefactLinks.removeLabel(phrase, node.label)}
        onClick={onRemove}
      >
        <Trash2 />
      </button>
    );
  } else if (onConfirm) {
    actions = (
      <Tooltip label={confirmLabel}>
        <button className="btn btn-sm btn-icon" aria-label={confirmLabel} onClick={onConfirm}>
          <Check aria-hidden="true" />
        </button>
      </Tooltip>
    );
  }
  return (
    <ItemRow as="li" className="artefact-links__row" title={phrase} actions={actions}>
      {/* The record's own metadata (status, project, warning) may wrap below its title; the row's actions may not. */}
      <div className="artefact-links__summary" data-wrap-ok>
        <LinkedRecordSummary edge={edge} node={node} currentProjectId={currentProjectId} layout="list" />
      </div>
    </ItemRow>
  );
}
