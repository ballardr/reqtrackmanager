import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { MatricesTab } from "./MatricesTab";
import { buildChain, buildMatrix, buildMatrixOptions, RULE_PROJECT_ID } from "./ruleFixtures";

function mockApis(canManage = true) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.endsWith("/matrices/options")) return buildMatrixOptions();
    if (path.endsWith("/matrices")) {
      return { can_manage: canManage, matrices: [buildMatrix(), buildMatrix({ id: "matrix-2", name: "Own matrix", source: "project", can_edit: canManage, can_hide: false })] };
    }
    if (path.includes("/view?")) return buildChain();
    throw new Error(`Unmocked GET: ${path}`);
  });
  spyOn(api, "getForBlob").mockResolvedValue(new Blob(["a"]));
}

const meta: Meta<typeof MatricesTab> = {
  title: "Modules/Traceability/MatricesTab",
  component: MatricesTab,
  args: { projectId: RULE_PROJECT_ID },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof MatricesTab>;

/** Choosing a matrix generates it, and its files are offered from one menu. */
export const OpensAndDownloadsAMatrix: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Requirements to actions" }));
    await expect(await canvas.findByRole("table", { name: "Traceability matrix" })).toBeInTheDocument();
    await expect(canvas.getByText("3 first-column records, 3 rows, 1 with a gap.")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Matrix actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "PDF" }));
    await waitFor(() => expect(api.getForBlob).toHaveBeenCalledWith(expect.stringContaining("/matrices/matrix-1/export?layout=chain&format=pdf")));
  },
};

/** Generating again and downloading each say they are working; the previous rows stay until the next arrive. */
export const SaysWhenItIsGeneratingAndDownloading: Story = {
  beforeEach: () => {
    mockApis();
    let views = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/matrices/options")) return buildMatrixOptions();
      if (path.endsWith("/matrices")) return { can_manage: true, matrices: [buildMatrix()] };
      if (path.includes("/view?")) return views++ === 0 ? buildChain() : new Promise(() => {});
      throw new Error(`Unmocked GET: ${path}`);
    });
    spyOn(api, "getForBlob").mockReturnValue(new Promise(() => {}));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("button", { name: "Requirements to actions" }));
    await canvas.findByRole("table", { name: "Traceability matrix" });
    await userEvent.click(canvas.getByRole("button", { name: "Matrix actions" }));
    await userEvent.click(await within(document.body).findByRole("menuitem", { name: "PDF" }));
    await expect(await canvas.findByText("Preparing the download…")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("checkbox", { name: "Gaps only" }));
    await expect(await canvas.findByText("Generating the matrix…")).toBeInTheDocument();
    await expect(canvas.getByRole("table", { name: "Traceability matrix" })).toBeInTheDocument();
  },
};

/** A person who may not manage matrices starts an unsaved one from a template. */
export const ReadOnlyGeneratesFromATemplate: Story = {
  beforeEach: () => {
    mockApis(false);
    spyOn(api, "post").mockResolvedValue(buildChain());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    const page = within(document.body);
    await canvas.findByRole("table", { name: "Traceability matrices" });
    await userEvent.click(canvas.getByRole("button", { name: "List actions" }));
    await userEvent.click(await page.findByRole("menuitem", { name: "Generate from a template" }));
    const chooser = within(await page.findByRole("dialog", { name: "Unsaved matrix from template" }));
    await userEvent.selectOptions(chooser.getByRole("combobox", { name: "Template" }), "verifying_actions");
    await userEvent.click(chooser.getByRole("button", { name: "Continue" }));
    const editor = within(await page.findByRole("dialog", { name: "Unsaved matrix" }));
    await userEvent.click(editor.getByRole("button", { name: "Generate" }));
    await expect(await canvas.findByRole("region", { name: "Unsaved matrix" })).toBeInTheDocument();
    await expect(canvas.queryByRole("button", { name: "Save as a matrix" })).not.toBeInTheDocument();
  },
};

/** A person who may not manage matrices can still generate one, saved or not. */
export const ReadOnly: Story = {
  beforeEach: () => { mockApis(false); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await canvas.findByRole("table", { name: "Traceability matrices" });
    await expect(canvas.queryByRole("button", { name: "New matrix" })).not.toBeInTheDocument();
  },
};

/** Long and unbroken names leave the table's shape unchanged. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/matrices/options")) return buildMatrixOptions();
      if (path.endsWith("/matrices")) {
        const long = reads++ > 0;
        return { can_manage: true, matrices: [buildMatrix({ name: stressText(long, "Matrix"), description: stressText(long, "Description", "word"), source: "profile", source_name: stressText(long, "Safety") })] };
      }
      throw new Error(`Unmocked GET: ${path}`);
    });
  },
  render: (args) => <TextStress width={900} render={() => <MatricesTab {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("table", { name: "Traceability matrices" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
