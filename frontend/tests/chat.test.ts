/** Verify the public configuration boundary and native SDK lifecycle without contacting a provider. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatConnection, parseChatConfig } from "../src/chat";

const publicConfig = {
  enabled: true,
  base_url: "https://support.example.test/",
  website_token: "public-website-token",
};

/** Return only the public settings expected from the same-origin backend. */
function configResponse(value: unknown = publicConfig): Response {
  return new Response(JSON.stringify(value), { status: 200 });
}

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
      if (url !== "/chat/selections") return configResponse();
      const input = JSON.parse(String(options?.body)) as {
        customer_id: string | null;
      };
      return configResponse({
        ticket: "selection-ticket",
        customer: input.customer_id
          ? { id: input.customer_id, name: `Customer ${input.customer_id}` }
          : null,
      });
    }),
  );
});

afterEach(() => {
  document.getElementById("chatwoot_live_chat_widget")?.remove();
  document.getElementById("cw-bubble-holder")?.remove();
  document.head
    .querySelectorAll("script[data-verity-chat]")
    .forEach((script) => script.remove());
  delete window.chatwootSDK;
  delete window.$chatwoot;
  delete window.chatwootSettings;
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

/** Simulate only the external SDK; exercise the actual connection and iframe boundary. */
async function readyConnection(onNewChat?: () => void) {
  const connection = new ChatConnection(onNewChat);
  const frame = document.createElement("iframe");
  frame.id = "chatwoot_live_chat_widget";
  frame.src =
    "https://support.example.test/widget?website_token=public-website-token&locale=en";
  document.body.appendChild(frame);
  const toggle = vi.fn();
  const reset = vi.fn();
  const visibility = vi.fn();
  const attributes = vi.fn();
  window.$chatwoot = {
    toggle,
    reset,
    toggleBubbleVisibility: visibility,
    setConversationCustomAttributes: attributes,
  };
  window.chatwootSDK = { run: vi.fn() };
  await connection.start();
  document.head
    .querySelector("script[data-verity-chat]")
    ?.dispatchEvent(new Event("load"));
  await widgetLoaded(frame, {
    data: 'chatwoot-widget:{"event":"loaded","config":{"authToken":"initial-session"}}',
  });
  window.dispatchEvent(new Event("chatwoot:ready"));
  return { connection, frame, toggle, reset, visibility, attributes };
}

/** Match the pinned SDK's loaded message, without including credentials or chat data. */
let sessionSequence = 0;
async function widgetLoaded(
  frame: HTMLIFrameElement,
  overrides: MessageEventInit = {},
) {
  window.dispatchEvent(
    new MessageEvent("message", {
      origin: "https://support.example.test",
      source: frame.contentWindow,
      data: `chatwoot-widget:${JSON.stringify({ event: "loaded", config: { authToken: `fresh-session-${++sessionSequence}` } })}`,
      ...overrides,
    }),
  );
  for (let turn = 0; turn < 12; turn++) await Promise.resolve();
}

describe("fresh conversation", () => {
  it("routes idle launcher clicks to customer selection and preserves active launcher behavior", async () => {
    const choose = vi.fn();
    const { connection, frame } = await readyConnection(choose);
    const holder = document.createElement("div");
    holder.id = "cw-bubble-holder";
    holder.innerHTML =
      '<button class="woot-widget-bubble unread-notification"><span>Chat</span></button>';
    document.body.appendChild(holder);
    const nativeClick = vi.fn();
    holder.addEventListener("click", nativeClick);
    try {
      holder.querySelector("span")!.click();
      expect(choose).toHaveBeenCalledTimes(1);
      expect(nativeClick).not.toHaveBeenCalled();
      connection.startNew("A");
      holder.querySelector("span")!.click();
      expect(choose).toHaveBeenCalledTimes(1);
      await widgetLoaded(frame);
      holder.querySelector("span")!.click();
      expect(nativeClick).toHaveBeenCalledTimes(1);
      expect(connection.customer?.id).toBe("A");
    } finally {
      connection.dispose();
    }
    holder.querySelector("span")!.click();
    expect(nativeClick).toHaveBeenCalledTimes(2);
    expect(choose).toHaveBeenCalledTimes(1);
  });

  it("keeps selection on end failure and clears it only on a trusted current-session end", async () => {
    const { connection, frame, visibility, toggle } = await readyConnection();
    const session = "owned-session";
    const send = (
      event: string,
      identity = session,
      origin = "https://support.example.test",
    ) =>
      widgetLoaded(frame, {
        origin,
        data: JSON.stringify({ event, session: identity }).replace(
          /^/,
          "chatwoot-widget:",
        ),
      });
    try {
      connection.startNew("A");
      await widgetLoaded(frame, {
        data: 'chatwoot-widget:{"event":"loaded","config":{"authToken":"owned-session"}}',
      });
      await send("veritycx-chat-ended", "old-session");
      await send("veritycx-chat-ended", session, "https://other.example.test");
      expect(connection.customer?.id).toBe("A");
      await send("veritycx-chat-ending");
      expect(connection.state).toBe("ending");
      expect(connection.startNew("B")).toBe(false);
      await send("veritycx-chat-end-failed");
      expect(connection.state).toBe("ready");
      expect(connection.customer?.id).toBe("A");
      await send("veritycx-chat-ended");
      expect(connection.hasSelection).toBe(false);
      expect(connection.customer).toBeNull();
      expect(connection.state).toBe("ready");
      expect(toggle).toHaveBeenLastCalledWith("close");
      expect(visibility).toHaveBeenLastCalledWith("show");
      connection.startNew("B");
      await widgetLoaded(frame);
      await send("veritycx-chat-ended");
      expect(connection.customer?.id).toBe("B");
    } finally {
      connection.dispose();
    }
  });
  it("opens the selected chat without navigating or reloading its native session", async () => {
    const { connection, frame, attributes } = await readyConnection();
    try {
      attributes.mockImplementation(() => {
        expect(new URL(frame.src).hash).toBe("");
      });
      connection.startNew("A");
      expect(new URL(frame.src).hash).toBe("");
      await widgetLoaded(frame);
      expect(connection.state).toBe("ready");
      expect(connection.customer?.id).toBe("A");
      expect(frame.src).toBe(
        "https://support.example.test/widget?website_token=public-website-token&locale=en",
      );
    } finally {
      connection.dispose();
    }
  });
  it("ignores readiness from earlier sessions of the same iframe during another reset", async () => {
    const { connection, frame, toggle } = await readyConnection();
    const previous =
      'chatwoot-widget:{"event":"loaded","config":{"authToken":"previous-session"}}';
    try {
      connection.startNew();
      await widgetLoaded(frame, { data: previous });
      expect(connection.state).toBe("ready");
      toggle.mockClear();
      connection.startNew();
      await widgetLoaded(frame, {
        data: 'chatwoot-widget:{"event":"loaded","config":{"authToken":"initial-session"}}',
      });
      await widgetLoaded(frame, { data: previous });
      await widgetLoaded(frame, { data: 'chatwoot-widget:{"event":"loaded"}' });
      expect(connection.state).toBe("starting");
      expect(toggle).not.toHaveBeenCalledWith("open");
      await widgetLoaded(frame);
      expect(connection.state).toBe("ready");
    } finally {
      connection.dispose();
    }
  });
  it("resets each session and opens only after the actual widget is ready", async () => {
    const { connection, frame, reset, toggle, visibility } =
      await readyConnection();
    try {
      expect(connection.startNew()).toBe(true);
      expect(connection.state).toBe("starting");
      expect(reset).toHaveBeenCalledTimes(1);
      expect(visibility).toHaveBeenLastCalledWith("hide");
      expect(toggle).not.toHaveBeenCalledWith("open");
      expect(connection.startNew()).toBe(false);
      expect(connection.open()).toBe(false);
      expect(reset).toHaveBeenCalledTimes(1);
      window.dispatchEvent(new Event("chatwoot:ready"));
      expect(connection.state).toBe("starting");
      await widgetLoaded(frame);
      expect(connection.state).toBe("ready");
      expect(toggle).toHaveBeenLastCalledWith("open");
      expect(visibility).toHaveBeenLastCalledWith("show");
      expect(connection.startNew()).toBe(true);
      expect(reset).toHaveBeenCalledTimes(2);
      await widgetLoaded(frame);
      expect(connection.state).toBe("ready");
    } finally {
      connection.dispose();
    }
  });

  it("ignores unrelated, malformed, and untrusted readiness messages", async () => {
    const { connection, frame } = await readyConnection();
    try {
      connection.startNew();
      await widgetLoaded(frame, { origin: "https://other.example.test" });
      await widgetLoaded(frame, { source: window });
      await widgetLoaded(frame, { data: "chatwoot-widget:invalid JSON" });
      await widgetLoaded(frame, { data: "chatwoot-widget:null" });
      await widgetLoaded(frame, { data: { event: "loaded" } });
      await widgetLoaded(frame, { data: 'chatwoot-widget:{"event":"other"}' });
      expect(connection.state).toBe("starting");
      await widgetLoaded(frame);
      expect(connection.state).toBe("ready");
    } finally {
      connection.dispose();
    }
  });

  it("times out a reset and ignores late readiness", async () => {
    vi.useFakeTimers();
    const { connection, frame, toggle } = await readyConnection();
    try {
      connection.startNew();
      await vi.advanceTimersByTimeAsync(15_000);
      expect(connection.state).toBe("unavailable");
      await widgetLoaded(frame);
      expect(connection.state).toBe("unavailable");
      expect(toggle).not.toHaveBeenCalledWith("open");
    } finally {
      connection.dispose();
    }
  });

  it("reports a failed reset without reopening the old chat", async () => {
    const { connection, frame, reset, toggle } = await readyConnection();
    try {
      reset.mockImplementation(() => {
        throw new Error("private SDK failure");
      });
      expect(connection.startNew()).toBe(false);
      expect(connection.state).toBe("unavailable");
      await widgetLoaded(frame);
      expect(toggle).not.toHaveBeenCalledWith("open");
    } finally {
      connection.dispose();
    }
  });

  it.each(["iframe", "reset"])(
    "fails closed when the SDK's %s is missing",
    async (missing) => {
      const { connection, frame, reset } = await readyConnection();
      try {
        if (missing === "iframe") frame.remove();
        else
          window.$chatwoot = {
            toggle: vi.fn(),
            toggleBubbleVisibility: vi.fn(),
          };
        expect(connection.startNew()).toBe(false);
        expect(connection.state).toBe("unavailable");
        expect(reset).not.toHaveBeenCalled();
      } finally {
        connection.dispose();
      }
    },
  );

  it("does not reset before initialization or after disposal", async () => {
    const unstarted = new ChatConnection();
    expect(unstarted.startNew()).toBe(false);
    unstarted.dispose();
    const { connection, frame, reset, toggle } = await readyConnection();
    connection.startNew();
    connection.dispose();
    await widgetLoaded(frame);
    expect(connection.startNew()).toBe(false);
    expect(reset).toHaveBeenCalledTimes(1);
    expect(toggle).not.toHaveBeenCalledWith("open");
  });
});

describe("public configuration", () => {
  it("validates and narrows configuration instead of forwarding untrusted extra fields", () => {
    expect(
      parseChatConfig({ ...publicConfig, api_token: "must-not-be-forwarded" }),
    ).toEqual({
      enabled: true,
      baseUrl: "https://support.example.test",
      websiteToken: "public-website-token",
    });
  });

  it.each([
    null,
    { enabled: "true" },
    { ...publicConfig, website_token: "" },
    { ...publicConfig, base_url: "javascript:alert(1)" },
    { ...publicConfig, base_url: "https://private:password@example.test" },
    { ...publicConfig, base_url: "https://example.test/?secret=value" },
  ])(
    "rejects malformed or unsafe enabled configuration: %j",
    (input: unknown) => {
      expect(() => parseChatConfig(input)).toThrow();
    },
  );

  it("accepts a disabled backend without publishing or requiring credentials", () => {
    expect(
      parseChatConfig({ enabled: false, base_url: null, website_token: null }),
    ).toEqual({
      enabled: false,
    });
  });
});

describe("native widget connection", () => {
  it("waits for native readiness and keeps the widget closed until explicit selection", async () => {
    const connection = new ChatConnection();
    const toggle = vi.fn();
    window.$chatwoot = { toggle, toggleBubbleVisibility: vi.fn() };
    const run = vi.fn();
    window.chatwootSDK = { run };

    await connection.start();
    expect(fetch).toHaveBeenCalledWith(
      "/chat/config",
      expect.objectContaining({ credentials: "omit" }),
    );
    const script = document.head.querySelector<HTMLScriptElement>(
      "script[data-verity-chat]",
    );
    expect(script?.src).toBe("https://support.example.test/packs/js/sdk.js");
    expect(window.chatwootSettings?.enableFileUpload).toBe(false);
    expect(connection.state).toBe("loading");
    expect(connection.open()).toBe(false);

    script?.dispatchEvent(new Event("load"));
    expect(run).toHaveBeenCalledWith({
      baseUrl: "https://support.example.test",
      websiteToken: "public-website-token",
    });
    expect(connection.state).toBe("loading");
    window.dispatchEvent(new Event("chatwoot:ready"));
    expect(connection.state).toBe("ready");
    expect(connection.open()).toBe(false);
    expect(window.chatwootSettings?.hideMessageBubble).toBe(true);
    expect(toggle).not.toHaveBeenCalledWith("open");
    connection.dispose();
  });

  it("never loads third-party scripts when chat is disabled", async () => {
    vi.mocked(fetch).mockResolvedValue(configResponse({ enabled: false }));
    const connection = new ChatConnection();
    await connection.start();
    expect(connection.state).toBe("unavailable");
    expect(document.head.querySelector("script[data-verity-chat]")).toBeNull();
    connection.dispose();
  });

  it("reports script failure without exposing raw errors or inventing chat", async () => {
    const connection = new ChatConnection();
    await connection.start();
    document.head
      .querySelector("script[data-verity-chat]")
      ?.dispatchEvent(new Event("error"));
    expect(connection.state).toBe("unavailable");
    expect(connection.open()).toBe(false);
    connection.dispose();
  });

  it("bounds a native widget that never becomes ready", async () => {
    vi.useFakeTimers();
    const connection = new ChatConnection();
    await connection.start();
    await vi.advanceTimersByTimeAsync(20_000);
    expect(connection.state).toBe("unavailable");
    window.dispatchEvent(new Event("chatwoot:ready"));
    expect(connection.state).toBe("unavailable");
    connection.dispose();
  });

  it("ignores late configuration after the page has unmounted", async () => {
    let finish: ((response: Response) => void) | undefined;
    vi.mocked(fetch).mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    const connection = new ChatConnection();
    const pending = connection.start();
    connection.dispose();
    finish?.(configResponse());
    await pending;
    expect(document.head.querySelector("script[data-verity-chat]")).toBeNull();
    expect(connection.open()).toBe(false);
  });

  it("surfaces a configuration failure as unavailable", async () => {
    vi.mocked(fetch).mockResolvedValue(
      new Response("private upstream error", { status: 503 }),
    );
    const connection = new ChatConnection();
    await connection.start();
    expect(connection.state).toBe("unavailable");
    expect(document.head.querySelector("script[data-verity-chat]")).toBeNull();
    connection.dispose();
  });
});

describe("customer selection tickets", () => {
  it("replaces selection through A to B to no customer only on fresh sessions", async () => {
    const { connection, frame, attributes } = await readyConnection();
    try {
      for (const id of ["A", "B", null]) {
        expect(connection.startNew(id)).toBe(true);
        await widgetLoaded(frame);
        expect(connection.state).toBe("ready");
        expect(connection.customer).toEqual(
          id ? { id, name: `Customer ${id}` } : null,
        );
        expect(attributes).toHaveBeenLastCalledWith({
          veritycx_selection: "selection-ticket",
        });
        const call = vi.mocked(fetch).mock.calls.at(-1);
        expect(call?.[0]).toBe("/chat/selections");
        expect(JSON.parse(String(call?.[1]?.body))).toEqual({
          customer_id: id,
          widget_token: expect.stringMatching(/^fresh-session-/),
        });
      }
    } finally {
      connection.dispose();
    }
  });

  it("keeps the widget hidden while selection issuance is delayed and ignores disposal", async () => {
    const { connection, frame, toggle, attributes } = await readyConnection();
    let finish!: (response: Response) => void;
    vi.mocked(fetch).mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    connection.startNew("A");
    await widgetLoaded(frame);
    expect(connection.state).toBe("starting");
    expect(toggle).not.toHaveBeenCalledWith("open");
    expect(connection.startNew("B")).toBe(false);
    await widgetLoaded(frame);
    expect(fetch).toHaveBeenCalledTimes(2);
    connection.dispose();
    finish(
      configResponse({
        ticket: "late-ticket",
        customer: { id: "A", name: "Customer A" },
      }),
    );
    for (let turn = 0; turn < 12; turn++) await Promise.resolve();
    expect(attributes).not.toHaveBeenCalled();
    expect(toggle).not.toHaveBeenCalledWith("open");
  });

  it.each(["network", "wrong-customer", "missing-ticket", "sdk"])(
    "fails closed on %s selection errors",
    async (failure) => {
      const { connection, frame, toggle, attributes } = await readyConnection();
      try {
        if (failure === "network")
          vi.mocked(fetch).mockRejectedValue(new Error("private"));
        if (failure === "wrong-customer")
          vi.mocked(fetch).mockResolvedValue(
            configResponse({
              ticket: "ticket",
              customer: { id: "B", name: "Customer B" },
            }),
          );
        if (failure === "missing-ticket")
          vi.mocked(fetch).mockResolvedValue(
            configResponse({ customer: { id: "A", name: "Customer A" } }),
          );
        if (failure === "sdk")
          attributes.mockImplementation(() => {
            throw new Error("private");
          });
        connection.startNew("A");
        await widgetLoaded(frame);
        expect(connection.state).toBe("unavailable");
        expect(toggle).not.toHaveBeenCalledWith("open");
      } finally {
        connection.dispose();
      }
    },
  );

  it("bounds a delayed selection request and ignores its late response", async () => {
    vi.useFakeTimers();
    const { connection, frame, toggle, attributes } = await readyConnection();
    let finish!: (response: Response) => void;
    vi.mocked(fetch).mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    );
    try {
      connection.startNew("A");
      await widgetLoaded(frame);
      await vi.advanceTimersByTimeAsync(15000);
      expect(connection.state).toBe("unavailable");
      finish(
        configResponse({
          ticket: "late-ticket",
          customer: { id: "A", name: "Customer A" },
        }),
      );
      for (let turn = 0; turn < 12; turn++) await Promise.resolve();
      expect(attributes).not.toHaveBeenCalled();
      expect(toggle).not.toHaveBeenCalledWith("open");
    } finally {
      connection.dispose();
    }
  });
});
