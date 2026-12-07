/**
 * Module: components/GroupHistoryPanel.stories
 *
 * Stories for the group change history: each kind of change worded, the Group column of the organisation-wide history
 * (a deleted group stays readable), the kind filter and the export, an empty and a failed read, and long names. The
 * calls are an in-memory fake, so the stories stay off the network.
 */
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import type { GroupHistoryApi } from "../api/groupHistory";
import type { GroupHistoryEntry, Principal } from "../api/types";
import { chooseMenuRow } from "../testing/menuTree";
import { buildUser, withStatefulAuth, withToast } from "../testing/storybook-helpers";
import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { GroupHistoryPanel } from "./GroupHistoryPanel";

const BASE = "/api/v1/orgs/org-1/groups/group-1/history";

function person(id: string, label: string): Principal {
  return { type: "user", id, label, member_count: null, exists: true };
}

const ADMIN = person("user-admin", "Robin Shaw");
const ALEX = person("user-alex", "Alex Morgan");
const PLATFORM: Principal = { type: "org_group", id: "group-platform", label: "Platform", member_count: 6, exists: true };

function entry(over: Partial<GroupHistoryEntry> = {}): GroupHistoryEntry {
  return {
    id: "event-1", timestamp: "2026-11-30T23:15:00Z", group_kind: "org_group", group_id: "group-1", group_name: "Engineering",
    group_exists: true, project_id: null, project_name: null, change: "member_added", category: "membership",
    source: "manual", actor: ADMIN, member: ALEX, member_project_name: null, role_kind: null, role_key: null, role_label: null, before: null, after: null,
    ...over,
  };
}

const ENTRIES: GroupHistoryEntry[] = [
  entry({ id: "e1", change: "created", category: "settings", member: null, after: { name: "Engineering" } }),
  entry({ id: "e2" }),
  entry({ id: "e3", change: "member_removed", member: PLATFORM, source: "directory", actor: null }),
  entry({ id: "e4", change: "manager_added", category: "managers", member: ALEX }),
  entry({ id: "e5", change: "manager_changed", category: "managers", member: ALEX, after: { may_appoint: true } }),
  entry({ id: "e6", change: "role_granted", category: "roles", member: null, role_label: "Stakeholder", project_name: "Apollo" }),
  entry({ id: "e7", change: "renamed", category: "settings", member: null, before: { name: "Dev" }, after: { name: "Engineering" } }),
  entry({ id: "e9", change: "member_added", member: null, member_project_name: "Apollo" }),
  entry({ id: "e8", change: "settings_changed", category: "settings", member: null, after: { idp_synced_group_name: "eng-team" } }),
];

/**
 * An in-memory stand-in for the calls.
 *
 * @param entries The history to answer with.
 */
function fakeApi(entries: GroupHistoryEntry[]): GroupHistoryApi {
  return {
    page: fn(async (_path, _query, offset, limit) => ({ entries: entries.slice(offset, offset + limit), total: entries.length })),
    exportFile: fn(async () => new Blob(["a"])),
    people: fn(async () => [ALEX]),
  };
}

const meta: Meta<typeof GroupHistoryPanel> = {
  title: "Components/GroupHistoryPanel",
  component: GroupHistoryPanel,
  decorators: [withToast(), withStatefulAuth(buildUser({ id: "user-admin" }))],
  args: { basePath: BASE, organizationId: "org-1" },
};
export default meta;

type Story = StoryObj<typeof GroupHistoryPanel>;

/** Each kind of change is worded from its recorded values, and the person or group it concerns is named. */
export const WordsEveryChange: Story = {
  args: { api: fakeApi(ENTRIES) },
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Group history" });
    for (const text of [
      "Created the group", "Renamed the group from Dev to Engineering", "Granted the Stakeholder role in Apollo",
      "Changed the directory synchronisation: synchronised from eng-team",
    ]) await expect(within(table).getByText(text)).toBeInTheDocument();
    await expect(within(table).getAllByText("Alex Morgan").length).toBeGreaterThan(0);
    await expect(within(table).getByText("Platform")).toBeInTheDocument();
    await expect(within(table).getByText(/every member of the project Apollo/)).toBeInTheDocument();
    await expect(within(table).getByText(/May appoint managers/)).toBeInTheDocument();
    await expect(within(table).getByText("No person (provisioning or system)")).toBeInTheDocument();
  },
};

