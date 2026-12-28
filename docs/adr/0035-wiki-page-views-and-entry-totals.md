# ADR-0035: Wiki page views and cumulative entry totals

- Status: accepted
- Date: 2026-12-28

## Context

Operators need time-bounded traffic reports. Readers see a cumulative
count on each entry. A single page load can cause many HTTP requests,
and a refresh can repeat a visit to the same entry. The two displays
also need different retention periods.

## Decision

The public app reports the initial pathname and subsequent path changes
through `POST /api/page-view`. Reading an API resource alone cannot
increment an entry. [ADR-0028](0028-the-plugin-is-the-one-read-that-is-counted.md)
continues to govern the separate editor plugin counter.

| Measure | Unit | Storage |
| --- | --- | --- |
| Analytics page views | One accepted page report, including reloads | `web_views`, trimmed on the next recorded view at the 60-day UTC cutoff |
| Visitors | Distinct scoped hashes within the selected interval or group | Derived from `web_views` |
| Entry views | Starts of visits to an active entry, grouped by visitor and entry | `posts.views`, retained with the post |
| Origin requests | Individual HTTP requests | Separate `.requests` file, up to 20,000 rows within seven days |

The public app omits query strings and fragments. The server accepts a
limited set of paths, groups free-form values such as tag names under
wildcards and stores only the referring hostname or `Direct`. It uses a
scoped hash based on the wiki cookie, falling back to address and user
agent hashes. DNT and Global Privacy Control suppress page reports.
HTTP history has its own collection path.

For each canonical `/p/{id}` report, check the last recorded view by
that visitor on that path. A gap of at least 1,800 seconds starts a new
entry visit. A repeat extends the window even when the total stays the
same. Activity elsewhere can keep an Analytics session alive while the
entry's own window expires. The retention delete takes the write lock
before the check, and the counter update and report insert commit together.

## Consequences

- On upgrade, `db._entry_views` applies the same gap rule to retained
  reports from each post's creation time onward. Missing history cannot
  be recovered. Recomputing totals from a later window would lose visits.
- Counts are estimates. Disabled scripts, opt-outs, filtered agents and
  failed reports can reduce them. Shared or cleared identifiers can merge
  or split visitors. A recorded path alone cannot prove a successful read.
- Counting leaves edit timestamps, revisions and moderation events alone.
  Recent uses edit time. All content offers Most viewed, with descending
  entry ID as the tie-breaker.
- [Operator guide](../../README.md#web-analytics) and
  [entry view examples](../../README.md#entry-views) describe the UI.
  The backend exercises both measures in `test_web_analytics` and
  `test_entry_views`.

## History

- 2026-12-28 (`0d138e1`) added public wiki analytics and operations reporting.
- 2026-12-28 (`57b100f`) added cumulative entry views and the initial backfill.
- 2026-12-28: cut the operations pages that repeated another one. Security
  events was Logs filtered to 403 and 429, with nothing in it that led to a
  block; the HTTP status and Cache tabs regrouped the same requests; Overview
  and Performance were one table in two orders; the CI tab copied a GitHub page.
  What is recorded did not change.
