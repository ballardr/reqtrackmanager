/**
 * Module: components/DetailLayout
 *
 * The shared frame of an artefact detail page: content in the main column and a persistent aside (the Links panel)
 * beside it ("detail page with links aside" in `docs/ux-style-guide.md`; `SidePanel` is an overlay, not reused).
 *
 * - At 1280px and wider the aside is a sticky right-hand column the user can collapse (`detail_aside_collapsed`,
 *   stored per user, default open); below it the aside stacks under the content with no toggle.
 * - The aside is one card titled by its tab strip (Links, Activity, plus `extraTabs`) or a single "Links" heading;
 *   a panel inside draws no card of its own (`detailAsideContext`). The selected tab is the per-viewer
 *   `detail_aside_tab`; with no choice made, or a stored tab the page does not offer, the tab marked `defaultOpen` is
 *   selected, else Links. The strip runs in `order` (Links 0, Activity 10, an extra tab 20 unless it sets its own; equal
 *   orders keep the order given). Tabs stay mounted while hidden except Activity, which loads fresh when opened. Wide
 *   tables stay in the body.
 * - Content is drawn in the default card order (`detailCardOrder`); pass cards directly, not in a wrapper. A page
 *   with attachments passes `pictures` so its Markdown fields offer a Picture button.
 * - It renders its own `.container` unless `contained` is false.
 * - A page passes `record`, and the cards modules add to every record detail page (`ModuleRecordCard`) are placed
 *   among its own by their rank. A page that passes `record` (or `organizationRecord`, for a record the organisation owns) and an aside also gets the Watching tab (`useRecordWatching`)
 *   after Activity: every viewer subscribes or unsubscribes, a manager adds and removes watchers.
 * - A page that passes `record` has its header's and panels' reads answered by one request (`useRecordPageRead`).
 */
import { PanelRightClose, PanelRightOpen } from "lucide-react";
import type { ReactNode } from "react";

import { useNarrowViewport } from "../hooks/useNarrowViewport";
import { useRecordPageRead } from "../hooks/usePageReads";
import { useProjectEnabledModules } from "../hooks/useProjectEnabledModules";
import { useRecordWatching } from "../hooks/useRecordWatching";
import { useUiPreference } from "../hooks/useUiPreference";
import { useStrings } from "../context/TerminologyContext";
import { installedModules } from "../modules/registry";
import { DetailAsideProvider } from "./detailAsideContext";
import { orderDetailChildren } from "./detailCardOrder";
import { MarkdownImageSourceProvider } from "./MarkdownImageSource";
import type { MarkdownImageSource } from "./markdownImageSourceContext";
import { ModuleRecordCard, type DetailRecord } from "./ModuleRecordCards";
import { Tabs, tabPanelProps } from "./Tabs";

type AsideTab = string;

/** A tab a detail page adds to the aside card; by default it follows Links and Activity. */
export interface DetailAsideTab {
  /** Stable key, stored as the viewer's chosen tab (`detail_aside_tab`). */
  key: string;
  /** The tab's visible text; it may carry a count. */
  label: string;
  content: ReactNode;
  /** Place in the strip: Links is 0 and Activity 10, so a negative value puts the tab before Links and a value between 0
   * and 10 between the two. Default 20 (after both); tabs with the same order keep the order they were given. */
  order?: number;
  /** Selected while the viewer has not chosen a tab (or chose one this page does not offer). A viewer's own choice wins. */
  defaultOpen?: boolean;
}

/** Where the built-in tabs sit, and where an extra tab sits unless it names its own place. */
const LINKS_ORDER = 0;
const ACTIVITY_ORDER = 10;
const EXTRA_ORDER = 20;

const ASIDE_TAB_ID_PREFIX = "detail-aside";

/** Viewport width (px) below which the aside stacks under the content. */
export const DETAIL_ASIDE_BREAKPOINT_PX = 1279;

/**
 * A detail page's content with an optional aside.
 *
 * @param children The page content (rendered in a `.stack` column).
 * @param aside The aside content; omitted or `null` renders the content alone.
 * @param activity The record's activity timeline; when given with `aside`, the aside shows Links and Activity tabs.
 * @param extraTabs Further tabs (after Links and Activity unless a tab sets its `order`; one may be `defaultOpen`); any of them gives the aside a tab strip.
 * @param asideLabel Accessible name for the aside and its toggle (default "Links").
 * @param orderCards Draw the cards in the default order (default). False for a page whose person arranges the sections (the request page), which keeps the order it is given; the page states why.
 * @param contained Wrap in `.container` (default); false for a page already inside a wrapper.
 * @param pictures The record's attachments and upload, for the Picture button of the page's Markdown fields; omitted for a
 *   record with no attachments.
 * @param record The page's record, to show the cards modules add and the Watching tab; omitted for a page that is not about one record.
 * @param organizationRecord The page's record when the organisation owns it (no project), for the Watching tab alone; a page passes this or `record`.
 * @param watchingRefreshKey Reloads the Watching tab when it changes (a page whose header also subscribes passes the record's own flag).
 * @param onSubscriptionChange Called after the Watching tab subscribes or unsubscribes the viewer, so a page showing the flag elsewhere reloads.
 */
