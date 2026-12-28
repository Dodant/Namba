# ADR-0036: An operator hides a comment; nobody removes one

- Status: accepted
- Date: 2026-12-28

## Context

A comment had no moderation of its own. An advert or somebody's phone number
under a good entry could be answered only by hiding the whole entry, or by a
purge from the shell. Comments beside an Origins link were not shown in the
back office at all. The notes had left the door open: if spam ever needs
answering, a delete plus something to undo it, not a delete on its own.

## Decision

`comments` and `origin_comments` each carry a `status`, `ACTIVE` or `HIDDEN`.
Public reads return `ACTIVE` only. An operator sets it from the back office, and
the same route puts the comment back, which is ADR-0002 applied to a remark.

There is no `DELETED`. On an entry it records that somebody asked and an
operator agreed, and nobody can file a removal request about a comment.

The event is `COMMENT_HIDE` or `COMMENT_RESTORE`, filed against the entry or
link so it reads in that one's log. Its `meta` holds the comment's id and the
operator's note, never the comment's text: `events` is append-only (ADR-0004),
so a copy there would outlive a purge.

## Consequences

- The public API gains no edit and no delete.
- A new public read of either table has to filter on `status`, or it shows what
  an operator took down.
- Hiding is not erasing. The words stay in the database, and the only thing that
  erases them is still a purge of the whole entry or link.
