import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, spyOn } from "storybook/test";

import {
  AUTH_UNAUTHORIZED_EVENT,
  INVALID_TOKEN_CODE,
  NETWORK_FAILURE_MESSAGE,
  REQUEST_TIMEOUT_MESSAGE,
  api,
  isDeadSessionResponse,
  setAuthToken,
  startCombinedRead,
} from "./client";

/**
 * How the client decides a refused request ends the session, and the ceiling an ordinary read is given. The page is
 * a placeholder: every check is in the interactions, against a replaced `fetch`.
 */
const meta: Meta = { title: "Utils/apiClient", render: () => <p>Request handling; see the interactions.</p> };
export default meta;

type Story = StoryObj;

/** A response as the browser hands it to the client: its header may be hidden from a page on another origin. */
function refusal(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

const DEAD_BODY = { detail: "Could not validate credentials.", code: INVALID_TOKEN_CODE };

/** Runs `work` with the client signed in as `token`, counting the sessions it reports dead, then restores everything. */
async function withSession(token: string, answer: (init: RequestInit, url: string) => Promise<Response>, work: (ended: () => number) => Promise<void>) {
  let ended = 0;
  const count = () => {
    ended += 1;
  };
  window.addEventListener(AUTH_UNAUTHORIZED_EVENT, count);
  const fetchSpy = spyOn(window, "fetch").mockImplementation((url, init) => answer(init ?? {}, String(url)));
  setAuthToken(token);
  try {
    await work(() => ended);
  } finally {
    setAuthToken(null);
    fetchSpy.mockRestore();
    window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, count);
  }
}

async function refused(call: Promise<unknown>): Promise<void> {
  await call.then(
    () => {
      throw new Error("The request was expected to be refused.");
    },
    () => undefined,
  );
}

export const EitherSignalAloneEndsTheSession: Story = {
  play: async () => {
    await expect(isDeadSessionResponse(401, "Bearer", null)).toBe(true);
    await expect(isDeadSessionResponse(401, null, DEAD_BODY)).toBe(true);
    await expect(isDeadSessionResponse(401, null, { detail: "Current password is incorrect." })).toBe(false);
    await expect(isDeadSessionResponse(401, null, null)).toBe(false);
    await expect(isDeadSessionResponse(403, "Bearer", DEAD_BODY)).toBe(false);
  },
};

/** The fault this guards: a cross-origin browser reads no `WWW-Authenticate`, so the body marker has to do the work. */
export const AMarkerInTheBodyEndsTheSessionWhenTheHeaderIsHidden: Story = {
  play: async () => {
    await withSession("token-a", async () => refusal(401, DEAD_BODY), async (ended) => {
      await refused(api.get("/api/v1/projects"));
      await expect(ended()).toBe(1);
    });
  },
};

export const AHeaderAloneEndsTheSessionWhenTheBodyHasNoMarker: Story = {
  play: async () => {
    await withSession("token-a", async () => refusal(401, { detail: "Could not validate credentials." }, { "WWW-Authenticate": "Bearer" }), async (ended) => {
      await refused(api.get("/api/v1/projects"));
      await expect(ended()).toBe(1);
    });
  },
};

export const AWrongPasswordDoesNotEndTheSession: Story = {
  play: async () => {
    await withSession("token-a", async () => refusal(401, { detail: "Current password is incorrect." }), async (ended) => {
      await refused(api.post("/api/v1/auth/change-password", { current_password: "x", new_password: "y" }));
      await expect(ended()).toBe(0);
    });
  },
};

/** A refused request body names its fields in sentences, never as the raw list of errors. */
export const ARefusedBodyIsShownAsSentences: Story = {
  play: async () => {
    const detail = [{ type: "string_too_short", loc: ["body", "name"], msg: "String should have at least 1 character" }];
    await withSession("token-a", async () => refusal(422, { detail, message: "Name must not be blank." }), async () => {
      const error = await api.post("/api/v1/projects", { name: " " }).catch((err: unknown) => err);
      await expect((error as Error).message).toBe("Name must not be blank.");
    });
  },
};

/** Several requests refused together end the session once: the first clears the token, so the rest find it no longer current. */
export const SeveralRefusalsEndTheSessionOnce: Story = {
  play: async () => {
    await withSession("token-a", async () => refusal(401, DEAD_BODY), async (ended) => {
      await Promise.all([1, 2, 3, 4].map((n) => refused(api.get(`/api/v1/projects?n=${n}`))));
      await expect(ended()).toBe(1);
    });
  },
};

/** A late refusal for a request the previous session sent must not sign out the session that replaced it. */
export const ALateRefusalFromAnEarlierSessionIsIgnored: Story = {
  play: async () => {
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    await withSession(
      "token-old",
      async () => {
        await gate;
        return refusal(401, DEAD_BODY);
      },
      async (ended) => {
        const late = refused(api.get("/api/v1/projects"));
        setAuthToken("token-new");
        release();
        await late;
        await expect(ended()).toBe(0);
      },
    );
  },
};

