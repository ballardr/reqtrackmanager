import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, screen, userEvent, within } from "storybook/test";

import { buildUser, withAuth, withToast } from "../../../testing/storybook-helpers";
import { ComparisonFormModal } from "./ComparisonFormModal";
import { buildComparison, COMPARISON_TYPES, ENFORCING, mockComparisonReads, PROJECT_ID } from "./fixtures";

const onUpdate = fn();

const meta: Meta<typeof ComparisonFormModal> = {
  title: "Modules/Decisions/Comparisons/ComparisonFormModal",
  component: ComparisonFormModal,
  args: {
    types: COMPARISON_TYPES, orgUsers: [], organizationId: "org-1", projectId: PROJECT_ID, currentUserId: "user-1", onCancel: fn(),
    onCreate: fn(),
  },
  decorators: [withToast(), withAuth(buildUser({ id: "user-1", display_name: "Alex Morgan" }))],
  beforeEach: () => mockComparisonReads(),
};
export default meta;

type Story = StoryObj<typeof ComparisonFormModal>;

/** What the type's template brings is stated, and can be left out. */
export const CreateStatesTheTemplate: Story = {
  play: async ({ args }) => {
    const dialog = within(await screen.findByRole("dialog", { name: "New comparison" }));
    await expect(dialog.getByText(/^Everyone who can read this comparison/)).toBeInTheDocument();
    await expect(dialog.getByText(/^2 evaluation criteria \(Fit with the need, Meets the security policy\)/)).toBeInTheDocument();
    await userEvent.type(dialog.getByRole("textbox", { name: "Title" }), "Choose a broker");
    await userEvent.click(dialog.getByRole("checkbox", { name: "Start with the type's template" }));
    await expect(dialog.getByText("The comparison starts without evaluation criteria.")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(args.onCreate).toHaveBeenCalledWith(
      {
        title: "Choose a broker", comparison_type_id: "ct-1", question: null, owner: { type: "user", id: "user-1" }, moderator: null,
        due_date: null, apply_template: false,
      }, [], [],
    );
  },
};

/** A type without a template offers none. */
export const ATypeWithoutATemplate: Story = {
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Comparison type" }), "Tool trial");
    await expect(dialog.queryByRole("checkbox", { name: "Start with the type's template" })).not.toBeInTheDocument();
  },
};

/** An edit keeps a type the project does not offer, and adds the summary and the recommendation. */
export const Edit: Story = {
  render: (args) => (
    <ComparisonFormModal
      types={COMPARISON_TYPES} orgUsers={[]} organizationId="org-1" projectId={PROJECT_ID} onCancel={args.onCancel}
      initial={buildComparison({ comparison_type_id: "gone", comparison_type_name: "Retired type" })} onUpdate={onUpdate}
    />
  ),
  play: async () => {
    const dialog = within(await screen.findByRole("dialog", { name: "Edit CMP-001" }));
    await expect(dialog.getByRole("option", { name: "Retired type" })).toBeInTheDocument();
    await userEvent.type(dialog.getByRole("textbox", { name: "Recommendation" }), "Use the queue.");
    await userEvent.click(dialog.getByRole("button", { name: "Save" }));
    await expect(onUpdate).toHaveBeenCalledWith(expect.objectContaining({ comparison_type_id: "gone", recommendation: "Use the queue.", summary: null }));
  },
};

const ENFORCING_TYPES = COMPARISON_TYPES.map((type) => (type.id === "ct-1" ? { ...type, template: ENFORCING } : type));

/** Without the template, the criteria the type enforces are still named. */
export const CreateNamesTheEnforcedCriteria: Story = {
  args: { types: ENFORCING_TYPES },
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("checkbox", { name: "Start with the type's template" }));
    await expect(dialog.getByText("The comparison starts with the enforced criteria only: Meets the security policy.")).toBeInTheDocument();
  },
};

/** A new type says which criteria it adds before it is saved. */
export const ANewTypeNamesWhatItAdds: Story = {
  render: (args) => (
    <ComparisonFormModal
      types={ENFORCING_TYPES} orgUsers={[]} organizationId="org-1" projectId={PROJECT_ID} onCancel={args.onCancel}
      initial={buildComparison({ comparison_type_id: "ct-3", comparison_type_name: "Tool trial" })} onUpdate={onUpdate}
    />
  ),
  play: async () => {
    const dialog = within(await screen.findByRole("dialog"));
    await expect(dialog.queryByText(/enforces are added/)).not.toBeInTheDocument();
    await userEvent.selectOptions(dialog.getByRole("combobox", { name: "Comparison type" }), "Solution selection");
    await expect(dialog.getByText("The criteria this type enforces are added where they are missing: Meets the security policy.")).toBeInTheDocument();
  },
};
