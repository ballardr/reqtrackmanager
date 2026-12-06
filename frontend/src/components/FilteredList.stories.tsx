import type { Meta, StoryObj } from "@storybook/react-vite";
import { page } from "vitest/browser";
import { useState } from "react";
import { expect, userEvent, waitFor, within } from "storybook/test";

import { expectStressStable, stressText } from "../testing/stressFixtures";
import { TextStress } from "../testing/TextStress";
import { buildUser, withStatefulAuth } from "../testing/storybook-helpers";
import { CellText } from "./CellText";
import { DirectoryTable } from "./DirectoryTable";
import { FilterCheckbox } from "./FilterPanel";
import { FilterSelect } from "./FilterSelect";
import { FilteredList, SIDE_MIN_WIDTH_PX, type ActiveFilter } from "./FilteredList";

interface Person { id: string; name: string; role: string }

const PEOPLE: Person[] = [
  { id: "1", name: "Alex Morgan", role: "Administrator" },
  { id: "2", name: "Sam Rivera", role: "Member" },
  { id: "3", name: "Jo Chen", role: "Member" },
];

/** A Users-shaped list: a search, a role select and a checkbox, a table and an Add button. `width` is the box the list is
 * given, which is what decides the arrangement, whatever the window. */
function Interactive({ width, searchOnly = false, long = false }: { width: number; searchOnly?: boolean; long?: boolean }) {
  const [search, setSearch] = useState("");
  const [role, setRole] = useState("");
  const [stale, setStale] = useState(false);
  const rows = PEOPLE.filter((p) => (!role || p.role === role) && p.name.toLowerCase().includes(search.toLowerCase()));
  const active: ActiveFilter[] = [
    ...(role ? [{ key: "role", label: stressText(long, `Role: ${role}`), onRemove: () => setRole("") }] : []),
    ...(stale ? [{ key: "stale", label: stressText(long, "Not signed in recently"), onRemove: () => setStale(false) }] : []),
  ];
  return (
    <div style={{ width }}>
      <FilteredList
        sectionKey="story" total={PEOPLE.length} matching={rows.length}
        search={search} onSearchChange={setSearch} searchPlaceholder="Search by name"
        activeFilters={active} onClearFilters={() => { setRole(""); setStale(false); }}
        toolbar={<button type="button" className="btn btn-primary">Add user</button>}
        filters={searchOnly ? undefined : (
          <>
            <FilterSelect label="Role" value={role} onChange={setRole} allLabel="All roles" options={[{ value: "Administrator", label: "Administrator" }, { value: "Member", label: "Member" }]} />
            <FilterCheckbox label="Not signed in recently" checked={stale} onChange={setStale} />
          </>
        )}
      >
        <DirectoryTable
          ariaLabel="People" rows={rows} rowKey={(p) => p.id}
          columns={[
            { key: "name", label: "Name", render: (p) => <CellText lines={2}>{stressText(long, p.name)}</CellText> },
            { key: "role", label: "Role", render: (p) => p.role },
          ]}
          emptyState={<p className="text-muted">No people found.</p>}
        />
      </FilteredList>
    </div>
  );
}

const meta: Meta<typeof Interactive> = {
  title: "Components/FilteredList",
  component: Interactive,
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} }))],
};
export default meta;

type Story = StoryObj<typeof Interactive>;

/** With room the filters are a side card: its title, the result count, the search and each field labelled, and no Filters button. */
export const WideShowsSideCard: Story = {
  args: { width: SIDE_MIN_WIDTH_PX + 100 },
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvasElement.querySelector("[data-mode]")).toHaveAttribute("data-mode", "side"));
    await expect(canvas.getByRole("heading", { name: "Filters" })).toBeInTheDocument();
    await expect(canvas.getByText("3 total")).toBeInTheDocument();
    await expect(canvas.getByPlaceholderText("Search by name")).toBeInTheDocument();
    await expect(canvas.getByLabelText("Role")).toBeInTheDocument();
    await expect(canvas.getByRole("checkbox", { name: "Not signed in recently" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: /^Filters/ })).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add user" })).toBeInTheDocument();
  },
};

/** Without room one toolbar sits above the list: search and count at the left, the Filters button and Add at the right; the fields are
 * not drawn until the button opens them. */
