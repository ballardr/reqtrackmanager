import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api, setAuthToken } from "../../api/client";
import type { User } from "../../api/types";
import { useAuth } from "../../context/AuthContext";
import { AuthContext } from "../../context/AuthContextValue";
import { buildUser, withAuth } from "../../testing/storybook-helpers";
import { useComplianceStatusOrganizations } from "./useComplianceNavVisibility";
import { useOrgComplianceStatus } from "./useOrgComplianceStatus";

/**
 * What the compliance module keeps outside React state is never shown to the next person to use the same tab:
 * signing out does not reload the page.
 */
const meta: Meta = { title: "Modules/Compliance/Session caches" };
export default meta;

type Story = StoryObj;

function Visibility() {
  const { ids, loaded } = useComplianceStatusOrganizations();
  return <p>{loaded ? `Status organisations: ${ids.join(", ") || "none"}` : "Loading"}</p>;
}

function SwitchingUsers({ users }: { users: User[] }) {
  const auth = useAuth();
  const [index, setIndex] = useState(0);
  return (
    <AuthContext.Provider value={{ ...auth, user: users[index] }}>
      <button type="button" className="btn" onClick={() => setIndex(1)}>Switch user</button>
      <Visibility />
    </AuthContext.Provider>
  );
}

let answerSecond: () => void = () => undefined;

/** Another user reads "loading" until their own answer arrives, never the previous user's organisations. */
export const AnotherUserNeverReadsThePreviousAnswer: Story = {
  decorators: [withAuth(buildUser())],
  render: () => <SwitchingUsers users={[buildUser(), buildUser()]} />,
  beforeEach: () => {
    let calls = 0;
    const second = new Promise<void>((resolve) => { answerSecond = resolve; });
    spyOn(api, "get").mockImplementation(async () => {
      calls += 1;
      if (calls === 1) return { visible: true, status_organization_ids: ["org-first"] };
      await second;
      return { visible: true, status_organization_ids: ["org-second"] };
    });
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("Status organisations: org-first")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Switch user" }));
    await expect(canvas.getByText("Loading")).toBeInTheDocument();
    answerSecond();
    await expect(await canvas.findByText("Status organisations: org-second")).toBeInTheDocument();
  },
};

function Rows({ orgId }: { orgId: string }) {
  const rows = useOrgComplianceStatus(orgId);
  return <p>{rows === null ? "Loading" : `${rows.length} rows`}</p>;
}

function Remounting() {
  const [shown, setShown] = useState(true);
  return (
    <>
      <button type="button" className="btn" onClick={() => { setAuthToken(null); setShown(false); }}>Sign out</button>
      <button type="button" className="btn" onClick={() => setShown(true)}>Show again</button>
      {shown ? <Rows orgId="org-session-cache" /> : null}
    </>
  );
}

/** Ending the session empties the organisation's cached rows, so they are read again for whoever signs in next. */
export const SigningOutEmptiesTheCachedRows: Story = {
  render: () => <Remounting />,
  beforeEach: () => {
    let calls = 0;
    spyOn(api, "get").mockImplementation(async () => (++calls === 1 ? [{}, {}] : []));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(await canvas.findByText("2 rows")).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Sign out" }));
    await userEvent.click(canvas.getByRole("button", { name: "Show again" }));
    await waitFor(() => expect(canvas.getByText("0 rows")).toBeInTheDocument());
  },
};
