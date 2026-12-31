/**
 * Module: governanceTasks/world
 *
 * Builds the disposable organisation each governance task starts from, through the API only:
 * - an organisation with four people (an organisation administrator for governance, a project administrator, a project
 *   manager as approver and a project member), each with a fixed password;
 * - one project with a component and a category, the modules a task needs switched on, and helpers to create records.
 *
 * Used by the Playwright specifications (`governance-tasks.spec.ts`) and by the walkthrough runner
 * (`scripts/walkthrough/run.ts`), so a task starts from the same state in both. The file imports only the Playwright API
 * request type so Node can run it without a loader.
 *
 * Dependencies: a running stack on `localhost:8000` with the seeded server administrator.
 */
import type { APIRequestContext } from "@playwright/test";

export const API = "http://localhost:8000/api/v1";
export const APP = "http://localhost:3000";
export const PASSWORD = "E2ePass123!";
const SERVER_ADMIN = { email: "admin@example.com", password: "ChangeMe123!" };

/** The four people of a task's organisation. */
export type PersonaKey = "gov" | "pa" | "mgr" | "mem";

export interface Persona {
  key: PersonaKey;
  email: string;
  name: string;
  /** What the person is, in the words the walkthrough tells the tester. */
  title: string;
  id: string;
}

/** A JSON call with a bearer token; throws with the response text when the status is not the expected one. */
export interface Caller {
  get(path: string): Promise<any>;
  post(path: string, data?: unknown, status?: number): Promise<any>;
  put(path: string, data?: unknown, status?: number): Promise<any>;
  patch(path: string, data?: unknown, status?: number): Promise<any>;
  delete(path: string, status?: number): Promise<any>;
  token: string;
}

/**
 * Builds a caller that sends a bearer token.
 *
 * Args:
 *   ctx: The Playwright request context.
 *   token: The access token.
 *
 * Returns:
 *   A `Caller` whose methods return the parsed body (`null` for 204) and throw on an unexpected status.
 */
export function caller(ctx: APIRequestContext, token: string): Caller {
  const send = async (method: "get" | "post" | "put" | "patch" | "delete", path: string, data?: unknown, status?: number) => {
    const response = await ctx[method](`${API}${path}`, { headers: { Authorization: `Bearer ${token}` }, data });
    const text = await response.text();
    const ok = status === undefined ? response.status() < 300 : response.status() === status;
    if (!ok) throw new Error(`${method.toUpperCase()} ${path} answered ${response.status()}: ${text.slice(0, 600)}`);
    return response.status() === 204 || text === "" ? null : JSON.parse(text);
  };
  return {
    token,
    get: (path) => send("get", path),
    post: (path, data, status) => send("post", path, data, status),
    put: (path, data, status) => send("put", path, data, status),
    patch: (path, data, status) => send("patch", path, data, status),
    delete: (path, status) => send("delete", path, undefined, status),
  };
}

/** Signs in and returns a caller for the account. */
export async function signIn(ctx: APIRequestContext, email: string, password: string): Promise<Caller> {
  const response = await ctx.post(`${API}/auth/login`, { data: { email, password } });
  if (!response.ok()) throw new Error(`Sign-in of ${email} failed: ${await response.text()}`);
  return caller(ctx, (await response.json()).access_token);
}

export interface World {
  label: string;
  suffix: number;
  ctx: APIRequestContext;
  org: { id: string; name: string };
  project: { id: string; name: string; code: string };
  people: Record<PersonaKey, Persona>;
  /** A caller per person. */
  as: Record<PersonaKey, Caller>;
  server: Caller;
  component: { id: string };
  category: { id: string };
  /** Creates a requirement (draft) as the organisation administrator and returns it. */
  requirement(name: string): Promise<any>;
  /** Links `from` to `to` with the default "Depends on" link type. */
  link(from: any, to: any): Promise<any>;
  /** Deletes the organisation (cleanup). */
  dispose(): Promise<void>;
}

