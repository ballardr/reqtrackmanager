import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn, userEvent, waitFor, within } from "storybook/test";

import { api } from "../api/client";
import type { OrgStorage, OrgWorkLimit } from "../api/types";
import { withToast } from "../testing/storybook-helpers";
import { OrgLimitsPanel } from "./OrgLimitsPanel";

const STORAGE: OrgStorage = {
  file_uploads_enabled: true, deployment_uploads_enabled: true, storage_quota_bytes: 2 * 1024 ** 3, storage_quota_unlimited: false,
  default_storage_quota_bytes: 10 * 1024 ** 3, effective_quota_bytes: 2 * 1024 ** 3, quota_source: "organization",
  used_bytes: 1024 ** 3, file_count: 42, warning: false, can_edit: true,
};

const WORK: OrgWorkLimit = {
  work_limit: 3, work_limit_unlimited: false, default_work_limit: 2, effective_limit: 3, limit_source: "organization",
  running: 1, waiting: 4, refused_last_day: 7, can_edit: true,
};

function mockStorage(storage: OrgStorage, work: OrgWorkLimit = WORK) {
  spyOn(api, "get").mockImplementation(async (path: string) => (path.endsWith("/work-limit") ? work : storage) as never);
  spyOn(api, "put").mockImplementation(async (path: string, sent: unknown) => ({
    ...(path.endsWith("/work-limit") ? work : storage), ...(sent as object),
  }) as never);
}

const meta: Meta<typeof OrgLimitsPanel> = {
  title: "Components/OrgLimitsPanel",
  component: OrgLimitsPanel,
  decorators: [withToast()],
  args: { orgId: "org-1" },
};
export default meta;

type Story = StoryObj<typeof OrgLimitsPanel>;

const body = () => within(document.body);

/** The switch, the limit (read back in GB), the usage against the limit and the number of files. */
export const ShowsRulesAndUsage: Story = {
  beforeEach: () => mockStorage(STORAGE),
  play: async () => {
    await expect(await body().findByRole("region", { name: "File storage" })).toHaveClass("card");
    await expect(body().getByRole("region", { name: "Large operations" })).toHaveClass("card");
    const save = body().getByRole("button", { name: "Save file storage limits" }).getBoundingClientRect();
    const heading = body().getByRole("heading", { name: "File storage" }).getBoundingClientRect();
    await expect(save.top).toBeLessThan(heading.bottom);
    await expect(await body().findByRole("spinbutton", { name: "Storage limit" })).toHaveValue(2);
    await expect(body().getByRole("combobox", { name: "Storage limit unit" })).toHaveValue("GB");
    await expect(body().getByRole("progressbar", { name: "1.0 GB of 2.0 GB (50%)" })).toBeVisible();
    await expect(body().getByText("42")).toBeVisible();
  },
};

/** Changing the switch and the limit and saving sends the bytes and leaves nothing to save. */
export const SaveSendsTheRules: Story = {
  beforeEach: () => mockStorage(STORAGE),
  play: async () => {
    const limit = await body().findByRole("spinbutton", { name: "Storage limit" });
    await userEvent.clear(limit);
    await userEvent.type(limit, "512");
    await userEvent.selectOptions(body().getByRole("combobox", { name: "Storage limit unit" }), "MB");
    await userEvent.click(body().getByRole("switch", { name: "Allow file uploads" }));
    await userEvent.click(body().getByRole("button", { name: "Save file storage limits" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/api/v1/orgs/org-1/storage", {
      file_uploads_enabled: false, storage_quota_bytes: 512 * 1024 ** 2, storage_quota_unlimited: false,
    }));
    await expect(await body().findByText("The limits were saved.")).toBeVisible();
    await expect(api.put).toHaveBeenCalledTimes(1);
  },
};

/** An empty limit follows the server default, and the placeholder says what that is. */
export const EmptyLimitFollowsTheServerDefault: Story = {
  beforeEach: () => mockStorage(STORAGE),
  play: async () => {
    const limit = await body().findByRole("spinbutton", { name: "Storage limit" });
    await userEvent.clear(limit);
    await expect(limit).toHaveAttribute("placeholder", "Server default (10.0 GB)");
    await userEvent.click(body().getByRole("button", { name: "Save file storage limits" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/api/v1/orgs/org-1/storage", {
      file_uploads_enabled: true, storage_quota_bytes: null, storage_quota_unlimited: false,
    }));
  },
};

