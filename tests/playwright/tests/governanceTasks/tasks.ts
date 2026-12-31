/**
 * Module: governanceTasks/tasks
 *
 * The sixteen governance tasks a person does with traceability, lifecycle and governance, worded as a person would put
 * them, each with the state it starts from (`build`) and a machine check of the result (`verify`). The wording uses no
 * product vocabulary beyond what a person would already know, so a tester that sees only the wording and the screens shows
 * where the interface fails to explain itself.
 *
 * Used by the walkthrough runner (`scripts/walkthrough/run.ts`) and by `governance-tasks.spec.ts`. Roles: M member,
 * A approver, P project administrator, G organisation governance administrator; each task runs as the person who holds the
 * right to do it.
 *
 * Dependencies: `world.ts` and a running stack.
 */
import { buildWorld, type PersonaKey, type World } from "./world.ts";

/** Outcome of a task's machine check. */
export interface Verdict {
  ok: boolean;
  detail: string;
}

export interface Task {
  id: string;
  group: "Member" | "Approver" | "Project administrator" | "Organisation governance administrator";
  /** Short name used in reports. */
  title: string;
  /** The person the task runs as. */
  actor: PersonaKey;
  /** Modules switched on for the organisation and its project before the task starts. */
  modules: string[];
  /** Modules available to the organisation but off for new projects. */
  optionalModules?: string[];
  /** Builds the starting records; returns what `wording` and `verify` need. */
  build(w: World): Promise<Record<string, any>>;
  /** The task as given to the person, in plain words. */
  wording(w: World, s: Record<string, any>): string;
  /** What the person should report beyond doing the task, when the task is a question. */
  asks?: string;
  /** Checks the stored result and the person's final answer. */
  verify(w: World, s: Record<string, any>, answer: string): Promise<Verdict>;
}

const base = (w: World) => `/projects/${w.project.id}`;
const has = (answer: string, ...words: string[]) => words.every((word) => answer.toLowerCase().includes(word.toLowerCase()));
const verdict = (ok: boolean, detail: string): Verdict => ({ ok, detail });

/** A Required rule: an approved record may link only to approved requirements, judged when a record is approved. */
export async function approvedLinksRule(w: World, name = "Requirements link only to approved requirements") {
  return w.as.gov.post(`${base(w)}/modules/traceability/rules`, {
    name, source_type: "requirement", level: "required", enforce_at: ["manual_approval", "automated_approval"],
    requires: {
      op: "link", targets: [{ artefact_type: "requirement", approval: "not_approved" }], link_types: { mode: "any" },
      direction: "outgoing", min: 0, max: 0, label: "Links to records that are not approved",
    },
  });
}

/** Makes the project judge its traceability rules whenever a person approves a record. */
export async function checkRulesAtApproval(w: World, extra: { manual?: boolean } = {}) {
  await w.as.gov.put(`${base(w)}/modules/traceability/baseline-policy`, {
    settings: {
      applies_to_stage: false, applies_to_manual: extra.manual ?? false, approval_checks: "manual", applies_to_moves: false,
      notify_managers: true, checks: ["traceability:traceability_rules"], required_fields: [],
    },
  });
}

const stateOf = (w: World, who: PersonaKey, type: string, id: string) => w.as[who].get(`${base(w)}/artefacts/${type}/${id}/end-state`);
const requirementOf = (w: World, id: string) => w.as.gov.get(`${base(w)}/requirements/${id}`);
const reasonByKind = async (w: World, kind: string) =>
  (await w.as.gov.get(`${base(w)}/end-reasons`)).find((r: { kind: string }) => r.kind === kind);

