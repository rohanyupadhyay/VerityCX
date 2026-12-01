/** Accessible fresh-chat chooser containing only public synthetic persona names and IDs. */
import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactElement,
} from "react";
import { loadCustomers, type CustomerDirectory } from "./customers";

interface CustomerDialogProps {
  onCancel: () => void;
  onStart: (customerId: string | null) => void;
}

/** Preserve the existing conversation until an explicit start, including when directory loading fails. */
export function CustomerDialog({
  onCancel,
  onStart,
}: CustomerDialogProps): ReactElement {
  const [directory, setDirectory] = useState<CustomerDirectory | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [selection, setSelection] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const select = useRef<HTMLSelectElement>(null);
  const dialog = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const opener = document.activeElement;
    select.current?.focus();
    return () => {
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = setTimeout(() => {
      controller.abort();
      if (active) setFailed(true);
    }, 10000);
    setFailed(false);
    setDirectory(null);
    setSelection(null);
    void loadCustomers(controller.signal)
      .then((value) => {
        if (!active || controller.signal.aborted) return;
        setDirectory(value);
        setFailed(!value.available);
      })
      .catch(() => {
        if (active) setFailed(true);
      })
      .finally(() => clearTimeout(timer));
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [attempt]);

  /** Keep keyboard navigation within the modal and provide the native Escape convention. */
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>): void {
    if (event.key === "Escape") {
      event.preventDefault();
      if (!submitting) onCancel();
      return;
    }
    if (event.key !== "Tab") return;
    const controls = dialog.current?.querySelectorAll<HTMLElement>(
      "select:not(:disabled), button:not(:disabled)",
    );
    const first = controls?.[0];
    const last = controls?.[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }

  const customers = directory?.customers ?? [];
  return (
    <div className="customer-dialog-backdrop">
      <div
        className="customer-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="customer-dialog-title"
        aria-describedby="customer-dialog-description"
        ref={dialog}
        onKeyDown={onKeyDown}
      >
        <h2 id="customer-dialog-title">Choose a customer</h2>
        <p id="customer-dialog-description">
          Choose a synthetic customer for read-only record questions, or start
          with general policies. Starting creates a separate conversation.
        </p>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (submitting) return;
            setSubmitting(true);
            onStart(selection);
          }}
        >
          <label htmlFor="customer-select">Customer for the new chat</label>
          <select
            id="customer-select"
            ref={select}
            name="customer"
            value={selection ?? ""}
            onChange={(event) => setSelection(event.target.value || null)}
            aria-describedby="customer-list-status"
            disabled={submitting}
          >
            <option value="">No customer — general questions</option>
            {customers.map((customer) => (
              <option key={customer.id} value={customer.id}>
                {customer.name} ({customer.id})
              </option>
            ))}
          </select>
          <p
            id="customer-list-status"
            className="customer-list-status"
            role="status"
          >
            {failed
              ? "Customer list is unavailable. General policy chat is still available."
              : !directory
                ? "Loading customers…"
                : customers.length === 0
                  ? "No customers available."
                  : `${customers.length} customers shown.`}
          </p>
          {failed && (
            <button
              type="button"
              className="button customer-directory-retry"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Retry customer list
            </button>
          )}
          <div className="customer-dialog-actions">
            <button
              type="button"
              className="button"
              onClick={onCancel}
              disabled={submitting}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="button button-primary"
              disabled={submitting}
            >
              Start new chat
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