export function DetailLayout({
  children,
  aside,
  activity,
  extraTabs = [],
  asideLabel,
  orderCards = true,
  contained = true,
  pictures,
  record,
  organizationRecord,
  watchingRefreshKey,
  onSubscriptionChange,
}: {
  children: ReactNode;
  aside?: ReactNode;
  activity?: ReactNode;
  extraTabs?: DetailAsideTab[];
  asideLabel?: string;
  orderCards?: boolean;
  contained?: boolean;
  pictures?: MarkdownImageSource;
  record?: DetailRecord;
  organizationRecord?: { organizationId: string; artefactType: string; artefactId: string };
  watchingRefreshKey?: unknown;
  onSubscriptionChange?: () => void;
}) {
  useRecordPageRead(record);
  const strings = useStrings();
  const narrow = useNarrowViewport(DETAIL_ASIDE_BREAKPOINT_PX);
  const [collapsed, setCollapsed] = useUiPreference<boolean>("detail_aside_collapsed", false);
  const label = asideLabel ?? strings.artefactLinks.title;
  const watchingTab = useRecordWatching(aside === undefined || aside === null ? undefined : (record ?? organizationRecord), watchingRefreshKey, onSubscriptionChange);
  const tabs = watchingTab ? [...extraTabs, watchingTab] : extraTabs;
  // Empty means the viewer has not chosen yet, so a tab's `defaultOpen` applies.
  const [storedTab, setStoredTab] = useUiPreference<string>("detail_aside_tab", "");
  const strip = [
    { key: "links", label, order: LINKS_ORDER },
    ...(activity ? [{ key: "activity", label: strings.recordActivity.title, order: ACTIVITY_ORDER }] : []),
    ...tabs.map(({ key, label: extraLabel, order }) => ({ key, label: extraLabel, order: order ?? EXTRA_ORDER })),
  ].sort((a, b) => a.order - b.order);
  const tab: AsideTab = strip.some((entry) => entry.key === storedTab)
    ? storedTab
    : (tabs.find((extra) => extra.defaultOpen)?.key ?? "links");
  const tabbed = activity || tabs.length > 0;
  const { modules } = useProjectEnabledModules(record?.projectId ?? null);
  const enabled = new Set(modules.map((module) => module.module_key));
  const added = record
    ? installedModules.filter((module) => enabled.has(module.key)).flatMap((module) => (module.recordDetailCards ?? []).map((card) => (
        <ModuleRecordCard key={`${module.key}:${card.key}:${record.artefactId}`} card={card} record={record} rank={card.rank} />
      )))
    : [];
  // The same tree whether or not a module card exists yet: card ordering keys each element by its place in it, so a
  // wrapper that appeared with the first module card would remount the whole page and lose whatever was typed or open.
  const all = <>{children}{added}</>;
  const ordered = orderCards ? orderDetailChildren(all) : all;
  const content = pictures ? <MarkdownImageSourceProvider files={pictures.files} upload={pictures.upload}>{ordered}</MarkdownImageSourceProvider> : ordered;

  if (aside === undefined || aside === null) {
    return <div className={contained ? "container stack" : "stack"}>{content}</div>;
  }
  const hidden = !narrow && collapsed;
  return (
    <div className={`${contained ? "container " : ""}detail-layout${hidden ? " detail-layout--collapsed" : ""}`}>
      <div className="detail-layout__main stack">{content}</div>
      <aside className="detail-layout__aside" aria-label={label}>
        {!narrow && (
          <button
            type="button"
            className="btn detail-layout__toggle"
            aria-expanded={!collapsed}
            aria-label={collapsed ? strings.artefactLinks.asideToggleShow : strings.artefactLinks.asideToggleHide}
            title={collapsed ? strings.artefactLinks.asideToggleShow : strings.artefactLinks.asideToggleHide}
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? <PanelRightOpen /> : <PanelRightClose />}
            {collapsed && <span>{label}</span>}
          </button>
        )}
        {!hidden && (
          <div className="card stack detail-layout__aside-body">
            <DetailAsideProvider value>
            {tabbed ? (
              <>
                <Tabs<AsideTab>
                  idPrefix={ASIDE_TAB_ID_PREFIX}
                  tabs={strip.map(({ key, label: entryLabel }) => ({ key, label: entryLabel }))}
                  active={tab}
                  onChange={setStoredTab}
                />
                <div {...tabPanelProps(ASIDE_TAB_ID_PREFIX, "links")} hidden={tab !== "links"}>
                  <div className="stack">{aside}</div>
                </div>
                {activity && tab === "activity" && (
                  <div {...tabPanelProps(ASIDE_TAB_ID_PREFIX, "activity")}>{activity}</div>
                )}
                {tabs.map((extra) => (
                  <div key={extra.key} {...tabPanelProps(ASIDE_TAB_ID_PREFIX, extra.key)} hidden={tab !== extra.key}>
                    {extra.content}
                  </div>
                ))}
              </>
            ) : (
              <>
                <h2 className="detail-layout__aside-title">{label}</h2>
                {aside}
              </>
            )}
            </DetailAsideProvider>
          </div>
        )}
      </aside>
    </div>
  );
}