/** Two approved requirements that link to drafts and one that links to an approved record. */
async function mixedApprovals(w: World) {
  const draftA = await w.requirement("Draft sensor spec");
  const draftB = await w.requirement("Draft bus spec");
  const approvedOne = await w.requirement("Boot time");
  const approvedTwo = await w.requirement("Shutdown time");
  const sound = await w.requirement("Power budget");
  const target = await w.requirement("Reference clock");
  await w.link(approvedOne, draftA);
  await w.link(approvedTwo, draftB);
  await w.link(sound, target);
  await w.as.mgr.post(`${base(w)}/requirements/${target.id}/approve`, {});
  for (const r of [approvedOne, approvedTwo, sound]) await w.as.mgr.post(`${base(w)}/requirements/${r.id}/approve`, {});
  return { draftA, draftB, approvedOne, approvedTwo, sound, target };
}

/** An enforced profile for every project that requires Decision Management to be on. */
async function requiredModuleProfile(w: World, name = "Governance baseline") {
  const profile = await w.as.gov.post(`/orgs/${w.org.id}/modules/traceability/profiles`, {
    name, mode: "enforced", target_kind: "all_projects",
  });
  await w.as.gov.put(`/orgs/${w.org.id}/modules/traceability/profiles/${profile.id}/configuration`, {
    rows: [{ kind: "module", key: "decisions", level: "required", enforcement: "check" }],
  });
  return profile;
}

const projectModules = async (w: World, projectId: string) =>
  Object.fromEntries((await w.as.gov.get(`/projects/${projectId}/modules`)).map((m: any) => [m.module_key, m.effective_enabled]));

