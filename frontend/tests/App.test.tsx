/** Exercise the real page with a simulated native SDK boundary, never a substitute chat UI. */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../src/App";

let root: Root;
let container: HTMLDivElement;

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(JSON.stringify({ enabled: false }))),
  );
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => root.unmount());
  container.remove();
  document.getElementById("chatwoot_live_chat_widget")?.remove();
  document.getElementById("cw-bubble-holder")?.remove();
  delete window.chatwootSDK;
  delete window.$chatwoot;
  delete window.chatwootSettings;
  vi.unstubAllGlobals();
});

it("renders an honest demo, readable guidance, and unavailable chat controls", async () => {
  await act(async () => root.render(<App />));
  expect(container.querySelector("h1")?.textContent).toContain(
    "Clear answers.",
  );
  expect(container.textContent).toContain("Synthetic banking demonstration");
  expect(container.textContent).toContain("Chat is currently unavailable");
  expect(container.querySelectorAll("details").length).toBeGreaterThan(2);
  const launchers = container.querySelectorAll<HTMLButtonElement>(
    "button[data-chat-launch]",
  );
  expect(launchers.length).toBeGreaterThan(3);
  launchers.forEach((button) => expect(button.disabled).toBe(true));
  expect(container.querySelector("textarea, [role='log']")).toBeNull();
  expect(container.querySelector("form[role='search']")).not.toBeNull();
  expect(container.querySelector("a[href='#']")).toBeNull();
  expect(container.querySelector("a[href='/bank']")).not.toBeNull();
  expect(
    container.querySelector("a[href='/bank/services/cards']"),
  ).not.toBeNull();
});

it("offers policy questions and guidance without inventing product names", async () => {
  await act(async () => root.render(<App />));

  expect(container.textContent).not.toMatch(/\b(Birch|Cedar|Alder)\b/i);
  const suggestions = container.querySelectorAll<HTMLButtonElement>(
    ".suggested-question",
  );
  expect(suggestions).toHaveLength(3);
  expect(suggestions[0]?.textContent).toMatch(/savings.*fees/i);
  expect(suggestions[1]?.textContent).toMatch(/card.*products/i);
  expect(suggestions[2]?.textContent).toMatch(/account.*requirements/i);
  suggestions.forEach((button) => {
    expect(button.getAttribute("aria-label")).toMatch(/^Open chat to ask: /);
    expect(button.disabled).toBe(true);
  });
});

/** Exercise real chooser interactions against only simulated external endpoints. */
async function readyPage(): Promise<{
  reset: ReturnType<typeof vi.fn>;
  frame: HTMLIFrameElement;
}> {
  vi.mocked(fetch).mockImplementation(async (url, options) => {
    if (url === "/chat/config")
      return new Response(
        JSON.stringify({
          enabled: true,
          base_url: "https://support.example.test",
          website_token: "public-token",
        }),
      );
    if (url === "/chat/customers")
      return new Response(
        JSON.stringify({
          available: true,
          source_id: "source",
          customers: [
            { id: "A", name: "Ada Example" },
            { id: "B", name: "Bea Example" },
          ],
        }),
      );
    if (url === "/chat/selections") {
      const { customer_id } = JSON.parse(String(options?.body)) as {
        customer_id: string | null;
      };
      return new Response(
        JSON.stringify({
          ticket: "ticket",
          customer: customer_id
            ? {
                id: customer_id,
                name: customer_id === "A" ? "Ada Example" : "Bea Example",
              }
            : null,
        }),
      );
    }
    throw new Error("Unexpected endpoint");
  });
  const frame = document.createElement("iframe");
  frame.id = "chatwoot_live_chat_widget";
  frame.src = "https://support.example.test/widget?website_token=public-token";
  document.body.appendChild(frame);
  const reset = vi.fn();
  window.chatwootSDK = { run: vi.fn() };
  window.$chatwoot = {
    toggle: vi.fn(),
    reset,
    toggleBubbleVisibility: vi.fn(),
    setConversationCustomAttributes: vi.fn(),
  };
  await act(async () => root.render(<App />));
  await act(async () => {
    document.head
      .querySelector("script[data-verity-chat]")
      ?.dispatchEvent(new Event("load"));
    window.dispatchEvent(new Event("chatwoot:ready"));
  });
  return { reset, frame };
}