export interface WorldOptions {
  /** Module keys to switch on for the organisation (and by default for its projects). */
  modules?: string[];
  /** Module keys available to the organisation but off for a new project. */
  optionalModules?: string[];
  /** Whether the project's own name carries the generic words "Project" (default) or a given name. */
  projectName?: string;
}

const TITLES: Record<PersonaKey, string> = {
  gov: "an organisation administrator who owns governance for the whole organisation",
  pa: "a project administrator",
  mgr: "a project manager who approves records",
  mem: "a team member who writes and edits requirements but cannot approve them",
};

/**
 * Creates the organisation, its four people, its project and the modules a task needs.
 *
 * Args:
 *   ctx: The Playwright request context.
 *   label: A short label put in every name so a leftover organisation can be recognised.
 *   options: The modules to switch on and an optional project name.
 *
 * Returns:
 *   The world. Call `dispose()` when the task is over.
 */
export async function buildWorld(ctx: APIRequestContext, label: string, options: WorldOptions = {}): Promise<World> {
  const suffix = Date.now() * 1000 + Math.floor(Math.random() * 1000);
  const server = await signIn(ctx, SERVER_ADMIN.email, SERVER_ADMIN.password);
  const org = await server.post("/orgs", { name: `E2E Gov ${label} ${suffix}` });
  const stamp = String(suffix).slice(-9);
  const people = {} as Record<PersonaKey, Persona>;
  const roles: Record<PersonaKey, string> = { gov: "org_admin", pa: "project_creator", mgr: "member", mem: "member" };
  const names: Record<PersonaKey, string> = { gov: "Gina Governance", pa: "Pat Administrator", mgr: "Mo Manager", mem: "Mia Member" };
  for (const key of ["gov", "pa", "mgr", "mem"] as PersonaKey[]) {
    const email = `e2e-gov-${key}-${stamp}@example.com`;
    const created = await server.post(`/orgs/${org.id}/users`, { email, display_name: names[key], password: PASSWORD, role: roles[key] });
    people[key] = { key, email, name: names[key], title: TITLES[key], id: created.user_id };
  }
  const as = {} as Record<PersonaKey, Caller>;
  for (const key of ["gov", "pa", "mgr", "mem"] as PersonaKey[]) as[key] = await signIn(ctx, people[key].email, PASSWORD);

  for (const key of options.modules ?? []) {
    await as.gov.put(`/orgs/${org.id}/modules/${key}`, { enabled: true, default_project_enabled: true });
  }
  for (const key of options.optionalModules ?? []) {
    await as.gov.put(`/orgs/${org.id}/modules/${key}`, { enabled: true, default_project_enabled: false });
  }
  const projectName = options.projectName ?? `Atlas ${label} ${stamp}`;
  const project = await as.gov.post("/projects", { organization_id: org.id, name: projectName, summary: "" });
  for (const [key, role] of [["pa", "project_administrator"], ["mgr", "project_manager"], ["mem", "stakeholder"]] as [PersonaKey, string][]) {
    await as.gov.post(`/projects/${project.id}/roles`, { user_id: people[key].id, role });
  }
  const component = await as.gov.post(`/projects/${project.id}/components`, { name: "Software", prefix: "SW" });
  const category = await as.gov.post(`/projects/${project.id}/categories`, { name: "Performance", prefix: "PERF", component_id: component.id });
  const base = `/projects/${project.id}`;
  const linkTypes: { id: string; forward_name: string }[] = await as.gov.get(`/orgs/${org.id}/link-types`);
  const dependsOn = linkTypes.find((t) => t.forward_name === "Depends on")!.id;

  return {
    label, suffix, ctx, org, project, people, as, server, component, category,
    requirement: (name) => as.gov.post(`${base}/requirements`, { name, component_id: component.id, category_id: category.id }),
    link: (from, to) => as.gov.post(`${base}/artefacts/requirement/${from.id}/links`, {
      link_type_id: dependsOn, direction: "outgoing", other_type: "requirement", other_id: to.id,
    }),
    dispose: async () => {
      await ctx.delete(`${API}/orgs/${org.id}`, { headers: { Authorization: `Bearer ${server.token}` }, data: { confirm_name: org.name } });
    },
  };
}
