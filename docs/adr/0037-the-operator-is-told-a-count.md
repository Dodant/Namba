# ADR-0037: The operator is told that something waits, not what

- Status: accepted
- Date: 2026-12-28

## Context

A report or a removal request was seen only by an operator who happened to open
the back office. Somebody asking for their phone number to come down could wait
as long as that took.

## Decision

`NAMBA_WEBHOOK_URL` names one incoming webhook. Filing a report or a removal
request, on an entry or on an origin link, sends it the size of each queue and a
link to the dashboard.

- **Counts only.** A removal request usually restates what it wants removed.
  `admin.py purge` blanks that text here and cannot reach a chat server.
- **At most one message in five minutes.** Filing is open to anybody, so an
  uncapped message per report is a siren a script can hold down. What arrives in
  the gap is counted in the next message rather than dropped.
- **A webhook and not email.** One POST with a library already installed. Email
  is a mail provider, a sending domain and an address to keep.

## Consequences

- Delivery is best effort. A failed POST is logged and not retried, and a restart
  inside the gap loses the message being held. The dashboard is still the record.
- The gap lives in process memory (ADR-0008). A second worker would repeat
  messages.
- The URL is a credential. It is set on the host, and no log line carries it.