/** The limit on large operations with what is running, waiting and was refused; a change sends that part alone. */
export const LimitsLargeOperations: Story = {
  beforeEach: () => mockStorage(STORAGE),
  play: async () => {
    const limit = await body().findByRole("spinbutton", { name: "Large operations at once" });
    await expect(limit).toHaveValue(3);
    await expect(body().getByText("Running now").nextElementSibling).toHaveTextContent("1");
    await expect(body().getByText("Waiting in the background").nextElementSibling).toHaveTextContent("4");
    await expect(body().getByText("Refused in the last 24 hours").nextElementSibling).toHaveTextContent("7");
    await userEvent.clear(limit);
    await expect(limit).toHaveAttribute("placeholder", "Server default (2)");
    await userEvent.type(limit, "0");
    await userEvent.click(body().getByRole("button", { name: "Save limit on large operations" }));
    await expect(limit).toBeInvalid();
    await expect(api.put).not.toHaveBeenCalled();
    await userEvent.clear(limit);
    await userEvent.type(limit, "5");
    await userEvent.click(body().getByRole("button", { name: "Save limit on large operations" }));
    await expect(await body().findByText("The limits were saved.")).toBeVisible();
    await expect(api.put).toHaveBeenCalledTimes(1);
    await expect(api.put).toHaveBeenCalledWith("/api/v1/orgs/org-1/work-limit", { work_limit: 5, work_limit_unlimited: false });
  },
};

/** "No limit" is a choice of its own against a server default, for storage and for large operations. */
export const NoLimitAgainstADefault: Story = {
  beforeEach: () => mockStorage(STORAGE),
  play: async () => {
    await userEvent.click(await body().findByRole("checkbox", { name: "No storage limit" }));
    await userEvent.click(body().getByRole("checkbox", { name: "No limit on large operations" }));
    await expect(body().getByRole("spinbutton", { name: "Storage limit" })).toBeDisabled();
    await expect(body().getByRole("spinbutton", { name: "Large operations at once" })).toHaveAttribute("placeholder", "No limit");
    await userEvent.click(body().getByRole("button", { name: "Save file storage limits" }));
    await userEvent.click(body().getByRole("button", { name: "Save limit on large operations" }));
    await waitFor(() => expect(api.put).toHaveBeenCalledWith("/api/v1/orgs/org-1/work-limit", { work_limit: null, work_limit_unlimited: true }));
    await expect(api.put).toHaveBeenCalledWith("/api/v1/orgs/org-1/storage", {
      file_uploads_enabled: true, storage_quota_bytes: null, storage_quota_unlimited: true,
    });
  },
};

/** While the deployment-wide switch is off the page says it takes precedence. */
export const DeploymentSwitchOff: Story = {
  beforeEach: () => mockStorage({ ...STORAGE, deployment_uploads_enabled: false }),
  play: async () => {
    await expect(await body().findByText(/disabled for the whole deployment/)).toBeVisible();
  },
};

/** A caller who may only read sees the figures with the controls unavailable and no Save. */
export const ReadOnly: Story = {
  beforeEach: () => mockStorage({ ...STORAGE, can_edit: false }, { ...WORK, can_edit: false }),
  play: async () => {
    await expect(await body().findByRole("spinbutton", { name: "Storage limit" })).toBeDisabled();
    await expect(body().getByRole("switch", { name: "Allow file uploads" })).toHaveAttribute("aria-disabled", "true");
    await expect(body().queryByRole("button", { name: /^Save/ })).toBeNull();
    await expect(body().getByText(/Only a server administrator or a Platform subscription manager/)).toBeVisible();
  },
};

/** A failed read says so instead of showing empty fields. */
export const LoadFailure: Story = {
  beforeEach: () => {
    spyOn(api, "get").mockRejectedValue(new Error("boom"));
  },
  play: async () => {
    await expect(await body().findByText("Could not load the limits.")).toBeVisible();
  },
};