/** Find a button by its accessible visible text. */
function button(text: string): HTMLButtonElement {
  const found = [...container.querySelectorAll("button")].find((item) =>
    item.textContent?.includes(text),
  );
  if (!found) throw new Error(`Missing button: ${text}`);
  return found;
}

it("opens customer selection from an idle native launcher and clears it after ending", async () => {
  const { frame } = await readyPage();
  const holder = document.createElement("div");
  holder.id = "cw-bubble-holder";
  holder.innerHTML =
    '<button class="woot-widget-bubble unread-notification">Open chat</button>';
  document.body.appendChild(holder);
  await act(async () => holder.querySelector("button")!.click());
  expect(container.querySelector('[role="dialog"]')).not.toBeNull();
  await act(async () => {
    const select =
      container.querySelector<HTMLSelectElement>("#customer-select")!;
    select.value = "B";
    select.dispatchEvent(new Event("change", { bubbles: true }));
    button("Start new chat").click();
  });
  await act(async () =>
    window.dispatchEvent(
      new MessageEvent("message", {
        origin: "https://support.example.test",
        source: frame.contentWindow,
        data: 'chatwoot-widget:{"event":"loaded","config":{"authToken":"active-B"}}',
      }),
    ),
  );
  expect(container.textContent).toContain(
    "Selected for this chat: Bea Example",
  );
  await act(async () =>
    window.dispatchEvent(
      new MessageEvent("message", {
        origin: "https://support.example.test",
        source: frame.contentWindow,
        data: 'chatwoot-widget:{"event":"veritycx-chat-ended","session":"active-B"}',
      }),
    ),
  );
  expect(container.textContent).not.toContain("Selected for this chat:");
  expect(container.querySelectorAll("#chat-status")).toHaveLength(1);
  expect(container.querySelector('[data-chat-active="false"]')).not.toBeNull();
  await act(async () => holder.querySelector("button")!.click());
  expect(container.querySelector('[role="dialog"]')).not.toBeNull();
  expect(
    container.querySelector<HTMLSelectElement>("#customer-select")?.value,
  ).toBe("");
});

it("opens the chooser from every page action and cancellation preserves the current session", async () => {
  const { reset } = await readyPage();
  const launchers = [
    ...container.querySelectorAll<HTMLButtonElement>(
      "button[data-chat-launch]",
    ),
  ];
  for (const launcher of launchers) {
    await act(async () => {
      launcher.focus();
      launcher.click();
    });
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();
    expect(
      container.querySelector<HTMLSelectElement>("#customer-select")?.value,
    ).toBe("");
    expect(document.activeElement).toBe(
      container.querySelector("#customer-select"),
    );
    expect(reset).not.toHaveBeenCalled();
    await act(async () => button("Cancel").click());
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(launcher);
  }
});