export const NarrowShowsToolbar: Story = {
  args: { width: 700 },
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvasElement.querySelector("[data-mode]")).toHaveAttribute("data-mode", "bar"));
    await expect(canvas.getByPlaceholderText("Search by name")).toBeInTheDocument();
    await expect(canvas.getByText("3 total")).toBeInTheDocument();
    await expect(canvas.queryByRole("heading", { name: "Filters" })).not.toBeInTheDocument();
    await expect(canvas.queryByLabelText("Role")).not.toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Filters" })).toBeInTheDocument();
    await expect(canvas.getByRole("button", { name: "Add user" })).toBeInTheDocument();
  },
};

/** The arrangement follows the list's own box, not the window: a wide window with a narrow box still shows the toolbar. */
export const BoxNotWindowDecides: Story = {
  args: { width: SIDE_MIN_WIDTH_PX - 1 },
  play: async ({ canvasElement }) => {
    await page.viewport(1800, 900);
    await waitFor(() => expect(canvasElement.querySelector("[data-mode]")).toHaveAttribute("data-mode", "bar"));
  },
};

/** The Filters button opens the fields; a filter in use is counted on the button and shown as a chip that removes it. */
export const FiltersPopoverCountsAndChips: Story = {
  args: { width: 700 },
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Filters" }));
    const popover = within(document.body);
    await userEvent.click(await popover.findByRole("checkbox", { name: "Not signed in recently" }));
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Filters (1)" })).toBeInTheDocument());
    const chips = within(canvas.getByRole("list", { name: "Active filters" }));
    await expect(chips.getByText("Not signed in recently")).toBeInTheDocument();
    await userEvent.click(chips.getByRole("button", { name: "Remove the filter Not signed in recently" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Filters" })).toBeInTheDocument());
    await expect(canvas.queryByRole("list", { name: "Active filters" })).not.toBeInTheDocument();
  },
};

/** Two or more chips add one button that clears them all. */
export const ClearAllFilters: Story = {
  args: { width: 700 },
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Filters" }));
    const popover = within(document.body);
    await userEvent.click(await popover.findByRole("checkbox", { name: "Not signed in recently" }));
    await userEvent.selectOptions(popover.getByLabelText("Role"), "Member");
    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(canvas.getByRole("button", { name: "Filters (2)" })).toBeInTheDocument());
    await userEvent.click(canvas.getByRole("button", { name: "Clear all filters" }));
    await waitFor(() => expect(canvas.getByRole("button", { name: "Filters" })).toBeInTheDocument());
  },
};

/** A list whose only filter is the search always uses the toolbar, however wide: a side card holding one field costs the list its width. */
export const SearchOnlyUsesToolbarAtAnyWidth: Story = {
  args: { width: SIDE_MIN_WIDTH_PX + 300, searchOnly: true },
  play: async ({ canvasElement }) => {
    await page.viewport(1800, 900);
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvasElement.querySelector("[data-mode]")).toHaveAttribute("data-mode", "bar"));
    await expect(canvas.queryByRole("button", { name: /^Filters/ })).not.toBeInTheDocument();
    await expect(canvas.getByPlaceholderText("Search by name")).toBeInTheDocument();
    await userEvent.type(canvas.getByPlaceholderText("Search by name"), "jo");
    await expect(canvas.getByText("Showing 1 matching · 3 total")).toBeInTheDocument();
  },
};

/** Long chip text and a long name keep the toolbar and the table inside the box in both arrangements. */
export const LongText: Story = {
  render: () => (
    <TextStress width={700} render={(long) => <Interactive width={700} long={long} />} />
  ),
  play: async ({ canvasElement }) => {
    await page.viewport(1400, 900);
    const canvas = within(canvasElement);
    for (const filters of canvas.getAllByRole("button", { name: "Filters" })) {
      await userEvent.click(filters);
      await userEvent.click(await within(document.body).findByRole("checkbox", { name: "Not signed in recently" }));
      await userEvent.keyboard("{Escape}");
    }
    await expectStressStable(canvasElement);
    for (const box of Array.from(canvasElement.querySelectorAll<HTMLElement>("[data-stress]"))) {
      await expect(box.scrollWidth).toBeLessThanOrEqual(box.clientWidth + 1);
    }
  },
};

export const LightTheme: Story = { ...WideShowsSideCard, globals: { theme: "light" } };
export const DarkTheme: Story = { ...WideShowsSideCard, globals: { theme: "dark" } };
