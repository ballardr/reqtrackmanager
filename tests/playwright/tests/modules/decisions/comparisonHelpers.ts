import type { Page } from "@playwright/test";

import { addProjectMember, sendToProject, type Setup } from "../recordRights";

export type { Setup };

/** Sends a request below the project's Decisions module as the organisation administrator and returns its body. */
export const send = <T = { id: string; row_version: number }>(
  page: Page, setup: Setup, method: "GET" | "POST" | "PUT", path: string, data?: unknown,
): Promise<T> => sendToProject<T>(page, setup, method, `/modules/decisions${path}`, data);

/** Adds a member of the project, with the given Decision Management role if any, and returns their email. */
export const addMember = (page: Page, setup: Setup, key: string, displayName: string, role?: string): Promise<string> =>
  addProjectMember(page, setup, key, displayName, role === undefined ? undefined : { module: "decisions", role });