it("traps keyboard focus and starts a fresh chat with the selected customer", async () => {
  const { reset, frame } = await readyPage();
  await act(async () => button("Start a conversation").click());
  const select =
    container.querySelector<HTMLSelectElement>("#customer-select")!;
  expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
    "Ada Example",
  );
  expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
    "Bea Example",
  );
  await act(async () => {
    select.value = "B";
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  const submit = button("Start new chat");
  submit.focus();
  await act(async () =>
    submit.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Tab",
        bubbles: true,
        cancelable: true,
      }),
    ),
  );
  expect(document.activeElement).toBe(select);
  await act(async () => submit.click());
  expect(reset).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain("Starting a new chat");
  await act(async () =>
    window.dispatchEvent(
      new MessageEvent("message", {
        origin: "https://support.example.test",
        source: frame.contentWindow,
        data: 'chatwoot-widget:{"event":"loaded","config":{"authToken":"fresh-B"}}',
      }),
    ),
  );
  expect(container.textContent).toContain(
    "Selected for this chat: Bea Example",
  );
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  await act(async () => button("Continue conversation").click());
  expect(container.querySelector('[role="dialog"]')).toBeNull();
  expect(reset).toHaveBeenCalledTimes(1);
  await act(async () =>
    window.dispatchEvent(
      new MessageEvent("message", {
        origin: "https://support.example.test",
        source: frame.contentWindow,
        data: 'chatwoot-widget:{"event":"veritycx-chat-ended","session":"fresh-B"}',
      }),
    ),
  );
  await act(async () => button("Start a conversation").click());
  expect(
    container.querySelector<HTMLSelectElement>("#customer-select")?.value,
  ).toBe("");
  await act(async () =>
    container
      .querySelector("#customer-select")!
      .dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
      ),
  );
  expect(container.querySelector('[role="dialog"]')).toBeNull();
});

it("keeps general chat available when the directory fails and supports retry", async () => {
  const { reset } = await readyPage();
  vi.mocked(fetch).mockRejectedValueOnce(new Error("private failure"));
  await act(async () => button("Start a conversation").click());
  expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
    "Customer list is unavailable",
  );
  expect(button("Start new chat").disabled).toBe(false);
  await act(async () => button("Retry customer list").click());
  expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
    "Ada Example",
  );
  expect(reset).not.toHaveBeenCalled();
  await act(async () =>
    container
      .querySelector<HTMLSelectElement>("#customer-select")!
      .dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
      ),
  );
  expect(container.querySelector('[role="dialog"]')).toBeNull();
});

it("ignores a directory result after cancellation and a newer chooser request", async () => {
  const { reset } = await readyPage();
  let finish!: (response: Response) => void;
  vi.mocked(fetch).mockImplementationOnce(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  await act(async () => button("Start a conversation").click());
  await act(async () => button("Cancel").click());
  await act(async () => button("Start a conversation").click());
  expect(container.querySelector('[role="dialog"]')?.textContent).toContain(
    "Ada Example",
  );
  await act(async () =>
    finish(
      new Response(
        JSON.stringify({
          available: true,
          source_id: "old",
          customers: [{ id: "old", name: "Stale Customer" }],
        }),
      ),
    ),
  );
  expect(container.querySelector('[role="dialog"]')?.textContent).not.toContain(
    "Stale Customer",
  );
  expect(reset).not.toHaveBeenCalled();
});

it("lists every customer without a search field, with an explicit no-customer choice", async () => {
  await readyPage();
  const customers = Array.from({ length: 39 }, (_, index) => ({
    id: `customer-${index + 1}`,
    name: `Customer ${index + 1}`,
  }));
  vi.mocked(fetch).mockResolvedValueOnce(
    new Response(
      JSON.stringify({
        available: true,
        source_id: "source",
        customers,
      }),
    ),
  );
  await act(async () => button("Start a conversation").click());
  const select = container.querySelector<HTMLSelectElement>("#customer-select");
  expect(container.querySelector('[role="dialog"] input')).toBeNull();
  expect(select).not.toBeNull();
  expect(select?.options).toHaveLength(40);
  expect(select?.options[0]?.textContent).toContain("No customer");
  expect(select?.value).toBe("");
  expect([...select!.options].slice(1).map((option) => option.value)).toEqual(
    customers.map((customer) => customer.id),
  );
});

it("allows switching a customer selection back to no customer", async () => {
  const { reset } = await readyPage();
  await act(async () => button("Start a conversation").click());
  const select =
    container.querySelector<HTMLSelectElement>("#customer-select")!;
  await act(async () => {
    select.value = "B";
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(select.value).toBe("B");
  await act(async () => {
    select.value = "";
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(select.value).toBe("");
  expect([...select.options].map((option) => option.value)).toEqual([
    "",
    "A",
    "B",
  ]);
  expect(reset).not.toHaveBeenCalled();
});
