import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";

import { AuthContext } from "../context/AuthContextValue";
import { applyUiPreferencePatch } from "../context/uiPreferencePatch";
import { buildUser } from "../testing/storybook-helpers";
import { CollapsibleSection } from "./CollapsibleSection";
import { InHeading } from "./headingActions";

/** `useUiPreference` (which CollapsibleSection uses to remember collapsed state) reads and writes through
 * `useAuth()`, so stories sit in a stateful `AuthContext.Provider` and toggling is observable across a re-render. */
function Interactive({ variant = "card" as "card" | "plain", defaultCollapsed = false, problem = undefined as string | undefined, collapsible = true, help = undefined as string | undefined, headingActions = false }) {
  const [user, setUser] = useState(buildUser({ ui_preferences: {} }));
  return (
    <AuthContext.Provider
      value={{
        user,
        loading: false,
        login: async () => {
          throw new Error("not mocked");
        },
        signup: async () => {
          throw new Error("not mocked");
        },
        verify2fa: async () => {
          throw new Error("not mocked");
        },
        logout: () => {},
        refreshUser: async () => {},
        setUiPreference: (key, value) =>
          setUser((u) => ({ ...u, ui_preferences: applyUiPreferencePatch(u.ui_preferences, { [key]: value }) })),
        setUiPreferences: async (patch) =>
          setUser((u) => ({ ...u, ui_preferences: applyUiPreferencePatch(u.ui_preferences, patch) })),
      }}
    >
      <CollapsibleSection sectionKey="storyExample" title="Personal access tokens" variant={variant} defaultCollapsed={defaultCollapsed}
        problem={problem} collapsible={collapsible} help={help} headingActions={headingActions}>
        <p style={{ margin: 0 }}>Section content goes here.</p>
        {headingActions && <InHeading><button type="button" className="btn btn-primary btn--fit">Add token</button></InHeading>}
      </CollapsibleSection>
    </AuthContext.Provider>
  );
}

const meta: Meta<typeof Interactive> = {
  title: "Components/CollapsibleSection",
  component: Interactive,
};
export default meta;

type Story = StoryObj<typeof Interactive>;

export const ExpandedCardVariant: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Section content goes here.")).toBeInTheDocument();
    const header = canvas.getByRole("button", { name: "Personal access tokens section" });
    await expect(header).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(header);
    await expect(canvas.queryByText("Section content goes here.")).not.toBeInTheDocument();
  },
};

export const CollapsedByDefault: Story = {
  args: { defaultCollapsed: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.queryByText("Section content goes here.")).not.toBeInTheDocument();
    const header = canvas.getByRole("button", { name: "Personal access tokens section" });
    await expect(header).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(header);
    await expect(canvas.getByText("Section content goes here.")).toBeInTheDocument();
  },
};

export const PlainVariant: Story = {
  args: { variant: "plain" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByText("Section content goes here.")).toBeInTheDocument();
  },
};

/** The only section of a page is a headed card with no toggle, however a stored preference reads. */
export const NotCollapsible: Story = {
  args: { collapsible: false, defaultCollapsed: true },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { name: "Personal access tokens" })).toBeVisible();
    await expect(canvas.getByText("Section content goes here.")).toBeVisible();
    await expect(canvas.queryByRole("button", { name: "Personal access tokens section" })).toBeNull();
  },
};

/** Help for the whole section sits beside the heading and opens without toggling the bar. */
export const HelpBesideTheHeading: Story = {
  args: { help: "What this section holds." },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByRole("button", { name: "Help: Personal access tokens" }));
    await expect(canvas.getByText("Section content goes here.")).toBeVisible();
  },
};

/** A closed bar carries no pill: it is the title and a chevron. */
export const ClosedBarCarriesNoPill: Story = {
  args: { variant: "plain", defaultCollapsed: true },
  play: async ({ canvasElement }) => {
    const bar = within(canvasElement).getByRole("button", { name: "Personal access tokens section" });
    await expect(bar).toHaveTextContent(/^Personal access tokens$/);
    await expect(bar).not.toHaveAccessibleDescription();
  },
};

/** A section with a problem stays open, whatever was stored, and its toggle is inert; the problem is in the bar's name. */
export const AProblemHoldsTheSectionOpen: Story = {
  args: { variant: "plain", defaultCollapsed: true, problem: "1 problem" },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const bar = canvas.getByRole("button", { name: "Personal access tokens 1 problem section" });
    await expect(bar).toHaveAttribute("aria-expanded", "true");
    await expect(bar).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(bar);
    await expect(canvas.getByText("Section content goes here.")).toBeVisible();
  },
};

export const LightTheme: Story = { globals: { theme: "light" } };
export const DarkTheme: Story = { globals: { theme: "dark" } };

/** A list in the section draws its Add control in the heading row, beside the title and the (?), outside the toggle; a closed
 * section shows no Add control. */
export const HeadingActions: Story = {
  args: { headingActions: true, help: "What the section holds." },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const toggle = canvas.getByRole("button", { name: "Personal access tokens section" });
    const add = await canvas.findByRole("button", { name: "Add token" });
    await expect(toggle).not.toContainElement(add);
    await expect(toggle).not.toContainElement(canvas.getByRole("button", { name: "Help: Personal access tokens" }));
    await expect(add.parentElement?.parentElement).toBe(toggle.parentElement?.parentElement);
    await userEvent.click(toggle);
    await expect(canvas.queryByRole("button", { name: "Add token" })).not.toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Personal access tokens section" }));
    await expect(await canvas.findByRole("button", { name: "Add token" })).toBeInTheDocument();
  },
};
