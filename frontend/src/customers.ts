/** Bound public synthetic persona requests without storing widget credentials or records. */
export interface CustomerSummary {
  id: string;
  name: string;
}
export interface CustomerDirectory {
  available: boolean;
  source_id: string | null;
  customers: CustomerSummary[];
}
export interface CustomerSelection {
  ticket: string;
  customer: CustomerSummary | null;
}

/** Narrow closed public envelopes before retaining any data in page state. */
function record(value: unknown, keys: string[]): Record<string, unknown> {
  if (
    typeof value !== "object" ||
    value === null ||
    Array.isArray(value) ||
    Object.keys(value).some((key) => !keys.includes(key))
  )
    throw new Error("Invalid customer response");
  return value as Record<string, unknown>;
}
/** Require bounded nonempty identifiers and display names. */
function text(value: unknown, limit: number): string {
  if (
    typeof value !== "string" ||
    !value.trim() ||
    value.length > limit ||
    /[\u0000-\u001f\u007f]/.test(value)
  )
    throw new Error("Invalid customer text");
  return value;
}
/** Expose only the synthetic name and ID, rejecting financial fields. */
function customer(value: unknown): CustomerSummary {
  const item = record(value, ["id", "name"]);
  return { id: text(item.id, 200), name: text(item.name, 300) };
}
/** Validate availability and unique customer IDs without accepting bulk record data. */
export function parseDirectory(value: unknown): CustomerDirectory {
  const item = record(value, ["available", "source_id", "customers"]);
  if (
    typeof item.available !== "boolean" ||
    !Array.isArray(item.customers) ||
    item.customers.length > 1000
  )
    throw new Error("Invalid customer directory");
  const customers = item.customers.map(customer);
  if (new Set(customers.map((item) => item.id)).size !== customers.length)
    throw new Error("Duplicate customer");
  if (!item.available) {
    if (item.source_id !== null || customers.length)
      throw new Error("Invalid unavailable directory");
    return { available: false, source_id: null, customers: [] };
  }
  return { available: true, source_id: text(item.source_id, 256), customers };
}
/** Read at most 128 KiB so an invalid endpoint cannot allocate an unbounded JSON body. */
async function boundedJson(response: Response): Promise<unknown> {
  if (!response.ok || !response.body)
    throw new Error("Customer request unavailable");
  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let length = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > 131072) throw new Error("Customer response too large");
      chunks.push(value);
    }
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.length;
  }
  return JSON.parse(
    new TextDecoder("utf-8", { fatal: true }).decode(bytes),
  ) as unknown;
}
/** Request the demo directory without cookies or reusable browser cache entries. */
export async function loadCustomers(
  signal: AbortSignal,
): Promise<CustomerDirectory> {
  return parseDirectory(
    await boundedJson(
      await fetch("/chat/customers", {
        credentials: "omit",
        cache: "no-store",
        headers: { Accept: "application/json" },
        signal,
      }),
    ),
  );
}
/** Issue one fresh-session ticket; the credential lives only in the transient request body. */
export async function issueSelection(
  customerId: string | null,
  widgetToken: string,
  signal: AbortSignal,
): Promise<CustomerSelection> {
  if (customerId !== null) text(customerId, 200);
  text(widgetToken, 4096);
  const response = await fetch("/chat/selections", {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({
      customer_id: customerId,
      widget_token: widgetToken,
    }),
    signal,
  });
  const item = record(await boundedJson(response), ["ticket", "customer"]);
  const selection = {
    ticket: text(item.ticket, 4096),
    customer: item.customer === null ? null : customer(item.customer),
  };
  if ((selection.customer?.id ?? null) !== customerId)
    throw new Error("Mismatched customer selection");
  return selection;
}
