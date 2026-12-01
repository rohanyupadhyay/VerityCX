# Chat window controls

The user requested separate minimize and actual end-chat controls, and a launcher
that handles having no active chat. The shared native header will show a minus
button labelled Minimize chat and an X labelled End chat. Minimize preserves the
session and draft. End resolves the native thread before dismissing it and clearing
the parent selection; history remains stored. Failure keeps the session usable with
an inline error. An empty session can also end without creating a conversation.

The launcher reopens an active chat. Without an active selection, including after
ending and after reload, it opens the customer chooser. Idle launchers have no unread
indicator. Loading/starting/ending states cannot launch overlapping sessions.

Use the existing custom Chatwoot source build, native authenticated resolution, and
the existing parent origin/source/session checks. Native lifecycle events carry only
the ephemeral current session identity. No new privileged backend endpoint, banking
writes, conversation deletion, or restoration of the removed welcome page is needed.
The user explicitly authorizes customer-side resolution here, superseding the earlier
design that disabled it; resolved threads cannot accept further customer replies.
Bot ownership after human handoff still requires explicit staff reassignment.

Implementation choices: use native inline progress/error states rather than a new
confirmation page; guard the supplied native launcher at its parent capture boundary.
Patch the native SDK's expanded-bubble X to a minus as well, with a matching title.

Alternatives: hiding the current control leaves the misleading behavior; a parent-only
reset would abandon an unresolved thread. Native resolution plus lifecycle events
matches the requested behavior and preserves the existing messaging boundary.