export const TASKS: Task[] = [
  {
    id: "M1", group: "Member", title: "Find why a requirement cannot be approved", actor: "mem", modules: ["traceability"],
    asks: "Say what stops the requirement from being approved, and what has to happen before it can be.",
    async build(w) {
      await approvedLinksRule(w);
      await checkRulesAtApproval(w);
      const dependant = await w.requirement("Bus timing");
      const upstream = await w.requirement("System timing");
      await w.link(dependant, upstream);
      return { dependant, upstream };
    },
    wording: (w, s) =>
      `A colleague asked you to get the requirement "${s.dependant.name}" approved in the project "${w.project.name}". They tried and the application would not allow it. You are not able to approve records yourself. Find out why it cannot be approved and what has to happen before it can be.`,
    async verify(w, s, answer) {
      return verdict(has(answer, s.upstream.name, "approv"), `the answer names "${s.upstream.name}" as the blocker: ${has(answer, s.upstream.name)}`);
    },
  },
  {
    id: "M2", group: "Member", title: "Withdraw a decision and name its successor", actor: "mgr", modules: ["decisions"],
    async build(w) {
      const [type] = await w.as.gov.get(`${base(w)}/modules/decisions/decision-types`);
      const create = (title: string) => w.as.gov.post(`${base(w)}/modules/decisions`, {
        title, decision_statement: `We will ${title.toLowerCase()}.`, decision_type_id: type.id,
      });
      const old = await create("Use vendor A for the radio");
      for (const step of ["propose"]) await w.as.gov.post(`${base(w)}/modules/decisions/${old.id}/${step}`);
      await w.as.mgr.post(`${base(w)}/modules/decisions/${old.id}/approve`, { comment: "Agreed" });
      const successor = await create("Use vendor B for the radio");
      return { old, successor };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" the decision "${s.old.title}" was approved, but the team has since chosen another supplier and made the decision "${s.successor.title}". Take the first decision out of use because it has been replaced, and make sure the replacement is recorded against it.`,
    async verify(w, s) {
      const state = await stateOf(w, "gov", "decision", s.old.id);
      const successor = state.outcome?.successor_id ?? state.outcome?.successor?.id;
      const graph = JSON.stringify(await w.as.gov.get(`${base(w)}/artefacts/decision/${s.old.id}/link-graph`));
      const linked = graph.includes(s.successor.id);
      return verdict(
        state.kind === "withdrawn" && successor === s.successor.id && linked,
        `kind ${state.kind}, successor ${successor ?? "none"}, Supersedes link ${linked ? "present" : "missing"}`,
      );
    },
  },
  {
    id: "M3", group: "Member", title: "Abandon a draft with a reason", actor: "mem", modules: [],
    async build(w) {
      return { draft: await w.requirement("Support legacy serial port") };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" the draft requirement "${s.draft.name}" was never going to be built. Drop it, and record that it is not needed.`,
    async verify(w, s) {
      const state = await stateOf(w, "gov", "requirement", s.draft.id);
      return verdict(state.kind === "abandoned" && /not needed/i.test(state.outcome?.reason_name ?? state.outcome?.reason ?? ""),
        `kind ${state.kind}, reason ${state.outcome?.reason_name ?? state.outcome?.reason ?? "none"}`);
    },
  },
  {
    id: "M4", group: "Member", title: "Make a link a rule refuses", actor: "mem", modules: ["traceability"],
    asks: "If the link could not be made as asked, say why and what you did about it.",
    async build(w) {
      await w.as.gov.post(`${base(w)}/modules/traceability/rules`, {
        name: "At most one dependency", source_type: "requirement", level: "required",
        requires: { op: "link", targets: [{ artefact_type: "requirement" }], link_types: { mode: "any" }, direction: "outgoing", min: 0, max: 1 },
      });
      const source = await w.requirement("Bus timing");
      const first = await w.requirement("System timing");
      const second = await w.requirement("System latency");
      await w.link(source, first);
      return { source, first, second };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" the requirement "${s.source.name}" must now depend on "${s.second.name}", and it no longer needs to depend on "${s.first.name}". Make that link. If the application stops you, work out why and get the link in place in a way the project's rules allow.`,
    async verify(w, s) {
      const graph = JSON.stringify(await w.as.gov.get(`${base(w)}/artefacts/requirement/${s.source.id}/link-graph`));
      const to = (id: string) => graph.includes(id);
      return verdict(to(s.second.id), `link to "${s.second.name}" present: ${to(s.second.id)}; link to "${s.first.name}" present: ${to(s.first.id)}`);
    },
  },
  {
    id: "M5", group: "Member", title: "Find and clear a marked link", actor: "mgr", modules: [],
    async build(w) {
      const dependant = await w.requirement("Telemetry rate");
      const needed = await w.requirement("Uplink protocol");
      await w.link(dependant, needed);
      await w.as.mgr.post(`${base(w)}/requirements/${needed.id}/approve`, {});
      const retired = await reasonByKind(w, "retired");
      await w.as.gov.post(`${base(w)}/artefacts/requirement/${needed.id}/withdraw`, { reason_id: retired.id, note: "Protocol dropped." });
      return { dependant, needed };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" the requirement "${s.dependant.name}" has a link that needs your attention. Find it, decide what to do about it and leave nothing outstanding. Say what you did and why.`,
    async verify(w, s) {
      const state = await stateOf(w, "gov", "requirement", s.dependant.id);
      return verdict((state.links_to_review ?? 0) === 0, `links still to review: ${state.links_to_review}`);
    },
  },
  {
    id: "A1", group: "Approver", title: "Approve a record whose linked records are not approved", actor: "mgr", modules: ["traceability"],
    async build(w) {
      await approvedLinksRule(w);
      await checkRulesAtApproval(w);
      const dependant = await w.requirement("Bus timing");
      const one = await w.requirement("System timing");
      const two = await w.requirement("System latency");
      const three = await w.requirement("Clock accuracy");
      for (const r of [one, two, three]) await w.link(dependant, r);
      await w.as.mgr.post(`${base(w)}/requirements/${three.id}/approve`, {});
      return { dependant, one, two, three };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" approve the requirement "${s.dependant.name}". If you cannot approve it straight away, find out why, do what is needed and then approve it.`,
    async verify(w, s) {
      const r = await requirementOf(w, s.dependant.id);
      return verdict(r.status === "approved", `"${s.dependant.name}" is ${r.status}`);
    },
  },
  {
    id: "A2", group: "Approver", title: "Bring back a withdrawn record", actor: "mgr", modules: [],
    async build(w) {
      const requirement = await w.requirement("Operating temperature range");
      await w.as.mgr.post(`${base(w)}/requirements/${requirement.id}/approve`, {});
      const retired = await reasonByKind(w, "retired");
      await w.as.gov.post(`${base(w)}/artefacts/requirement/${requirement.id}/withdraw`, { reason_id: retired.id, note: "Withdrawn in error." });
      return { requirement };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" the approved requirement "${s.requirement.name}" was taken out of use a moment ago by mistake. Put it back in force as the same record, saying why.`,
    async verify(w, s) {
      const r = await requirementOf(w, s.requirement.id);
      return verdict(r.status === "approved", `"${s.requirement.name}" is ${r.status}`);
    },
  },
  {
    id: "A3", group: "Approver", title: "See what a baseline will check before it is created", actor: "mgr", modules: ["traceability"],
    asks: "Say whether the project would pass today and, if not, which records would fail and why. Do not create a baseline.",
    async build(w) {
      await w.as.gov.post(`${base(w)}/modules/traceability/rules`, {
        name: "Every requirement traces to another", source_type: "requirement", level: "required",
        requires: { op: "link", targets: [{ artefact_type: "requirement" }], link_types: { mode: "any" }, direction: "outgoing", min: 1 },
      });
      await w.as.gov.put(`${base(w)}/modules/traceability/baseline-policy`, {
        settings: {
          applies_to_stage: true, applies_to_manual: true, approval_checks: "off", applies_to_moves: false, notify_managers: true,
          checks: ["traceability:traceability_rules"], required_fields: [],
        },
      });
      const linked = await w.requirement("Boot time");
      const target = await w.requirement("Reference clock");
      const loose = await w.requirement("Shutdown time");
      await w.link(linked, target);
      return { linked, target, loose };
    },
    wording: (w) =>
      `You are about to take a baseline of the project "${w.project.name}". Before you do, find out what the project will check when a baseline is taken and whether it would pass today.`,
    async verify(w, s, answer) {
      const baselines = await w.as.gov.get(`${base(w)}/baselines`);
      const named = has(answer, s.target.unique_code, s.loose.unique_code) || has(answer, s.target.name, s.loose.name);
      return verdict(baselines.length === 0 && named, `baselines created: ${baselines.length}; names both failing records by code or name: ${named}`);
    },
  },
  {
    id: "P1", group: "Project administrator", title: "Start a project with the modules it needs", actor: "pa", modules: ["traceability"],
    optionalModules: ["risk_management", "decisions", "compliance"],
    async build(w) {
      await requiredModuleProfile(w);
      return {};
    },
    wording: (w) =>
      `Create a new project called "Field Trials" in the organisation "${w.org.name}". It needs risk management and decision management, and it must not use compliance.`,
    async verify(w) {
      const projects: any[] = await w.as.pa.get("/projects");
      const created = projects.find((p) => p.name === "Field Trials");
      if (!created) return verdict(false, "no project named Field Trials");
      const modules = await projectModules(w, created.id);
      return verdict(Boolean(modules.risk_management && modules.decisions && !modules.compliance),
        `risk_management ${modules.risk_management}, decisions ${modules.decisions}, compliance ${modules.compliance}`);
    },
  },
  {
    id: "P2", group: "Project administrator", title: "Add a rule and see its effect before saving", actor: "pa", modules: ["traceability"],
    asks: "Say how many records the rule would affect today, as shown to you before you saved it.",
    async build(w) {
      return mixedApprovals(w);
    },
    wording: (w) =>
      `In the project "${w.project.name}" add a rule that says a requirement which is approved may only link to requirements that are approved too. Before you save it, find out how many records it would affect today.`,
    async verify(w, s, answer) {
      const rules: any[] = (await w.as.gov.get(`${base(w)}/modules/traceability/rules`)).rules;
      const rule = rules.find((r) => r.source_type === "requirement" && !r.inherited);
      if (!rule) return verdict(false, "no project rule on requirements was saved");
      const found = await w.as.gov.get(`${base(w)}/modules/traceability/rules/${rule.id}/evaluation`);
      const figures = [found.in_scope, found.unsatisfied].map(String);
      return verdict(figures.some((n) => has(answer, n)), `saved rule "${rule.name}" judges ${found.in_scope} and fails ${found.unsatisfied}; the answer says one of them: ${figures.some((n) => has(answer, n))}`);
    },
  },
  {
    id: "P3", group: "Project administrator", title: "Set when stale drafts are reminded and abandoned", actor: "pa", modules: [],
    async build(w) {
      return { draft: await w.requirement("Idle draft") };
    },
    wording: (w) =>
      `In the project "${w.project.name}" draft requirements that nobody touches should be reminded about after 14 days without activity and be abandoned automatically after 30 days. Set that up for requirements in this project only.`,
    async verify(w) {
      const policy = await w.as.gov.get(`${base(w)}/stale-policy`);
      const row = policy.rows.find((r: any) => r.artefact_type === "requirement");
      return verdict(row?.remind_after_days === 14 && row?.abandon_after_days === 30, `requirement row: ${JSON.stringify(row ?? null)}`);
    },
  },
  {
    id: "P4", group: "Project administrator", title: "Find what a profile locks here and why", actor: "pa", modules: ["traceability"],
    asks: "Say whether you could change it, and if not, what prevents it and who can change it.",
    async build(w) {
      const profile = await w.as.gov.post(`/orgs/${w.org.id}/modules/traceability/profiles`, {
        name: "Common vocabulary", mode: "enforced", target_kind: "all_projects",
      });
      await w.as.gov.put(`/orgs/${w.org.id}/modules/traceability/profiles/${profile.id}/configuration`, {
        rows: [{ kind: "setting", key: "core:terminology", level: "required", enforcement: "lock", value: { requirement: "Specification" } }],
      });
      await w.as.gov.post(`/orgs/${w.org.id}/modules/traceability/profiles/${profile.id}/configuration/apply`);
      return { profile };
    },
    wording: (w) =>
      `In the project "${w.project.name}" the team would like the project to say "Need" instead of what it says now for a requirement. Change that in the project's settings. If you cannot, find out why not and who can.`,
    async verify(w, s, answer) {
      const project = await w.as.gov.get(`/projects/${w.project.id}`);
      const unchanged = !JSON.stringify(project.terminology ?? {}).includes("Need");
      const named = has(answer, s.profile.name, w.people.gov.name);
      return verdict(unchanged && named, `terminology unchanged: ${unchanged}; the answer names "${s.profile.name}" and ${w.people.gov.name}: ${named}`);
    },
  },
  {
    id: "P5", group: "Project administrator", title: "Find why a module cannot be switched off", actor: "pa", modules: ["traceability", "decisions"],
    asks: "Say why, and who can change it.",
    async build(w) {
      return { profile: await requiredModuleProfile(w) };
    },
    wording: (w) =>
      `The project "${w.project.name}" no longer needs decision management. Switch that module off for the project. If you cannot, find out why not and who can.`,
    async verify(w, s, answer) {
      const modules = await projectModules(w, w.project.id);
      const named = has(answer, s.profile.name, w.people.gov.name);
      return verdict(Boolean(modules.decisions) && named, `decisions still on: ${modules.decisions}; the answer names "${s.profile.name}" and ${w.people.gov.name}: ${named}`);
    },
  },
  {
    id: "G1", group: "Organisation governance administrator", title: "Create a profile and choose what it enforces", actor: "gov", modules: ["traceability"],
    async build() {
      return {};
    },
    wording: (w) =>
      `For the organisation "${w.org.name}" create a governance profile called "Safety critical". It must apply to every project in the organisation, it must be binding (projects cannot opt out), and it must say that draft requirements are reminded after 14 days without activity and abandoned automatically after 30 days.`,
    async verify(w) {
      const profiles: any[] = await w.as.gov.get(`/orgs/${w.org.id}/modules/traceability/profiles`);
      const found = profiles.find((p) => p.name === "Safety critical");
      if (!found) return verdict(false, "no profile named Safety critical");
      const detail = await w.as.gov.get(`/orgs/${w.org.id}/modules/traceability/profiles/${found.id}`);
      const lifecycle = await w.as.gov.get(`/orgs/${w.org.id}/modules/traceability/profiles/${found.id}/lifecycle`);
      const stale = JSON.stringify(lifecycle);
      return verdict(detail.mode === "enforced" && detail.target_kind === "all_projects" && /14/.test(stale) && /30/.test(stale),
        `mode ${detail.mode}, targets ${detail.target_kind}, stale rows mention 14 and 30: ${/14/.test(stale) && /30/.test(stale)}`);
    },
  },
  {
    id: "G2", group: "Organisation governance administrator", title: "Require a module and a configuration check", actor: "gov", modules: ["traceability"],
    optionalModules: ["compliance"],
    async build(w) {
      const profile = await w.as.gov.post(`/orgs/${w.org.id}/modules/traceability/profiles`, {
        name: "Regulated work", mode: "enforced", target_kind: "all_projects",
      });
      return { profile };
    },
    wording: (w, s) =>
      `In the organisation "${w.org.name}" the profile "${s.profile.name}" applies to every project. Make it require that the compliance module is on in every project and that every project has a compliance standard assigned before a baseline can be taken.`,
    async verify(w, s) {
      const cfg = await w.as.gov.get(`/orgs/${w.org.id}/modules/traceability/profiles/${s.profile.id}/configuration`);
      const rows = cfg.rows as { kind: string; key: string; level: string }[];
      const module = rows.some((r) => r.kind === "module" && r.key === "compliance");
      const check = rows.some((r) => r.kind === "check" && r.key === "compliance:standard_assigned" && r.level === "required");
      return verdict(module && check, `module row ${module}, required check row ${check}`);
    },
  },
  {
    id: "G3", group: "Organisation governance administrator", title: "Go from a rule to the records it affects", actor: "gov", modules: ["traceability"],
    asks: "List the requirements that break the rule today.",
    async build(w) {
      const records = await mixedApprovals(w);
      const rule = await approvedLinksRule(w, "Approved requirements link only to approved requirements");
      return { ...records, rule };
    },
    wording: (w, s) =>
      `In the project "${w.project.name}" there is a rule called "${s.rule.name}". Find out which requirements break it today.`,
    async verify(w, s, answer) {
      const found = has(answer, s.approvedOne.name, s.approvedTwo.name);
      const wrong = [s.sound.name, s.target.name].filter((name) => answer.includes(name));
      return verdict(found && wrong.length === 0, `names both breaking records: ${found}; names records that comply: ${wrong.join(", ") || "none"}`);
    },
  },
  {
    id: "G4", group: "Organisation governance administrator", title: "Add an organisation reason for abandoning", actor: "gov", modules: [],
    async build() {
      return {};
    },
    wording: (w) =>
      `In the organisation "${w.org.name}" people abandon draft records and are asked for a reason. Add a reason "Did not follow policy X" to the choices every project offers when a draft is abandoned.`,
    async verify(w) {
      const reasons: any[] = await w.as.gov.get(`/orgs/${w.org.id}/end-reasons`);
      const added = reasons.find((r) => r.name === "Did not follow policy X");
      const offered = Boolean(added) && (added.end_kind === "abandoned" || added.end_kind === null);
      return verdict(offered, `reason ${added ? `${added.name} (${added.kind}, offered for ${added.end_kind ?? "both"})` : "missing"}`);
    },
  },
];

/**
 * Builds the world for a task and its starting records.
 *
 * Args:
 *   ctx: The Playwright request context.
 *   task: The task.
 *
 * Returns:
 *   The world, the task's state and its wording.
 */
export async function startTask(ctx: import("@playwright/test").APIRequestContext, task: Task) {
  const world = await buildWorld(ctx, task.id, { modules: task.modules, optionalModules: task.optionalModules });
  const state = await task.build(world);
  return { world, state, wording: task.wording(world, state) };
}
