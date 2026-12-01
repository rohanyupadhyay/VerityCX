# Chat Window Controls Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Minimize preserves a chat, end resolves it, and an idle launcher opens customer selection.

**Architecture:** Extend the maintained native Chatwoot source patch and its authenticated
resolution action. Accept lifecycle notifications only for the current verified widget
session; coordinate selection and launcher behavior in the existing React adapter.

**Tech Stack:** Chatwoot v4.19.1, Vue, React, TypeScript, Ruby, Docker, Vitest.

**Spec:** [Chat window controls](../specs/2026-12-01-chat-window-controls-design.md).

## Global Constraints

- Keep selected banking data read-only and never delete stored conversations.
- No welcome page or back button; retain explicit customer/No customer selection.
- Ending must resolve server state before clearing the active selection.
- Preserve explicit staff reassignment as the requirement for bot ownership.
- Never log or persist widget session credentials.

## Review Focus

- End failures and repeated clicks preserve the current chat without duplicate mutations.
- Pending first messages cannot race an empty-session close.
- Stale or untrusted lifecycle events cannot clear a newer customer's selection.
- Empty, reloaded, and externally resolved chats use the chooser on launcher clicks.
- Minimize and reopen preserve messages and unsent input.

### Task 1: Native controls and lifecycle

- [x] Extend the source patch in `config/chatwoot-widget/` with minimize/end controls,
  bounded native resolution, pending-input guards, and session-scoped lifecycle events.
- [x] Enable server-side end-conversation and disallow replies to resolved threads in
  `scripts/chatwoot_provision.rb`; make blank-session resolution idempotent.
- [x] Rebuild the widget and SDK; validate native UI, failure/retry, duplicate clicks,
  blank close, server-resolved state and rejected replies in the live browser.

### Task 2: Parent selection and launcher

- [x] Add failing tests in `frontend/tests/chat.test.ts` and `frontend/tests/App.test.tsx`
  for idle/active launcher clicks, trusted end events, stale events, failures and teardown.
- [x] Update `frontend/src/chat.ts`, `frontend/src/App.tsx`, and `frontend/src/styles.css`
  for ending state, lifecycle validation, cleared selection, idle launcher and unread styling.
- [x] Run frontend tests, typecheck/build, formatting, setup/ownership and handoff checks.
- [x] Update runtime documentation and verify active-customer and No customer flows live.

## Validation and review

- Frontend: 53 tests pass; TypeScript, production build and formatting pass.
- Setup/ownership and Chatwoot unit suites: 47 tests pass, including authoritative
  bot ownership checks after handoff. The native image builds successfully.
- Live native widget: minimize preserves an unsent draft; empty End dismisses and
  clears selection without creating a thread; failure preserves the chat and retry
  succeeds; an idle launcher opens selection and suppresses a forced stale unread dot.
- A chat with a sent message ends with native server status `resolved`; an attempted
  further customer reply receives HTTP 403. No conversation history is deleted.
- Pending retry disables End; retry during a held End sends no additional message.
  A real resolution followed by an injected failed HTTP response still clears the
  selection after authoritative native status arrives.
- Fresh review identified pending retries and lost resolution during an HTTP failure.
  Both were fixed in the native source patch and verified live; re-review found no
  remaining actionable issues.
- Ruling: retain the native session after End but clear parent authority and intercept
  its launcher; the next explicit selection uses the existing fresh SDK reset. This
  avoids a redundant reset while preserving stored history and session isolation.
