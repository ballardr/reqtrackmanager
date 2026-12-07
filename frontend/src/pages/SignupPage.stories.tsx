import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, spyOn, userEvent, waitFor, within } from "storybook/test";

import { ApiError, api } from "../api/client";
import type { SignupConfig } from "../api/types";
import { requiredCaptions } from "../testing/requiredMarkers";
import { buildUser, withAuth, withRouter } from "../testing/storybook-helpers";
import { SignupPage } from "./SignupPage";

function mockSignupConfig(config: SignupConfig) {
  spyOn(api, "get").mockResolvedValue(config);
}

// Stable mock reference, reconfigured per story via `beforeEach` (see
// LoginPage.stories.tsx's `loginMock`): the page is not fully remounted between
// stories in this file.
const signupMock = fn();

const meta: Meta<typeof SignupPage> = {
  title: "Pages/SignupPage",
  component: SignupPage,
  decorators: [withAuth(null, { signup: signupMock })],
};
export default meta;

type Story = StoryObj<typeof SignupPage>;

export const AlwaysOn: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => {
    mockSignupConfig({ signup_mode: "always_on", self_signup_organizations: [] });
    signupMock.mockResolvedValue(buildUser());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Create an account")).toBeInTheDocument());
    await expect(canvas.queryByText(/participating organisations/)).not.toBeInTheDocument();
  },
};

export const OrgSpecifiedShowsHint: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => mockSignupConfig({ signup_mode: "org_specified", self_signup_organizations: [{ id: "org-1", name: "Acme Corp" }] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText(/participating organisations/)).toBeInTheDocument());
  },
};

/** Signup disabled deployment-wide with no invite token — the form is
 * replaced entirely with an "unavailable" message. */
export const DisabledUnavailable: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => mockSignupConfig({ signup_mode: "disabled", self_signup_organizations: [] }),
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("Public sign-up is not available for this deployment.")).toBeInTheDocument());
    await expect(canvas.queryByLabelText("Display name")).not.toBeInTheDocument();
  },
};

export const InviteTokenBypassesDisabledMode: Story = {
  decorators: [withRouter("/signup?invite=abc123")],
  beforeEach: () => {
    mockSignupConfig({ signup_mode: "disabled", self_signup_organizations: [] });
    signupMock.mockResolvedValue(buildUser());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByText("You have been invited — complete your account below.")).toBeInTheDocument());
  },
};

export const SignupError: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => {
    mockSignupConfig({ signup_mode: "always_on", self_signup_organizations: [] });
    signupMock.mockRejectedValue(new ApiError(409, "Could not create your account."));
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText("Display name")).toBeInTheDocument());
    await userEvent.type(canvas.getByLabelText("Display name"), "Alex Morgan");
    await userEvent.type(canvas.getByLabelText("Email"), "alex@example.com");
    await userEvent.type(canvas.getByLabelText("Password"), "password123");
    await userEvent.click(canvas.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(canvas.getByText("Could not create your account.")).toBeInTheDocument());
  },
};

/** The optional name parts are sent with the sign-up; only the display name, email and password are required. */
export const NamePartsAreOptionalAndSent: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => {
    mockSignupConfig({ signup_mode: "always_on", self_signup_organizations: [] });
    signupMock.mockClear();
    signupMock.mockResolvedValue(buildUser());
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText(/^Display name/)).toBeInTheDocument());
    await expect(requiredCaptions(canvasElement)).toEqual(["Display name", "Email", "Password"]);
    await userEvent.type(canvas.getByLabelText(/^Display name/), "Alex Morgan");
    await userEvent.type(canvas.getByLabelText(/^Given name/), "Alex");
    await userEvent.type(canvas.getByLabelText(/^Family name/), "Morgan");
    await userEvent.type(canvas.getByLabelText(/^Email/), "alex@example.com");
    await userEvent.type(canvas.getByLabelText(/^Password/), "Own-Choice-Password-3!");
    await userEvent.click(canvas.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(signupMock).toHaveBeenCalledWith(
      "alex@example.com", "Own-Choice-Password-3!", "Alex Morgan", undefined, { given_name: "Alex", family_name: "Morgan" },
    ));
  },
};

export const LightTheme: Story = { ...AlwaysOn, globals: { theme: "light" } };
export const DarkTheme: Story = { ...AlwaysOn, globals: { theme: "dark" } };

/** The deployment asks for the email address to be confirmed: no session is issued, the page says to check the
 * email, and the email can be sent again. */
export const AwaitsEmailConfirmation: Story = {
  decorators: [withRouter("/signup")],
  beforeEach: () => {
    spyOn(api, "get").mockResolvedValue({ signup_mode: "always_on", self_signup_organizations: [] });
    spyOn(api, "post").mockResolvedValue({ detail: "sent" });
    signupMock.mockResolvedValue(null);
  },
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByLabelText(/^Display name/)).toBeInTheDocument());
    await userEvent.type(canvas.getByLabelText(/^Display name/), "Newcomer");
    await userEvent.type(canvas.getByLabelText(/^Email/), "newcomer@example.com");
    await userEvent.type(canvas.getByLabelText(/^Password/), "Own-Choice-Password-3!");
    await userEvent.click(canvas.getByRole("button", { name: "Create account" }));
    await expect(await canvas.findByRole("heading", { name: "Check your email" })).toBeInTheDocument();
    await userEvent.click(canvas.getByRole("button", { name: "Send the email again" }));
    await waitFor(() =>
      expect(api.post).toHaveBeenCalledWith("/api/v1/auth/resend-confirmation", { email: "newcomer@example.com" }),
    );
    await expect(await canvas.findByRole("status")).toHaveTextContent("on its way");
  },
};
