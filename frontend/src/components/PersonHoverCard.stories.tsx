import type { Meta, StoryObj } from "@storybook/react-vite";
import type { ReactNode } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { Principal } from "../api/types";
import { ProjectContext, type ProjectContextValue } from "../context/ProjectContextValue";
import { buildPersonCard, mockPersonCards } from "../testing/personCardFixtures";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { PersonHoverCard } from "./PersonHoverCard";
import { PrincipalBadge } from "./PrincipalBadge";

const PROJECT = { projectId: "p1", organizationId: "o1" };

const meta: Meta<typeof PersonHoverCard> = { title: "Components/PersonHoverCard", component: PersonHoverCard };
export default meta;

type Story = StoryObj<typeof PersonHoverCard>;

const alex: Principal = { type: "user", id: "u-alex", label: "Alex Morgan", member_count: null, exists: true };

function inProject(children: ReactNode, value: ProjectContextValue = { terminology: {}, ...PROJECT }) {
  return <ProjectContext.Provider value={value}>{children}</ProjectContext.Provider>;
}

const body = () => within(document.body);

/** A project manager sees the handle, the email address and every project role, module roles included. */
export const ProjectCard: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard()]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.hover(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("@morgana"));
    await expect(card).toHaveTextContent("alex.morgan@example.com");
    await expect(card).toHaveTextContent("Project roles");
    await expect(card).toHaveTextContent("Project manager, Member, Compliance officer");
  },
};

/** The card stays open under a still pointer once the lookup finishes and replaces the loading line. */
export const StaysOpenWhenTheLookupFinishes: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard()]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.hover(within(canvasElement).getByText("Alex Morgan"));
    await waitFor(async () => expect(await body().findByRole("tooltip")).toHaveTextContent("@morgana"));
    await new Promise((resolve) => setTimeout(resolve, 500));
    await expect(body().getByRole("tooltip")).toHaveTextContent("@morgana");
  },
};

/** Where the project limits roles to its managers the card carries no roles at all. */
export const RolesWithheld: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard({ roles: null, module_roles: [] })]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("alex.morgan@example.com"));
    await expect(card).not.toHaveTextContent("Project roles");
    await expect(card).not.toHaveTextContent("No role in this project");
  },
};

/** A person with no role in the project, with handles turned off. */
export const NoRoleAndNoHandle: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard({ handle: null, roles: [], module_roles: [] })]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("No role in this project"));
    await expect(card).not.toHaveTextContent("Handle");
  },
};

/** An archived person is marked and has no email address. */
export const ArchivedPerson: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard({ is_archived: true, email: null, roles: null, module_roles: [] })]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("Archived"));
    await expect(card).not.toHaveTextContent("Email");
  },
};

/** A service user carries the Service badge on its card. */
export const ServiceUser: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard({ is_service_account: true, email: null, display_name: "Build agent", user_id: "u-bot" })]); },
  render: () => inProject(<PrincipalBadge principal={{ ...alex, id: "u-bot", label: "Build agent", service: true }} />),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Build agent"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("Service"));
  },
};

/** Without a project the card is read from the organisation: no roles, and the organisation route is the one called. */
export const OrganisationCard: Story = {
  beforeEach: () => { mockPersonCards({ organizationId: "o1" }, [buildPersonCard({ roles: null, module_roles: [] })]); },
  render: () => inProject(<PrincipalBadge principal={alex} />, { terminology: {}, organizationId: "o1" }),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("@morgana"));
    await expect(card).not.toHaveTextContent("Project roles");
  },
};

/** A person the server has no card for still opens the name, with a line saying nothing more is available. */
export const NoCardForThePerson: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, []); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    await userEvent.click(within(canvasElement).getByText("Alex Morgan"));
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("No further details are available for this person."));
    await expect(card).toHaveTextContent("Alex Morgan");
  },
};

/** Outside any organisation or project there is nothing to look up, so a badge is plain text with no tab stop. */
export const NoScopeNoCard: Story = {
  render: () => <PrincipalBadge principal={alex} />,
  play: async ({ canvasElement }) => {
    const name = within(canvasElement).getByText("Alex Morgan");
    await expect(name.closest("[tabindex]")).toBeNull();
    await userEvent.hover(name);
    await new Promise((resolve) => setTimeout(resolve, 450));
    await expect(body().queryByRole("tooltip")).not.toBeInTheDocument();
  },
};

/** A group keeps its own tooltip (kind and member count) and opens no person card. */
export const AGroupOpensNoPersonCard: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, []); },
  render: () => inProject(<PrincipalBadge principal={{ type: "org_group", id: "g1", label: "Platform team", member_count: 4, exists: true }} />),
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText("Platform team").closest("[tabindex]")).toBeNull();
  },
};

/** The card is read once and reused: hovering the same person again asks nothing more. */
export const TheAnswerIsReused: Story = {
  beforeEach: () => { mockPersonCards(PROJECT, [buildPersonCard()]); },
  render: () => inProject(<PrincipalBadge principal={alex} />),
  play: async ({ canvasElement }) => {
    const name = within(canvasElement).getByText("Alex Morgan");
    await userEvent.click(name);
    await waitFor(async () => expect(await body().findByRole("tooltip")).toHaveTextContent("@morgana"));
    await userEvent.keyboard("{Escape}");
    await userEvent.click(name);
    await waitFor(async () => expect(await body().findByRole("tooltip")).toHaveTextContent("@morgana"));
    const reads = (api.get as unknown as { mock: { calls: string[][] } }).mock.calls.filter(([path]) => path.includes("/people/"));
    await expect(reads).toHaveLength(1);
  },
};

/** A long name, email and role list wrap inside the card and never push it past the window; the badges in the rows keep their shape. */
export const LongText: Story = {
  beforeEach: () => {
    mockPersonCards(PROJECT, [buildPersonCard({
      display_name: stressText(true, "Alex Morgan"), email: `${"a".repeat(80)}@example.com`,
      module_roles: [stressText(true, "Compliance officer", "word")],
    })]);
  },
  render: () => inProject(
    <TextStress
      width={420}
      render={(long) => (
        <ul style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 8 }}>
          <li data-stress-row style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span style={{ flex: "1 1 0", minWidth: 0 }}>
              <PrincipalBadge principal={{ ...alex, label: stressText(long, "Alex Morgan") }} />
            </span>
            <button className="btn" style={{ flex: "none" }}>Edit</button>
          </li>
        </ul>
      )}
    />,
  ),
  play: async ({ canvasElement }) => {
    await expectStressStable(canvasElement);
    const long = canvasElement.querySelector<HTMLElement>('[data-stress="long"]')!;
    await userEvent.click(long.querySelector<HTMLElement>(".person-trigger")!);
    const card = await body().findByRole("tooltip");
    await waitFor(() => expect(card).toHaveTextContent("Project roles"));
    const box = card.getBoundingClientRect();
    await expect(box.left).toBeGreaterThanOrEqual(0);
    await expect(box.right).toBeLessThanOrEqual(window.innerWidth);
    await expect(card.scrollWidth).toBeLessThanOrEqual(card.clientWidth + 1);
  },
};

export const DarkTheme: Story = { ...ProjectCard, globals: { theme: "dark" } };