/** The organisation-wide history adds the Group column and keeps a deleted group readable. */
export const OrganisationWide: Story = {
  args: {
    basePath: "/api/v1/orgs/org-1/group-history", showGroup: true,
    api: fakeApi([
      entry({ id: "e1", group_name: "Engineering" }),
      entry({ id: "e2", group_id: "group-2", group_name: "Retired team", group_exists: false, change: "deleted", category: "settings", member: null }),
    ]),
  },
  play: async ({ canvasElement }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Group history" });
    await expect(within(table).getByRole("columnheader", { name: /Group/ })).toBeInTheDocument();
    await expect(within(table).getByText("Retired team")).toBeInTheDocument();
    await expect(within(table).getByText("Deleted group")).toBeInTheDocument();
  },
};

/** Choosing a kind asks the server for that kind only. */
export const FiltersByKind: Story = {
  args: { api: fakeApi(ENTRIES) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Group history" });
    await userEvent.click(canvas.getByRole("button", { name: "Kind" }));
    await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Managers" }));
    await waitFor(() => expect(args.api!.page).toHaveBeenLastCalledWith(BASE, expect.objectContaining({ categories: ["managers"] }), 0, 20));
  },
};

/** The oldest change comes first after the Time header is pressed. */
export const OrdersByTime: Story = {
  args: { api: fakeApi(ENTRIES) },
  play: async ({ canvasElement, args }) => {
    const table = await within(canvasElement).findByRole("table", { name: "Group history" });
    await userEvent.click(within(table).getByRole("button", { name: /^Time/ }));
    await waitFor(() => expect(args.api!.page).toHaveBeenLastCalledWith(BASE, expect.objectContaining({ oldestFirst: true }), 0, 20));
  },
};

/** The export is CSV only and asks for the shown filters. */
export const ExportsTheHistory: Story = {
  args: { api: fakeApi(ENTRIES) },
  beforeEach: () => {
    // The browser download needs an object address the story environment does not provide.
    spyOn(URL, "createObjectURL").mockReturnValue("blob:history");
    spyOn(URL, "revokeObjectURL").mockReturnValue(undefined);
  },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Group history" });
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await chooseMenuRow(/CSV/);
    await expect(within(document.body).queryByRole("menuitem", { name: /PDF/ })).not.toBeInTheDocument();
    await waitFor(() => expect(args.api!.exportFile).toHaveBeenCalledWith(BASE, expect.objectContaining({ categories: [] })));
  },
};

/** More changes than a page are read with Load more. */
export const ShowsMore: Story = {
  args: { api: fakeApi(Array.from({ length: 25 }, (_, n) => entry({ id: `e${n}` }))) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Group history" });
    await userEvent.click(await canvas.findByRole("button", { name: /Load more/ }));
    await waitFor(() => expect(args.api!.page).toHaveBeenLastCalledWith(BASE, expect.anything(), 20, 20));
  },
};

export const Empty: Story = {
  args: { api: fakeApi([]) },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("No changes recorded.")).toBeInTheDocument();
  },
};

export const LoadFailure: Story = {
  args: { api: { ...fakeApi([]), page: fn(async () => { throw new Error("down"); }) } },
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByText("The group history could not be loaded.")).toBeInTheDocument();
  },
};

/** Long names in several cells of several rows keep the table's shape. */
export const LongText: Story = {
  render: () => (
    <TextStress
      width={900}
      render={(long) => (
        <GroupHistoryPanel
          basePath={BASE} organizationId="org-1" showGroup
          api={fakeApi([1, 2, 3].map((n) => entry({
            id: `e${n}`, group_name: stressText(long, "Engineering", n === 2 ? "word" : "name"),
            actor: person("user-admin", stressText(long, "Robin Shaw", "word")),
            member: person("user-alex", stressText(long, "Alex Morgan", n === 1 ? "word" : "name")),
          })))}
        />
      )}
    />
  ),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getAllByRole("table")).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};

/** A history beside a button that changes the group's refresh key. */
function GroupThatChanges(props: React.ComponentProps<typeof GroupHistoryPanel>) {
  const [key, setKey] = useState("1");
  return (
    <>
      <button type="button" onClick={() => setKey("2")}>Change the group</button>
      <GroupHistoryPanel {...props} refreshKey={key} />
    </>
  );
}

/** The history is read again when the group's refresh key changes (a member was added beside it). */
export const ReadsAgainWhenTheGroupChanges: Story = {
  render: (args) => <GroupThatChanges {...args} />,
  args: { api: fakeApi(ENTRIES) },
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Group history" });
    await userEvent.click(canvas.getByRole("button", { name: "Change the group" }));
    await waitFor(() => expect(args.api!.page).toHaveBeenCalledTimes(2));
  },
};
