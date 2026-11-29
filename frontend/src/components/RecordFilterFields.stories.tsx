import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, userEvent, waitFor, within } from "storybook/test";
import { useLocation } from "react-router-dom";

import { useTagFilter } from "../hooks/useTagFilter";
import { buildRecordExtensionsApi } from "../testing/recordExtensionsFixtures";
import { withRouter } from "../testing/storybook-helpers";
import { RecordFilterFields } from "./RecordFilterFields";

/** The module filters of a list, with the address they are kept in. */
function Host() {
  const filter = useTagFilter();
  const location = useLocation();
  return (
    <div className="stack">
      <RecordFilterFields projectId="p-1" artefactType="requirement" filter={filter} api={buildRecordExtensionsApi()} />
      <output>{location.search}</output>
    </div>
  );
}

const meta: Meta<typeof Host> = { title: "Components/RecordFilterFields", component: Host };
export default meta;

type Story = StoryObj<typeof Host>;

/** A filter a module offers is a checkbox, kept in the address. */
export const KeptInTheAddress: Story = {
  decorators: [withRouter("/list")],
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(await canvas.findByRole("checkbox", { name: "Orphans only" }));
    await expect(canvas.getByRole("status")).toHaveTextContent("record_filter=orphans");
  },
};

/** A filter in the address that the list does not offer is removed, since the server would refuse the list. */
export const DropsAFilterNoLongerOffered: Story = {
  decorators: [withRouter("/list?record_filter=retired")],
  play: async ({ canvasElement }) => {
    await waitFor(() => expect(within(canvasElement).getByRole("status")).toHaveTextContent(/^$/));
  },
};
