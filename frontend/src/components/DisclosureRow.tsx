/**
 * Module: components/DisclosureRow
 *
 * One collapsible row of a stacked per-item list (a workflow, a stage's schedule): a toggle that names the item
 * and summarises it while closed, the item's own actions beside it, and its detail beneath when open.
 *
 * The header (chevron, title, summary) is one real button with `actions` as a sibling, so no control nests in the
 * toggle. The open state is the host's (normally `useDisclosureState`, one stored value per list). It is the
 * row-shaped counterpart of `CollapsibleSection`, with the borderless `.disclosure-toggle` surface. A settings group in the
 * detail draws its Save at the end of the header row (`SaveSlotProvider`).
 */
import { ChevronDown, ChevronRight } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { SaveSlotProvider } from "./headingActions";

/**
 * @param title The item's name (kept visible when closed).
 * @param summary Short text beside the title that says what the row holds, shown while closed and open.
 * @param actions Controls for the item as a whole (edit, delete); never inside the toggle.
 * @param collapsed Whether the detail is hidden.
 * @param onToggle Called when the person opens or closes the row.
 * @param children The detail, rendered only while open.
 */
export function DisclosureRow({
  title, summary, actions, collapsed, onToggle, children,
}: {
  title: ReactNode;
  summary?: ReactNode;
  actions?: ReactNode;
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  const contentId = useId();
  const [saveSlot, setSaveSlot] = useState<HTMLElement | null>(null);
  return (
    <div className="stack" style={{ borderBottom: "1px solid var(--color-border)", paddingBottom: "var(--space-3)" }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <button
          type="button" className="disclosure-toggle" style={{ flex: 1, minWidth: 0, width: "auto" }}
          aria-expanded={!collapsed} aria-controls={contentId} onClick={onToggle}
        >
          {collapsed ? <ChevronRight size={16} aria-hidden="true" /> : <ChevronDown size={16} aria-hidden="true" />}
          <strong>{title}</strong>
          {summary && <span className="text-muted">{summary}</span>}
        </button>
        {actions && <div className="row">{actions}</div>}
        {!collapsed && <span ref={setSaveSlot} className="save-slot" />}
      </div>
      <div id={contentId} className="stack" hidden={collapsed}>{!collapsed && <SaveSlotProvider target={saveSlot}>{children}</SaveSlotProvider>}</div>
    </div>
  );
}
