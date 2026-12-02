import type { Meta, StoryObj } from "@storybook/react-vite";
import { expectStressStable, stressText } from "../../testing/stressFixtures";
import { TextStress } from "../../testing/TextStress";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../../api/client";
import { buildUser, withRouter, withStatefulAuth, withToast } from "../../testing/storybook-helpers";
import { buildException } from "./exceptionFixtures";
import { RecordExceptionsCard } from "./RecordExceptionsCard";
import { buildRecordStatus, RULE_PROJECT_ID } from "./ruleFixtures";

function mockApis(exceptions = [buildException()], rules = buildRecordStatus().rules) {
  spyOn(api, "get").mockImplementation(async (path: string) => {
    if (path.includes("/exceptions?")) return exceptions;
    if (path.includes("/status/requirement/")) return buildRecordStatus({ rules });
    if (path.endsWith(`/projects/${RULE_PROJECT_ID}`)) return { id: RULE_PROJECT_ID, organization_id: "org-1" };
    if (path.includes("/users")) return [];
    return [];
  });
}

const meta: Meta<typeof RecordExceptionsCard> = {
  title: "Modules/Traceability/RecordExceptionsCard",
  component: RecordExceptionsCard,
  args: { projectId: RULE_PROJECT_ID, artefactType: "requirement", artefactId: "req-1" },
  decorators: [withStatefulAuth(buildUser({ ui_preferences: {} })), withRouter("/"), withToast()],
};
export default meta;

type Story = StoryObj<typeof RecordExceptionsCard>;

/** The record's exceptions with whether each covers, and the request dialog for this record. */
export const ListsAndRequestsExceptions: Story = {
  beforeEach: () => { mockApis(); },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByRole("link", { name: "Exception to Requirements are verified" })).toBeInTheDocument();
    await expect(canvas.getByText("Covering")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "New exception" }));
    const dialog = within(await within(document.body).findByRole("dialog", { name: "Request an exception" }));
    await expect(await dialog.findByRole("combobox", { name: "Rule" })).toBeInTheDocument();
    await expect(dialog.queryByRole("combobox", { name: "Record type" })).not.toBeInTheDocument();
  },
};

/** A record no rule applies to, with no exception, has no card. */
export const HiddenWhenThereIsNothingToExcept: Story = {
  beforeEach: () => { mockApis([], []); },
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(api.get).toHaveBeenCalledWith(expect.stringContaining("/status/requirement/req-1")));
    await expect(within(canvasElement).queryByRole("region", { name: "Exceptions" })).not.toBeInTheDocument();
  },
};

/** A long title keeps its badges on its row. */
export const LongText: Story = {
  beforeEach: () => {
    let reads = 0;
    spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.includes("/exceptions?")) {
        const long = reads++ > 0;
        return [buildException({ title: stressText(long, "Exception") }), buildException({ id: "tex-2", title: stressText(long, "Another", "word") })];
      }
      return buildRecordStatus();
    });
  },
  render: (args) => <TextStress width={640} render={() => <RecordExceptionsCard {...args} />} />,
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getAllByRole("region", { name: "Exceptions" })).toHaveLength(2));
    await expectStressStable(canvasElement);
  },
};
