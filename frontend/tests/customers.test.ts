/** Verify bounded public directory and opaque selection response handling. */
import { afterEach, expect, it, vi } from "vitest";
import {
  loadCustomers,
  issueSelection,
  parseDirectory,
} from "../src/customers";

afterEach(() => vi.unstubAllGlobals());
it("accepts only name/id directory data and rejects malformed or private fields", () => {
  expect(
    parseDirectory({
      available: true,
      source_id: "source",
      customers: [{ id: "A", name: "Ada" }],
    }).customers,
  ).toEqual([{ id: "A", name: "Ada" }]);
  for (const invalid of [
    { available: true, source_id: null, customers: [] },
    {
      available: false,
      source_id: null,
      customers: [{ id: "A", name: "Ada" }],
    },
    {
      available: true,
      source_id: "source",
      customers: [{ id: "A", name: "Ada", balance: 100 }],
    },
    {
      available: true,
      source_id: "source",
      customers: [
        { id: "A", name: "Ada" },
        { id: "A", name: "Other" },
      ],
    },
  ])
    expect(() => parseDirectory(invalid)).toThrow();
});
it("disables caching and sends the ephemeral widget credential only in the selection body", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ available: false, source_id: null, customers: [] }),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ ticket: "opaque-ticket", customer: null }),
        ),
      ),
  );
  const signal = new AbortController().signal;
  expect(await loadCustomers(signal)).toEqual({
    available: false,
    source_id: null,
    customers: [],
  });
  expect(await issueSelection(null, "ephemeral-session", signal)).toEqual({
    ticket: "opaque-ticket",
    customer: null,
  });
  expect(fetch).toHaveBeenNthCalledWith(
    1,
    "/chat/customers",
    expect.objectContaining({ cache: "no-store", credentials: "omit", signal }),
  );
  expect(fetch).toHaveBeenNthCalledWith(
    2,
    "/chat/selections",
    expect.objectContaining({
      method: "POST",
      body: '{"customer_id":null,"widget_token":"ephemeral-session"}',
      cache: "no-store",
      credentials: "omit",
      signal,
    }),
  );
});
it("rejects oversized bodies before JSON parsing", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(new Response(" ".repeat(131073))),
  );
  await expect(loadCustomers(new AbortController().signal)).rejects.toThrow();
});