/** A request sent with no session (the sign-in call itself) has nothing to end. */
export const ARefusalWithoutASessionEndsNothing: Story = {
  play: async () => {
    await withSession("", async () => refusal(401, DEAD_BODY), async (ended) => {
      setAuthToken(null);
      await refused(api.post("/api/v1/auth/login", { email: "a", password: "b" }));
      await expect(ended()).toBe(0);
    });
  },
};

/** An ordinary read gets the default ceiling; a write, an upload and a download wait as long as they need. */
export const OnlyAnOrdinaryReadGetsTheDefaultCeiling: Story = {
  play: async () => {
    const hasCeiling: Record<string, boolean> = {};
    await withSession(
      "token-a",
      async (init, url) => {
        hasCeiling[url.replace(/^.*\/api\/v1\//, "")] = init.signal !== undefined && init.signal !== null;
        return refusal(200, {});
      },
      async () => {
        await api.get("/api/v1/read");
        await api.getPage("/api/v1/page");
        await api.postPage("/api/v1/page-post", {});
        await api.post("/api/v1/write", {});
        await api.put("/api/v1/put", {});
        await api.getForBlob("/api/v1/download");
      },
    );
    await expect(hasCeiling).toEqual({ read: true, page: true, "page-post": true, write: false, put: false, download: false });
  },
};

/** A request that does not answer within its ceiling ends with a message the page can show, not a spinner that never ends. */
export const ARequestThatOutlivesItsCeilingFailsWithAMessage: Story = {
  play: async () => {
    await withSession(
      "token-a",
      (init) => new Promise<Response>((_resolve, reject) => init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))),
      async () => {
        const error = await api.post("/api/v1/slow", {}, 30).then(
          () => null,
          (err: unknown) => err as Error & { status?: number },
        );
        await expect(error?.message).toBe(REQUEST_TIMEOUT_MESSAGE);
        await expect(error?.status).toBe(0);
      },
    );
  },
};

export const AnUnreachableServerFailsWithAMessage: Story = {
  play: async () => {
    await withSession(
      "token-a",
      async () => {
        throw new TypeError("Failed to fetch");
      },
      async () => {
        const error = await api.get("/api/v1/projects").then(
          () => null,
          (err: unknown) => err as Error & { status?: number },
        );
        await expect(error?.message).toBe(NETWORK_FAILURE_MESSAGE);
        await expect(error?.status).toBe(0);
      },
    );
  },
};

/** Parts of a screen that mount together ask for the same thing: one round trip answers them, each with its own copy. */
export const IdenticalReadsThatStartTogetherShareOneRequest: Story = {
  play: async () => {
    let calls = 0;
    const answer = async () => {
      calls += 1;
      return new Response(JSON.stringify({ call: calls }), { status: 200, headers: { "Content-Type": "application/json" } });
    };
    await withSession("token-share", answer, async () => {
      const [first, second] = await Promise.all([api.get<{ call: number }>("/shared"), api.get<{ call: number }>("/shared"), api.get("/other")]);
      await expect(calls).toBe(2);
      await expect(first).toEqual(second);
      await expect(first).not.toBe(second);
    });
  },
};

/** A refresh after a write must show what the write did, so it never shares a read that began before the write ended. */
export const AReadAfterAWriteIsNeverShared: Story = {
  play: async () => {
    let reads = 0;
    const answer = async (init: RequestInit) => {
      if (init.method === "POST") return new Response(null, { status: 204 });
      reads += 1;
      return new Response(JSON.stringify({ read: reads }), { status: 200, headers: { "Content-Type": "application/json" } });
    };
    await withSession("token-write", answer, async () => {
      const before = api.get<{ read: number }>("/record");
      const write = api.post("/record");
      const during = api.get<{ read: number }>("/record");
      await write;
      const after = await api.get<{ read: number }>("/record");
      await expect([(await before).read, (await during).read, after.read]).toEqual([1, 2, 3]);
    });
  },
};

/** The body of a combined read holding the given parts. */
function combined(parts: Array<{ path: string; body: unknown; live?: boolean; headers?: Record<string, string> }>): Response {
  return new Response(JSON.stringify({ parts: parts.map((part) => ({ live: false, headers: {}, ...part })) }), {
    status: 200, headers: { "Content-Type": "application/json" },
  });
}

