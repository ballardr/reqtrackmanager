/**
 * Module: modules/compliance/projectPageFrame
 *
 * What the project Compliance page gives the tab it shows, so each tab is an ordinary `ListPageLayout` list with the page's
 * title and tab strip above it and its filter panel level with the title.
 */
import type { HTMLAttributes, ReactNode } from "react";

/** The page title, the tab strip and the attributes that wire the list column as the strip's panel. */
export interface ProjectComplianceFrame {
  title: string;
  tabs?: ReactNode;
  contentProps?: HTMLAttributes<HTMLDivElement>;
}