/** Records each address requested and answers the combined read with `parts`, everything else with its own address. */
function pageServer(parts: Parameters<typeof combined>[0]) {
  const asked: string[] = [];
  const answer = async (init: RequestInit, url: string) => {
    const path = url.slice(url.indexOf("/", url.indexOf("//") + 2));
    asked.push(path);
    if (init.method === "POST") return new Response(null, { status: 204 });
    if (path === "/page") return combined(parts);
    return new Response(JSON.stringify({ alone: path }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  return { asked, answer };
}

/** The reads a page always makes cost one request, however often a part is asked for, and carry their list totals. */
export const ACombinedReadAnswersTheReadsOfAPage: Story = {
  play: async () => {
    const { asked, answer } = pageServer([
      { path: "/tags", body: ["a"], headers: { "x-total-count": "7" } }, { path: "/owner/9", body: { id: 9 } },
    ]);
    await withSession("token-page", answer, async () => {
      startCombinedRead("/page", ["/tags"]);
      const [page, again] = await Promise.all([api.getPage<string>("/tags"), api.get<string[]>("/tags")]);
      await expect(page).toMatchObject({ items: ["a"], total: 7 });
      await expect(again).toEqual(["a"]);
      // An address the page could not name in advance is answered too, once the combined read has arrived.
      await expect(await api.get("/owner/9")).toEqual({ id: 9 });
      await expect(asked).toEqual(["/page"]);
    });
  },
};

/** A part the server left out, and a combined read that failed, cost the request each component makes on its own. */
export const APartThatIsMissingIsRequestedOnItsOwn: Story = {
  play: async () => {
    const { asked, answer } = pageServer([{ path: "/tags", body: ["a"] }]);
    await withSession("token-missing", answer, async () => {
      startCombinedRead("/page", ["/tags", "/watchers"]);
      await expect(await api.get("/watchers")).toEqual({ alone: "/watchers" });
      await expect(asked).toEqual(["/page", "/watchers"]);
    });
    await withSession("token-failed", async (_init, url) => (url.endsWith("/page") ? refusal(500, { detail: "no" }) : refusal(200, { alone: true })), async () => {
      startCombinedRead("/page", ["/tags"]);
      await expect(await api.get("/tags")).toEqual({ alone: true });
    });
  },
};

/** A refresh after a write reads the server, whether the combined read had arrived when the write began or not. */
export const AWriteDropsWhatACombinedReadHolds: Story = {
  play: async () => {
    const { asked, answer } = pageServer([{ path: "/tags", body: ["old"] }, { path: "/extra", body: "old" }]);
    await withSession("token-drop", answer, async () => {
      startCombinedRead("/page", ["/tags"]);
      await expect(await api.get("/tags")).toEqual(["old"]);
      await api.post("/tags", {});
      await expect(await api.get("/tags")).toEqual({ alone: "/tags" });
      await expect(await api.get("/extra")).toEqual({ alone: "/extra" });

      startCombinedRead("/page", ["/tags"]);
      const waiting = api.get("/tags");
      await api.post("/tags", {});
      await expect(await waiting).toEqual({ alone: "/tags" });
      await expect(await api.get("/extra")).toEqual({ alone: "/extra" });
      await expect(asked.filter((path) => path === "/page")).toHaveLength(2);
    });
  },
};

/** Another person's session never receives what a combined read brought for the one before, arrived or still on its way. */
export const AChangeOfSessionDropsWhatACombinedReadHolds: Story = {
  play: async () => {
    const { asked, answer } = pageServer([{ path: "/tags", body: ["first person"] }]);
    await withSession("token-first", answer, async () => {
      startCombinedRead("/page", ["/tags"]);
      await expect(await api.get("/tags")).toEqual(["first person"]);
      setAuthToken("token-second");
      await expect(await api.get("/tags")).toEqual({ alone: "/tags" });

      // Longer than identical reads are shared for, so the next request does not reuse the one above.
      await new Promise((resolve) => setTimeout(resolve, 150));
      startCombinedRead("/page", ["/tags"]);
      const waiting = api.get("/tags");
      setAuthToken("token-third");
      await expect(await waiting).toEqual({ alone: "/tags" });
      await expect(asked.filter((path) => path === "/tags")).toHaveLength(2);
    });
  },
};

/**
 * A part that changes without the person doing anything answers the requests that waited for it, however far apart they
 * were made, and no later one: a poll reads the server.
 */
export const ALivePartAnswersOnlyTheRequestsThatWaited: Story = {
  play: async () => {
    const { asked, answer } = pageServer([{ path: "/notifications", body: [], live: true }]);
    let arrive = () => {};
    const slow = new Promise<void>((resolve) => { arrive = resolve; });
    const slowPage = async (init: RequestInit, url: string) => {
      const response = await answer(init, url);
      if (url.endsWith("/page")) await slow;
      return response;
    };
    await withSession("token-live", slowPage, async () => {
      startCombinedRead("/page", ["/notifications"]);
      const first = api.get("/notifications");
      // Longer than identical reads are shared for, so the second request asks on its own.
      await new Promise((resolve) => setTimeout(resolve, 150));
      const second = api.get("/notifications");
      arrive();
      await expect(await Promise.all([first, second])).toEqual([[], []]);
      await expect(asked).toEqual(["/page"]);
      await new Promise((resolve) => setTimeout(resolve, 150));
      await expect(await api.get("/notifications")).toEqual({ alone: "/notifications" });
    });
  },
};
