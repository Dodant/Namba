# Namba-frontend

React 19 + Vite + TypeScript. **Two documents**: the wiki (`index.html` →
`src/`) and the back office (`admin.html` → `src/admin/`). The wiki is
`src/api.ts` plus five pages and two components; the back office is its own
shell, its own stylesheet and a page per thing an operator does.

The core modules at the root of `src/` split by responsibility. **`api.ts` is the wire**: the vocabularies the backend mirrors,
the shapes it answers with, the client that talks to it, and the browser-local
state that stands in for accounts. **`drafts.ts`** holds the versioned unfinished
entry form and its storage checks. **`format.ts` is the other direction**: how
a stored string reads on screen and how a typed one comes back — a number's
punctuation, a numeral's size class, a date's distance from now, a markdown
body read as prose. It imports nothing, which is what makes the seam real.
**`uiLocale.tsx` is the provider** that picks a language, remembers it and
mirrors it to the cookie the server reads. The words themselves are seven
files under **`src/locales/`**, collected by `index.ts` the way `src/guide/`
collects the rules page — same reason, too: `MESSAGES` is typed
`Record<UiLocale, Messages>` and `Messages` is `typeof EN`, so a locale with
no map, or a map missing a key, does not compile.

`FORMATS`, `TAG_MAX`, `TAGS_PER_POST` and the seven moderation vocabularies
stay in `api.ts` whatever else moves: they are the hand-synced table in the
root `CLAUDE.md`, and `test_the_two_apps_still_agree` opens that file by name.

Dev server
proxies `/api`, `/uploads`, `/docs` and `/openapi.json` to `127.0.0.1:8000`
(`vite.config.ts`) — no CORS config needed locally.

## Two documents, and why

`/admin` is a second Vite entry, not a route in the wiki's bundle. The reason
that decides it is `index.css`: roughly 1,600 lines of global rules in which every
control is a `border-radius: 999px` capsule and the type is a serif meant for
reading, none of which belongs on a table of hashes. A separate document cannot
inherit it, and the build proves it — `main-*.css` is about 28 kB and `admin-*.css` is
12, with nothing shared. The wiki's JS did not grow either.

`admin.css` keeps the identity and changes the register: same green, same
terracotta for anything destructive, IBM Plex Mono on every numeral (a back
office is mostly numerals) — but system sans for the chrome, 13px, 32px rows,
hairline rules. Most controls and surfaces use `--radius` (6px); 9–10px dialog/
source containers and 999px status badges are intentional exceptions. They mark
a distinct overlay or compact state rather than acting as general controls.
**Do not import `index.css` into the admin app or `admin.css` into the wiki.**
They define the same custom property names with different values on purpose, and
one document loading both would be neither.

**The panel's `max-width: 900px` layout is a tablet, and a tablet is a thumb as
well as a width.** The rail lies down across the top there because a table needs
the width more than the navigation does — which is a device being planned for,
so `admin.css` ends with a `@media (pointer: coarse)` block that answers for the
other half of it. Its first rule is the one that matters: every control that
takes text goes to 16px, because iOS zooms the page in on anything smaller and
does not zoom back out, and the whole panel is 13px since density is the
register. **Every such control, not the ones a list happens to name** — the
wiki's own version of this rule enumerated three selectors and the two it missed
were on every page.

Density otherwise stays. What is already over the floor is left alone, and only
`.btn.small`, the nav strip, the gap between two buttons in a cell and the
bulk-select box move — into the same 33–40px band the wiki settled on, which
declines the 44 everyone quotes for the reason this file gives at the top: forty
rows at once is the feature and cannot pay it. The block is at the end of the
file rather than up with the tablet rules because it overrides selectors
declared further down, which is the placement `.keys` already argues for.

`req`, `qs`, `json` and `errorText` are shared from `src/api.ts`, so one place
knows how FastAPI reports an error and one place decides what a thrown thing
reads as. The panel also imports moderation vocabularies,
reason labels and `tagLabel` there, and `fmtDate` and `showValue` from
`src/format.ts`, because
"2 days ago" and `1,234` should read the same on both sides of the product. `src/admin/api.ts` adds the operator's shapes and
nothing else.

Four files, and the split is deliberate. A module that exports both a
component and a hook loses fast refresh for both, so `src/admin/state.ts`
holds the three hooks every page repeats -- `useUrlFilters`, `useAction` and
`useQueue` -- and nothing else. `src/admin/ui.tsx` is the panel's *shapes*:
`Head`, `Table`, `Row`, `Loading`, `Badge`, `Hash`, `When`, `Empty`, `Fail`,
`Pager`, `NoteField`, `Confirm`, `Drawer` -- none of which knows what an entry
is. `src/admin/sheet.tsx` is the four components that do: `EntrySheet`,
`StatusActions`, `Remarks` and `RemarkDialog`. Put a hook in `state.ts`, a shape in `ui.tsx`, anything that
knows the shape of a post in `sheet.tsx`; `useDialog` stays private inside
`ui.tsx` because only `Confirm` and `Drawer` use it.

Getting there in development needs a rewrite, because `/admin` is a router path
and `admin.html` is a file: a small `configureServer` middleware in
`vite.config.ts` points `/admin*` at it. In production `main.py`'s catch-all
does the same thing. The `basename="/admin"` has to be identical in both, or
every link in the panel is wrong in one of them.

### Inside the panel

- **Login has two stages and only the second returns `Who`.** The password call
  returns a five-minute opaque challenge; `Login.tsx` clears the password and
  exchanges that challenge plus the six-digit authenticator code for the
  httpOnly session. Do not collapse the API types into one response or treat a
  successful password check as a signed-in operator.
- **`NAV` in `AdminApp.tsx` is the rail.** One list, so a page cannot exist
  without appearing in it or appear in it without existing. Add a page by adding
  a line and a `<Route>`, never a link to something unbuilt.
- **Shareable list filters live in the URL.** The content, comments, requests,
  reports and log lists survive a reload, can be bookmarked, and can be sent to
  somebody -- which is what makes every dashboard card a link with its filter
  already applied, and what lets `Log`'s route be only a *default*: `/changes`
  starts at `kind=anon` and `/audit` at `kind=admin`, and either can be
  widened from the query string. The heading and the sentence under it follow
  the effective kind, never the route, or a widened log says "every write a
  visitor has made" over rows an operator wrote.
  Blocks' live/history toggle and Abuse's time-window thresholds are local
  triage controls. The search *box* is local until Enter commits — typing into
  the query fires a request per keystroke and puts every prefix of the word in
  the history. Any URL-filter change clears `offset`, because page 4 of the old
  filter is not page 4 of the new one — and that rule lives in `useUrlFilters`
  in `state.ts` rather than in each page, where five copies of it would drift
  apart. Pass `offset` in the same call
  to page without resetting; the `Pager` is the only caller that does.
- **A decision is `useAction`.** Every handler in the panel is the same
  `setBusy(true)` / try / `setErr` / `finally setBusy(false)`, written once. It
  takes the page's error setter
  rather than owning one, because `Entry` draws that string twice — on the page
  and inside a modal, which makes the page behind it unreadable — and it does
  not clear the error on the way in, since only two callers want that.
- **A queue row opens the entry beside the reasons, and the page keeps the
  diff.** `EntrySheet` is that drawer and `Reports`, `Requests` and `Content`
  all use it; `/content/:id` is unchanged, still linkable, still where the
  diff and the revision list live. The split is by question rather than by
  entry -- deciding about an entry is the drawer, studying one is the page --
  because the reasons alone never answered whether the entry deserved them
  (ADR-0025). It costs no route: `adm.post(id)` already carried the body, the
  reports, the requests and the comments, which is why
  reports have no detail route of their own.
- **A queue advances by itself.** `useQueue` holds a *position*, not an id, so
  the decided row drops out and the index it vacated is the next item -- and
  the list reloads without being blanked (`load(true)`), or the sheet would
  close and reopen underneath the operator. Both ends stop rather than wrap.
- **`↑↓` and Enter move and open; no single key decides anything.** The arrows
  and `jk` are handled on `<tbody>` in `ui.tsx` and on the drawer, both by
  moving real DOM focus rather than tracking a cursor -- which brings
  scroll-into-view and the focus ring for nothing, and leaves Escape to the
  dialog. `/` is the one global key, in `Keys` in `AdminApp.tsx`, and from a
  page with no search box it goes to `/content` and focuses that one. Its
  focus happens in an effect on the new pathname, not in a frame callback:
  React commits when it commits.
- **`Remarks` in `sheet.tsx` is one subject's comments**, on the entry page,
  in the entry sheet and in the Origins page's drawer. `pages/Comments.tsx` is
  every comment on the wiki, newest first. Each comment carries its own Hide or
  Put back, both lists ask through `RemarkDialog`, and hidden ones stay listed
  with a badge (ADR-0036). A row there is keyed by `kind` and id, because the
  two tables number their rows apart.
- **A bulk status change is a loop over `setStatus`, not a route.** The audit
  log wants a row per entry regardless, so a batch route would save round
  trips and nothing else, and fifty concurrent ones against a single SQLite
  writer is a queue with extra steps. It runs in order, counts a 409 as
  "already that" rather than raising, and the ceiling is a page of rows -- the
  `ponytail:` comment in `Content.tsx` names it.
- **Whoever wrote a row is a link back into the log.** `Hash` takes an
  optional `to`, and everywhere a visitor's hash is drawn -- the log's own
  From column, the queues, the entry page, abuse, blocks -- it points at
  `/changes?ip=…&kind=all`. That is the question four characters of a hash
  exist to raise, and until the log took filters it had no answer outside the
  abuse page's window. The other half of that column is an operator, so
  `LogTable`'s `ADMIN` badge is a link too, to `/audit?who=…&kind=admin`:
  those are the only two things a row can be traced to, because nobody here
  has a name.
- **The body is shown as source.** An operator judging vandalism wants the
  characters a stranger typed — a link's real href, a zero-width space, the
  twelve blank lines — not the paragraph they render into. This is the one place
  in the product that deliberately does not use `react-markdown`.
- **And a value is shown as stored, for the same reason.** The panel shares
  `showValue` with the wiki but never hands it a format, so a calendar entry
  reads `12-25` in here and "25 December" out there. That is not an oversight:
  one of the places this draws a value is the field an operator retypes it in
  (`Change the number` on `Entry.tsx`), and a localized date in that box would
  be sent back as the new value. An operator correcting or judging a value
  wants the characters that are stored.
- **In Memoriam is said where the format is.** The entry page and
  the sheet draw an `IN MEMORIAM` badge after the format, and the year as a
  second `.hash` beside it; the content table puts both after the number,
  in the column that already says how the number asked to be written. An
  operator judging an In Memoriam entry is judging whether it is a deceased
  person's date of death, and could not see the
  flag at all before. `Row` carries the pair as raw ints off the row like
  `grouped`, because the list is not `shape()`d; `FullPost` gets them from
  `Post`. Neither is editable here -- the next bullet.
- **Editing goes to the wiki's own form, except the number.** `/p/:id/edit` in
  a new tab, as a plain `<a>` because it is another document. There is one place
  that knows how a number value is parsed and how `grouped` follows the commas,
  and a second editor in here would be a second answer.
- **A page's heading is its name and its one number.** `Head` in `ui.tsx`
  draws `Reports  14 open`, and `hint` is for the sentence that is genuinely
  not guessable from the page -- what a blank status column means, what a
  window is counted over -- and is left off where there is no such sentence. A
  heading with three lines of prose under it costs the first row of the table
  the top of the screen on every visit. The hint is on its own row inside
  `Head` rather than a third flex item: a `max-width` clamps a flex item's
  hypothetical size, so a capped paragraph sits up beside the heading and
  reads as part of it.
- **A list that failed offers the way back.** `Fail` takes the page's own
  `load`, so a retry keeps the filters, the scroll and the place in the queue
  that a reload would lose. A list still loading draws `Loading`, which is the
  same head and the same row height as the answer -- a centred word occupies
  none of the space the table will.
- **The number is the exception, and only because the wiki refuses it.** That
  field is `readOnly` on the wiki's form on purpose (see *Mirrors the backend*
  below), so this panel is the only place a mistyped value can be corrected at
  all — `Change the number` on `Entry.tsx`, over `adm.renumber`. It is still not
  a second parser: the dialog sends what was typed and the format it is showing,
  and `resolve_format` on the server settles the spelling, the separators and
  the sort key. The answer is refetched rather than patched in for that reason,
  and a refusal is drawn *inside* the dialog — 409 for the same number back
  again, and 422 for an abbreviation with no letters in it or a date that is
  not a day of the year, are the ordinary replies here, and the page behind a
  modal is inert and unreadable. Those two formats are refused rather than
  read, which is why they are the refusals an operator meets: the panel offers
  every format the wiki has, including the two that can be wrong about the
  value. Auto-detect keeps an abbreviation one and does **not** keep a date
  one, because `parse_number` never guesses a date — so "Work it out" on
  `12-25` files it as Mixed, at `/n/`. That is why the select starts on the
  format the entry already has.
- **A closed `<dialog>` is hidden by a *user-agent* rule, so never give one an
  unconditional `display`.** Cascade origin is settled before specificity: a
  plain `.sheet { display: flex }` beats `dialog:not([open]) { display: none }`
  however it is written, and the drawer is then drawn in the flow at the foot
  of every page that can open one. `.sheet[open]` is the rule.
- **`Confirm` is a native `<dialog>`.** `showModal()` brings the focus trap,
  Escape, `::backdrop` and an inert page; hand-rolling those is a hundred lines
  and half of them wrong. Not `window.confirm` either — it blocks the event loop
  and cannot hold the note field these actions want. Its copy always says what
  will happen *and what survives it*, because on this wiki the second half is
  the surprising one. `closedby="any"` makes a press on the backdrop a Cancel:
  it arrives as the `cancel` event Escape sends, so `onCancel` answers both.
  The drawer does not take it — a stray press there would close a queue. Both
  fade in and neither fades out, since a dialog's words belong to the state
  that opened it and are gone the moment it closes.
- **A diff line's sign is mapped to a class name, never interpolated.** `-` and
  `+` are not valid in one, and built by template the name is one the
  stylesheet can never match. `SIGN` in `Entry.tsx` is the mapping and
  `admin.css` names the same three.

```sh
npm run dev
npx tsc -b --noEmit && npx oxlint src && npm test && npm run build  # all four must be clean
```

**`npm test` is `node --test` and nothing else** — no vitest, no jsdom, no
config. It covers the formatting functions in `format.ts` and the draft storage
contract in `drafts.ts`. The formatting checks cover a value's punctuation, its
size class, a date's distance, a body read back as prose, and the regex that lights a number up inside a title. Those take a
string and return one, so there is nothing to render and nothing to mock, and
Node has run TypeScript directly since type stripping stopped being a flag.
`erasableSyntaxOnly` in the tsconfigs is what keeps that true.

A `.test.ts` lives in `src/` beside what it tests and is typechecked by
`tsconfig.node.json` rather than the app's project — the header on that file
says why, and it is a reason not to undo.

A component test would need a renderer and a DOM, which is a dependency and a
config file for what the typecheck and one build already catch. If one is ever
worth it, that is the conversation to have then, not a framework installed now
against the possibility.

**`-b` is not optional there.** `tsconfig.json` is a solution file — `"files":
[]` and two `references` — so a bare `tsc --noEmit` has nothing in its own file
list, ignores the references, checks not one line and exits 0: it passes
`const x: number = "not a number"`. `npm run build` runs `tsc -b`, so the build
is a real typecheck; the bare command on its own is a green that means
nothing. `-b --noEmit` builds the referenced projects' types without writing
any.

## Origins

The seventh tab is not a format. `/origins` lists where names came from and
`/origins/new` files one, and both live in `pages/Origins.tsx`; `FmtTabs` in
`Home.tsx` is the one strip the index and this page both draw, so the tab
exists in a single place.

**An entry is one link, never a chain.** `Origin` in `api.ts` says this name
came from that one, with the story between them. `JavaScript ← Java ← Java
coffee` is two entries, joined in `origins.ts` because one entry's origin is
another's name — compared NFC and case-folded, drawn as typed. A chain
therefore grows when somebody files the next link, and a name with two origins
is two entries, the way two meanings of 42 are. `origins.test.ts` holds the
joining, the loop guard and the language rule below.

- **The form publishes a chain as a loop over one route**, `POST /api/origins`
  per link. Each link is true on its own, so half a chain is still a list of
  true things; the links that landed leave the form, or a second press of
  Publish would file them twice.
- **A link told in two languages is drawn once.** `preferLang` keeps one entry
  per (name, origin) pair, the reader's entry-text language first. "Written
  in" on the form is the same free-form name `Post.lang` is.
- **Edit on a link is shaped like an entry's.** `/origins/:id/edit` has the
  story, the two notes and the language in fields, and under them the
  Translations panel `PostForm` draws. The two names are shown and not
  offered. A translation here is another row for the same pair rather than a
  child of this one, so the panel's rows link to each telling's own edit page
  and "+ Add translation" is `/origins/:id/translate` — the filing form with
  the names fixed and the languages already told off the menu. The History
  aside is `PostForm`'s too, each row titled `name ← origin` with that
  version's notes and story under it, since a version keeps words and not names; a
  restore refills the fields from what came back.
- **An entry is laid out as `PostPage` lays out a number's**, with its
  classes: the hero with the name where the numeral is, the meta row's like
  and Show credits / Edit pair, the story as the body, and the names further
  back where related entries go. No tab strip, as on `/p/:id`. Language tabs
  appear once the pair is told twice and are links between the tellings,
  since each is a row with an address of its own.
- **An entry's rail is `PostPage`'s.** Edit history, `Comments` and
  `FlagPanel`, about the link that was asked for; the last two are the same
  components with `origin` set, which only changes the route they call.
- **Each name on a form's row has a picture button at its far end.**
  `components/ImageButton.tsx` is the one image control in the app, and
  `PostForm` draws the same one at the end of its title's row: it uploads
  through `api.upload`, then shows the picture and removes it on a press.
  It has no label over it, so what it is arrives as a `data-tip` on hover or
  focus. `onBusy` is how `PostForm` keeps Publish off mid-upload and
  `onBroken` how it learns a recovered draft's picture is gone. In
  a chain the middle name's picture is sent twice, as its note is — as one
  link's `origin_image` and the next one's `name_image`. The entry draws the
  two under its meta row.
- **A link is liked the way an entry is**, with the same `Like` button told
  the id is an origin's: its own route and its own localStorage key, since the
  two tables number their rows apart.
- **A loop is refused in the form and survived in the list.** `loops` stops a
  chain that arrives back at its own first name; `chain` carries a seen set
  anyway, since the form is not the only way to write to an open API. A name from its own
  spelling — `Nike ← Nike` — is not one: `loops` lets it by, and `rows` does
  not count it as its own origin, or the link would hide itself.
- **A row is a link to `/origins/:id`**, the entry: that link and every link
  it leads back through, each with its story.
  The page is worked out from the whole list like the rows are, so there is
  no second read. "N names came from here" there is `/origins?q=`, which is
  the list's only filter: it has no box of its own and always draws chains
  folded, so the Origins tab is the way back to the whole of it. The row's like is the index's
  `.ix-like`, so it is revealed and hidden by the same rules.
- **`Names` draws the list's rows and the form's preview**, so what the
  form promises is what the list does.
- **The back office has one page for it**, `admin/pages/Origins.tsx`: every
  link with its status, hidden ones included, and a Hide that is its own
  undo. One row is one link there too, so hiding one cuts a chain at that
  point and takes nothing else. A refusal — the 409 for a link that would now
  close a loop — is drawn inside the dialog. `Edit ↗` on a live
  row is the wiki's own form, as an entry's is, and `Rename` is the one
  thing that form refuses: the two names, over `adm.renameOrigin`, with the
  refusals — the same names back again, a loop — drawn inside the dialog.

## Two kinds of language

Interface locale and entry language are separate state. `UiProvider` owns
`namba.uiLocale` and changes Namba's controls, explanatory copy, document
language, dates and numeric punctuation. It mirrors that non-sensitive choice
to `namba_ui_locale` so server-written titles agree after a refresh;
`Accept-Language` covers the first request. `contentLanguage` owns
`namba.contentLang` and changes only which entry translation list APIs prefer,
falling back to the original text. Changing one must never change the other.

Number identity stays locale-neutral. `showValue()` formats the stored string
without converting it to a JavaScript `Number`, so long integers keep every
digit. The new-entry form sends its raw localized spelling plus `number_locale`;
the backend normalizes German `1.000,5`, French `1 000,5` and English
`1,000.5` to the single stored value `1000.5`. Links always use that raw stored
value, never the formatted display string.

The interface picker is always present because it describes what this bundle
can render. The entry-text picker is populated from `/api/languages` because it
describes what contributors have translated. Adding an interface locale is a
file in `src/locales/`, a line in `UI_LOCALES` and a line in `MESSAGES` — both
in `src/locales/index.ts` — and nothing else: that list is the union type, the
footer's `<option>`s, the saved-value check and the `navigator.language` match,
so there is no second copy of the seven codes to keep in step. **A new key
goes into `en.ts` first**, because that is what `Messages` is read off; the
other six then fail to compile until they answer it, which is the check this
app has instead of a test runner. Adding a content language remains data, not
a frontend release.

Punctuation that belongs to a language belongs in its strings. The space
before the CC0 sentence is in `cc0After` for the four locales that want one,
because Korean, Japanese and Chinese continue straight off the link with a
particle. A ternary over locale codes in the component would be a locale set
to keep in step disguised as a styling decision.

`Recent`, `Random`, `+ Add`, visible `Search…`/`Search` labels, `GitHub`, `API`,
`Markdown` and `CC0` are one compact English product vocabulary in every
locale. The navigation words only help a reader move around: Add opens the form
and Search submits a query. The detailed search `aria-label` stays localized,
as do actions whose outcome matters — Publish, Save, Delete, Restore, linking,
reporting and every confirmation. `GLOBAL_NAV` and `GLOBAL_TERMS` in
`src/locales/shared.ts` hold the
shared words that otherwise live in locale maps; API, Markdown and CC0 are
proper technical names already written directly. There is no About control
today; if one is added, it belongs with this vocabulary too.

The guide's prose is a third, explicit document choice under `src/guide/`.
An interface locale does not promise a guide translation: Japanese UI may
therefore offer the English and Korean guide documents until `ja.ts` exists.

## Deliberately absent

No Redux/Zustand/React Query, no Tailwind, no component library, no test runner.
`useState` + `fetch` + one `index.css` covers this app. Reach for a dependency
only when a few lines genuinely will not do.

The one that earned its place is **`react-markdown`** (with `remark-gfm` and
`remark-breaks`), for the entry body. It renders to React elements and escapes
raw HTML, so `<script>` and `<img onerror>` in a post arrive as text and
`javascript:` hrefs come out empty — on a wiki anyone can write to, that
default *is* the security model. **Do not add `rehype-raw`.** It turns that off,
and the moment it goes in this app needs a sanitiser it does not currently have
and a reason nobody has offered. It costs about 47 kB gzipped, which is the
trade: a `marked` + `dompurify` pair is a third of that and hands you the
sanitiser config to get wrong.

- Styling is `src/index.css` alone: CSS custom properties on `:root`, dark mode
  via `prefers-color-scheme`. Numerals use `--mono` with `tabular-nums` — that
  alignment is the whole visual identity, keep it.
- **Two type voices, and the `--fs-*` tokens are named per voice.** Mono is
  the app talking — labels, counts, the words on a button — and serif is the
  wiki's words, and each voice's sizes are a short named ramp on `:root`
  (`--fs-label` up to `--fs-ctl`, `--fs-fine` up to `--fs-lede`). Reach for a
  name rather than a number: while every rule spelled its size out, two rules
  meaning the same thing could miss by half a pixel and nothing said so.
  A size the two voices share gets no token, because it is a coincidence and
  one name over the pair would tie a heading to a numeral. A size that is a
  threshold or a step in a curve stays spelled out — the 16px in
  `(pointer: coarse)` is iOS's zoom floor, not this body size that equals it.
  **There is no spacing ramp and adding one is not a tidy-up.** Those numbers
  are derived from each other rather than picked — a control's padding is
  another control's so the two stand level, the scroll padding is the sticky
  bar measured at its breakpoint — and one value serves two unrelated jobs,
  so naming them would couple what only happens to be equal. No test notices
  either half: the exemptions are a list, and a hand-kept list is the thing
  this would be written to prevent.
- `--muted`, `--faint` and `--fainter` are set by their contrast against
  `--bg` — 5.6, 5.1 and 4.6 to 1 — not by eye, in both themes. They carry the
  field hints, placeholders and byline rows, which is most of the instruction
  on the page; set by eye they land near 3 to 1 and are unreadable at 10px.
  They will look too dark next to a mockup that never had to be
  read at 10px; that is the trade, and lightening one is a regression, not a
  polish. Four legible greys under `--ink-soft` is a narrow band on purpose.
- **A colour that has to turn over with the theme is a token, and there is one
  `prefers-color-scheme` block.** A second one is the symptom rather than the
  fix: it is a literal somewhere else being patched for the dark half, and the
  patch sits nowhere near the rule it is for. That is how `--hit-soft` and
  `--hit-line` — the fill behind a hit message and the border on a control
  that destroys — were found, each with a trailing query of its own, and how
  `--shadow` was. So the block swaps the palette and nothing else, and a new
  one means a colour wants a name.
  `--shadow` is the whole treatment of a box that floats over the page —
  the search suggestions, a "See more" popover, the select's picker — minus
  the three parts that carry over by themselves. `--panel`, `--line` and
  `--radius` each turn over on their own and a shadow does not: written as a
  mix of `--ink` it comes out a pale halo once `--ink` is cream, and written
  as ink itself it stays black and does nothing on a dark page. Its dark value
  is black rather than a tint of the palette, because a shadow reads on that
  ground only by being darker than it. **A fourth floating layer takes the
  token, not a fourth recipe.**
- Every control the reader types in or presses is a capsule —
  `border-radius: 999px` — buttons, chips, selects and inputs alike. The
  textarea is the one exception: at 104px tall a 999px radius is a half-circle
  at each end and the text runs into it, so it takes 20px. It is also as tall
  as what is written in it (`field-sizing: content`), up to `60dvh`, so a long
  entry is read whole and Publish stays on the page; a browser without the
  property keeps the 104px box and its grip. Containers are not
  controls and keep `--radius`: panels, cards, the picker, images.
- A row of chips is `flex-wrap: balance` after its `wrap`: the rows share the
  chips out, where plain wrapping fills each and leaves one over on the last.
  A scroll port inside the page — the rail, its revision list, a select's
  picker — draws a thin bar in `--line`; the OS one is a grey gutter down a
  column of warm paper.
- The focus ring sets no `border-radius` of its own. An outline already
  follows the radius the element has, and a radius forced here squares off
  every capsule for as long as it holds the focus.
- Hover is a 120ms colour transition and nothing else moves. No transform, no
  size change, so a pointer running down a list of rows leaves no trail. A
  `prefers-reduced-motion` block cuts it. The one size that does run is a
  pill folding its words away at a breakpoint — the header's three at 900, the
  hero's `Add another meaning` at 1130: the label's width goes to 0 and the
  pill's padding to a circle's over 220ms, because nothing there answers a
  pointer and a window dragged across the line otherwise sees two layouts cut
  together. `interpolate-size: allow-keywords` on those two groups is what
  lets `auto` be one end of it; a browser without it gets the cut.
  **Two more things arrive rather than appear, and neither answers a pointer
  passing over it either.** A "See more" popover fades over 140ms with 4px of
  travel, in and out; the phone's band popover fades in only, because all of
  its placement hangs off `:popover-open` and a fade out would be drawn with
  none of it. The search suggestions and a select's picker take the same
  140ms and 4px, so the floating layers are one motion as they are one
  treatment; the suggestions fade in only, since React takes the box out of
  the document when it closes. And a `<details>` opens down its own height over 200ms through
  `::details-content` — every fold **except the index's**: a band is hundreds
  of rows to lay out per frame, and its folds call `measure` the moment they
  open, which mid-flight reads a box still closed. `details:not(.ix-bands *,
  .chips-fold)` is that line; a fold added to the index belongs behind it.
- **The wiki's words select and the app's words do not.** One `:is()` list
  near the top of `index.css` holds the app's: every control, every label
  naming a section or a field, and every sentence the page says about itself
  — the form's heading and intro, the fine print, the empty states. What a
  reader wrote is what comes away with a drag: numerals, titles, blurbs,
  bodies, bylines. Nobody quotes "One entry per meaning" out of a wiki, and
  without this a drag from a title comes away with band labels and counts
  sitting on top of it. **Anything new that the app says, rather
  than the wiki, belongs in that list.**
- A field joins the page's selection only while it has the focus. Chrome
  computes `user-select: none` on an `<input>` as `none` and not the `contain`
  the spec asks for, so a blanket rule would cost you selecting what you
  typed; `:focus` buys it back, and in time, because a click focuses on
  mousedown before the drag begins. Without it, dragging over the form lit up
  every placeholder and the file input's "No file chosen" — none of which the
  copy ever actually contained.
- 24px is the floor for anything you press. The two borderless like buttons
  use 10.5px type on post/card rows and 11px in the index, and buy the target
  with padding, then hand it back to the row with a matching negative margin, so the hit box grows and the
  layout does not move. Do not "tidy" the negative margins away. On a coarse
  pointer the same trade is made once more, in the `@media (pointer: coarse)`
  block near the end of the file, before the footer and to-top rules, which
  lands the small controls at 33–40px. A width query cannot ask that question: an iPad at 1024px needs it and a 480px
  window on a desktop does not.
- `overflow-wrap: break-word` is inherited from `body`, and the two
  single-column grid overrides say `minmax(0, 1fr)`. Both are there because
  a title is a string a stranger typed: one unbreakable word otherwise widens
  the document to four times the viewport. `break-word`, not `anywhere` —
  `anywhere` feeds min-content sizing and collapses the columns. The
  numerals keep their own `anywhere`, which is deliberate and different.
  `break-word` cannot save a box that is *sized* to the whole word, which is
  what a column flex with `align-items: flex-start` does to its children:
  `.rev b, .rev span` carry `max-width: 100%` for exactly that, or one long
  revision title takes the document out to 1008px on a 390px screen.
- Selects are real `<select>`s and stay that way. The dropdown is styled with
  `appearance: base-select` and `::picker(select)` behind an `@supports`, so
  Chrome 135+ gets the picker in the page's own palette and everything else
  gets the OS menu it already had. Do not replace one with a div-and-`<ul>`
  listbox to style it in more browsers — keyboard, type-ahead, mobile and
  screen readers all come free here and all have to be rebuilt by hand there.
  Options set no font of their own: they inherit, so a field's picker is
  Newsreader like the field and the header pill's is mono like the pill.
- Two voices, three families, all from Google Fonts in one `index.html` link:
  Newsreader for prose, Gowun Batang behind it for Hangul, and IBM Plex Mono
  for `--mono`. It is the one external asset the app loads. If it is chrome or
  a number it is mono; if it is content prose it is Newsreader. The wordmark is
  Newsreader too — a masthead speaks in the page's own voice — over a mono
  strapline, which is where that pairing comes from. There is no third *voice*
  and there must not be one.

  Gowun Batang is the serif in a script Newsreader has no glyphs for, which is
  why it is not one. A font answers only for the characters it has, so the
  order in the stack is what splits the scripts: Newsreader takes the Latin,
  Gowun Batang takes the Hangul, and reversing the two would hand the Latin to
  a Korean face as well. Before it, Hangul fell past Georgia to whatever the
  platform calls `serif` — AppleMyungjo on a Mac, a Batang on Windows — so the
  Korean UI and every Korean entry title on the wiki were set in a face nobody
  had chosen. It carries 400 and 700 only: Korean at 500 comes out 400 and at
  600 comes out 700, which is the weight either side and never a synthesised
  bold, because faux bold on Hangul thickens the strokes until the counters
  close. The CJK subsetting is what it costs — the font stylesheet is a great
  deal larger than it was, though a page fetches only the subsets whose
  characters it shows, and a page with no Hangul fetches none of them.

  The mono voice is left to fall through, and that is not an oversight either:
  IBM Plex Mono has no Hangul, so a Korean field label comes out in whatever
  the platform calls `monospace`, which is a sans. It is the right shape by
  accident — every Hangul syllable is already a square of the same width, so a
  Korean label is monospaced without a monospaced font, and the letter-spacing
  on `.field-label` is doing the rest. Do not add a fourth family for it.
- `Home` has two views off one `?view=` param, `Index` (default) and `Feed`, and
  they are two components rather than one with a branch through its hooks —
  otherwise it fetches both. `Index` is a list, not a grid: one row per number,
  the value right-aligned in a fixed 104px column so the numerals line up down
  the page. It reads like the source `Memorable Numbers.md` on purpose. Values
  longer than 7 characters get `.long` and shrink rather than widening the
  column for every "7" — the class comes from `numSize()` in `format.ts`, shared
  with the feed rows, the cards and both heroes, because one font size either
  shouts at "7" or breaks on "1960년 4월 16일 오후 3시" and a viewport clamp
  cannot tell those apart. The two heroes ask the line instead where it can
  answer: under `@supports (text-fit: shrink)` every value starts at the short
  band's size on one line and is shrunk to the row, so `.mid` and `.long` are
  the fallback there. On `/p/:id` the title wraps under a numeral that took
  the row; on `/n/`, `/a/` and `/c/` the numeral is alone in its column and
  is fitted to what `Add another meaning` leaves — and below 1130 that pill is
  its `+` alone, the words clipped as the header's are. Under `@supports
  (text-box: trim-both cap alphabetic)` the numeral's box is trimmed to its
  digits and the pill's words to their capitals — the header's three pills
  with it, being the other pills that carry their words in a span — so the air over one and the
  centre of the other are not a font's line metrics; the pill's height is
  spelled out there because its padding was measuring the untrimmed line, and
  `.lbl` clips on the inline axis alone or the trim takes its descenders. The Integer tab bands by magnitude, the
  Abbreviation tab by first letter — `ABBR_BUCKETS` in `api.ts`: A to W, then
  X – Z together, then 0 – 9 last, the keys the API returns in `bucket` — and
  the Calendar tab by month, `MONTH_BUCKETS`, January to December. The other
  three tabs are one band named for the format. Each band is a
  `<details>` open by default, and the
  category filter is the same thing closed by default — the browser owns the
  collapse, so there is no open state to hold anywhere. A closed filter still
  shows the tag that is on, or it would hide why the list is short. A single
  number past `FOLD_OVER` entries is a third `<details>`, open, its summary
  the count: it is there to be closed by a reader who wants past a number the
  wiki has taken to, and it never hides an entry from one who did not ask.

  **The three banded tabs carry a rail, `.ix-toc`.** Integer, Calendar and
  Abbreviation list every band of the tab on the right, sticky at the same
  104px `scroll-padding-top` lands a band at. Below 560 the same `<nav>` is a
  `[popover]` opened by `.ix-jump`, a corner button beside `ToTop` that names
  the band you are in; above 560 `index.css` undoes the UA's popover box and
  hiding, so one element is both and the top layer is why neither needs a
  z-index. A jump inside it calls `hidePopover()`, since a press inside is not
  a light dismiss. Each line is a plain `<a href="#band-…">`
  over the bucket key, so the fragment is locale-neutral, and the work is
  the router's and `ScrollTop`'s — whose hash effect also opens a closed
  `<details>`, since `:target` cannot. Two cases the hash effect never sees
  are `Index`'s: a band link opened cold, which arrives before the first
  answer has drawn the band, so that answer opens and scrolls to it once; and
  a press on the band already in the hash, closed by hand since, which the
  rail's `onClick` opens. An empty band is a `<span>` in `--fainter` with no
  rule beside it, kept so the rail has one shape per tab. `.ix-bands` is a
  grid only as `.rail`: an empty `auto` track keeps its gutter, which would
  take 20–40px off the single-band tabs. The rail's lines join the
  `(pointer: coarse)` block like every small control. Each line carries the band head's two
  figures as `4 - 6` — numbers, then entries, folds included — beside the label in the rail. The
  popover draws neither; the link's accessible name still says both. Integer's lines are `10²`-style (`INT_SHORT`)
  with the band label as the accessible name. Where the reader is comes from
  one `IntersectionObserver` and is said with `aria-current="location"`, and
  shown by one accent bar, `.ix-toc::before`, that slides down the grey track
  to the current line: `Index` measures that line into `--at` and `--h` and
  marks the nav `data-placed` (an attribute, since React owns `className`).
  It is the one thing in the index that moves rather than recolours, because
  the track is the page in miniature; the global reduced-motion rule makes it
  jump. The phone popover shades the current cell instead. No
  z-index: it has a column of its own and nothing passes under it.

  **The Calendar tab breaks one of those defaults, and is the only tab that
  does.** It draws a month with nothing in it, where every other band is
  skipped when empty, because twelve months are a calendar and a year missing
  August reads as a bug rather than as a month nobody has written about.
  `keep` on the `Band` type is that one, and it is optional so the other five
  tabs keep the behaviour they had. Its twelve months open like every other
  band: eleven closed headings is the table of contents that default exists to
  avoid, and a reader who came for April should not have to open April.

  **And every month carries On this day and In Memoriam folds at the foot of
  its list**, closed, opening in place and in that order with no dividing rule.
  The list above is what the day means, the first fold is what happened on it,
  and the second is who died on it. `subs` on the `Band` type, beside `keep` and
  `now` and the Calendar tab's alone. The split is **per entry**: December 25
  can keep an ordinary meaning in the list, a historical event in the first fold
  and a memorial entry in the second, so a date is drawn in each place it has
  entries for, and `bandCount` therefore counts the month's list and both folds
  and de-duplicates the dates by `value` — a closed band's one line is all it
  says about itself. The summary is `.ix-fold`, the same disclosure a number
  past `FOLD_OVER` gets, **indented to the title column**: left at the gutter
  its caret sat in the band head's own caret column and it read as a second
  heading rather than as more of the list. Below 560 the numeral stops being a
  column and the indent goes with it. Its count is `m.common.entries` and not
  `m.home.foldedEntries`, which only ever opens past ten and so never had to say
  "1 entries" (ADR-0029).

  **`measure` is at module scope because of that fold, and it calls it on
  open.** These are the only rows in this index hidden when they are first
  drawn, and whether a hidden row can be measured is the browser's call: with
  `::details-content` it stays laid out and measurable, without it the rows are
  `display: none` and measure 0, are never marked `cut`, and no later pass
  corrects them — so `.ix-more` would be missing from every row in the fold for
  good. One layout on a gesture the reader made. **Do not put it back inside
  the effect.**

  **What the date does instead is colour.** The heading of the month it is and
  the numeral of the day it is take `--today`, the one cool colour in a warm
  palette and the only thing on this index coloured by when it is being read
  rather than by what is written — `Band.now` for the heading, a `.now` on the
  numeral for the day, both read from `todayMonthDay()` at render so a page
  left open overnight is right the next time it draws. The day also carries
  `aria-current="date"`, because colour is otherwise the whole of it
  (ADR-0026).

  **And its numeral column says the day alone.** `showDay()`, not
  `showValue()`: the month is the heading over the row, so "September 11" down
  every row of September is that heading repeated nine characters at a time in
  the one column the index is read down — and that column is 104px of tabular
  numerals on purpose. Plain digits with no locale suffix for the same reason,
  since the heading above them is localized already. Two things buy the
  context back: the numeral link carries the whole date as its `aria-label`,
  because a link whose accessible name is "11" has lost what the heading was
  holding and nothing reads a heading for a link it jumps to; and the row's
  popover keeps `showValue()`, since a layer has room a row does not and out
  there the heading is behind it rather than above it. Every hero — `/c/`,
  `/p/:id`, a card, a feed row — keeps the whole date too.

  The numeral stays outside it — it links to `/n/:value`, and a link inside a
  summary is one click that has to be two things. Its rows need the
  `.ix-list` box: everything after a summary goes into one anonymous content
  box, so the column's `gap` lands between the summary and that box rather
  than between the rows in it.

  **A row is one line and never two.** The index is read down the numerals,
  and a blurb that wraps pushes the next number a line further from the last,
  so one long entry loosens the whole band around it. `.ix-link` is
  `nowrap` + `ellipsis`, and the way through is `.ix-more` — "See more" at the
  right end, before the like. It is shown by `.ix-link.cut`, which is a class
  an effect in `Index` puts on: whether a line was clipped is a measurement
  (`scrollWidth > clientWidth`) and no selector can ask for it. **Every pass
  clears `cut` off every row before it reads one**, and that is not tidiness:
  the button costs the line about 60px, so measuring while it is on screen asks
  whether the text fits in the space the button left, which a cut row can only
  answer yes to: the button argues for its own existence, and no row ever gives
  it back, not on a widened window and not on the fonts pass below. Read them all
  and then write them all, too: interleaved, that is a layout per row. That
  effect re-measures on `resize` and once more on `document.fonts.ready`,
  because
  Newsreader arrives after the first paint and is wider than the fallback it
  replaces — measuring only on mount marks the wrong rows on a cold load. It
  queries the document rather than a ref, since `Index` returns a fragment
  with nothing to hang one on and `IndexEntry`, the only thing in the app that
  renders an `.ix-link`, is one per entry and would need a ref each.
  `IndexEntry` and `IndexRow` are the row and the number it is filed under,
  split out of `Index` because a band, a numeral, a fold, a line, a popover
  and a like written inline is six levels of nesting in one return. **Below 560 the word goes and the clipped line is the whole
  signal**: 288px is a numeral, a title and a like already, and "See more" is
  55 of them.

  **It opens the line rather than going anywhere.** A second link to `/p/:id`
  would be the same click as the title beside it. It is a
  `<button popovertarget>` over an `[popover]`, and the browser
  owns the layer: the top layer — **which is why this needed no `z-index`, and
  the header's is still the only one in `index.css`** — plus light dismiss,
  Escape and one-open-at-a-time, none of it written here. Same argument as the
  `<details>` folds. A closed popover is `display: none`, so the duplicated
  text is out of the a11y tree until it is opened, and a row that fits has no
  button in there either.

  **What is in it is not the row repeated.** A layer has room the row does
  not, so it is rebuilt: the numeral over the title over the blurb, which is
  the shape every hero in this app has and the one a row cannot take — out
  there the number is the column the page is read down, and one line is all a
  row gets. The numeral keeps the app's treatment (mono, tabular, accent) but
  is not a link: the box is something to read, and the row behind it still has
  both links. **One rule, and where it goes is the point.** The numeral and the
  title are a thing and its name, so they get 4px of air and nothing else —
  small mono accent over a serif title is already two voices. The line falls
  between the title and the blurb, which is where the box really divides: what
  an entry *is*, and what it means. `--line`, the same line a band head draws
  rather than the `--rule-soft` whisper between the rows of a `.panel`, with
  6px above it and 10px below — nearer the title, so it reads as closing the
  numeral-and-title pair rather than as a divider parked midway between two
  halves.

  Each of those three paragraphs owns its own margin, and there is **no
  `.ix-pop p { margin: 0 }`** over them. There was, and it is (0,1,1) against a
  class's (0,1,0), so it beat every margin set on the three and both gaps
  silently did nothing — the same trap `.body p` sets for `.guide` further
  down. A blanket reset plus a class per child is a rule that loses to itself.

  Placement is the one part that is not free: a top-layer box's containing
  block is the viewport, so it takes anchor positioning to sit against the row
  — and `popovertarget` makes the button the *implicit* anchor, so there is no
  `anchor-name` to mint per row. `position-area: block-end span-inline-start`
  hangs it leftwards off the button's own edge with `flip-block` for a row near
  the foot of the window, all behind `@supports (position-area: block-end)`;
  without it the UA centres the box, which is the same words in a worse place.
  **No tail on the bubble**: it cannot follow the flip, and one pointing at
  nothing is worse than none. `Feed` is
  `sort=recent` off `/api/posts` — `updated_at DESC`, so a rewrite brings an old
  entry back up. It is labelled `Recent` in the header and the component is
  still `Feed`. `?view=feed` always uses chronological order. The eye icon
  shows cumulative views on each row and on `PostPage`. Only the back
  office offers **Most viewed** in the All content order selector.
- `usePageViews` in `App.tsx` reports the initial pathname and subsequent
  path changes once each. It omits query strings and fragments and sends
  only the referring hostname. `PostPage` uses the larger of the fetched
  count and the matching `X-Entry-Views` response so either request can
  finish first. `components/Views.tsx` formats the count in the UI locale.
- Keep Operations navigation and tab links in `admin/operations.ts`. A section
  is in `tabs` only when its views show different things; another order of the
  same rows is a `Sort by` select, as on Monitoring.
  `Audience.tsx` offers 7, 14 and 30 UTC days. The period selector uses
  the shared `.btn` styling inside `.web-period` in `admin/audience.css`.
  Analytics ranks the selected period independently of entry totals.
  See [the operator guide](../README.md#operations) and ADR-0035.
- `useAsync.ts` carries a file-level `oxlint-disable react-hooks/exhaustive-deps`
  because the hook forwards its caller's deps array, which the rule cannot verify
  statically. A second suppression is an
  `eslint-disable-next-line` on the same rule in `src/admin/pages/Log.tsx`, where
  an effect drops a stale `offset` out of the query string and must not rerun
  when the params it writes come back. `uiLocale.tsx` also suppresses
  `react/only-export-components` because the provider and its hook share one
  context. The fourth is a rule rather than a file: `react/set-state-in-effect`
  is off in `.oxlintrc.json`. Clearing a page's state before it fetches --
  `setGot(null)` in every admin list, `setLang` and `setQuery` when the subject
  changes -- is the call `useAsync` argues for in a comment of its own, and the
  rule reads each one of them as a mistake; `useAsync` escapes it only by
  writing the updater form. Keep each suppression tied to its stated reason.
- `useAsync`'s third argument, `keep`, holds the last answer on screen while
  the next loads. Only `Index` and `Feed` pass it: their deps re-filter one
  list. Do not pass it from a page whose deps name a *subject* — `Browse` and
  `PostPage` would then draw the previous number's entries under this one's
  heading. A caller that opts in must label its rows off the rows and never
  off the deps (`shownFormat` in `Home`), because mid-load the two disagree.
- `ScrollTop` in `App` is what puts the reader at the top of a new page, on
  path *and* search, since every param here swaps one list for another. It is
  not decoration: the lists keep their content while the next loads (`keep` in
  `useAsync`), so nothing else resets the scroll, and the two behaviours have
  to move together. `POP` is
  exempt — Back is the reader's own position, and restoring it properly would
  mean storing an offset per history entry. **A hash is exempt
  too, and carries a second effect of its own.** A fragment names a place in
  the page and the top is not it; more than that, the browser cannot reach that
  place unaided — `/guide#mining` arrives as a document whose body is an empty
  `<div id="root">`, so the element is looked for before React draws it, is not
  found, and nothing retries. Measured on `/guide#works`, the reader landed
  1931px past the heading. The fix is a `useLayoutEffect` keyed on the hash,
  which runs after React paints and before the browser does, and which needs no
  `exhaustive-deps` disable to say so — the count of those is still two. It
  cannot exempt `POP` the way the effect above does: a document *opened* at a
  fragment is a `POP`, and that is the case it exists for.

  **`scrollIntoView` lands the target at the very top of the viewport, which
  above 900 is underneath the sticky header.** The answer is not in this
  effect: `html { scroll-padding-top: 104px }` — the bar plus a little air —
  sits in `index.css` in the same media block as the `position: sticky`, so
  the effect never has to know the header exists and the two cannot be changed
  apart. It reaches one other `scrollIntoView`, the format strip's in
  `Home.tsx`, and does nothing to it.

  **It scrolls twice, and the second one is not belt-and-braces.** The two
  faces come from Google with `display=swap`, so a cold visit paints in a
  fallback, scrolls to the right place, and is then pushed off it as every line
  above re-measures in Newsreader — about 310px near the foot of `/guide`,
  most of a section, and invisible in testing because the second visit has the
  fonts cached. So it
  goes again on `document.fonts.ready`. Not *only* then: on a repeat visit the
  fonts are already there and awaiting the promise would paint at the top and
  jump. And only if `scrollY` has not moved since — past that point the reader
  is scrolling and the position is theirs.
- **`ToTop` is the way back from the bottom of a long one** — `/guide` is
  twenty-two headings and an index band runs to a few hundred rows. Fixed in
  the bottom corner of `.wrap`, in the page's own gutter (the same clamp and
  the same `env(safe-area-inset-*)` `.wrap` pads with), and shown once
  `scrollY` passes `innerHeight`: a screenful is the point where the header
  has been gone long enough to be missed, and it means the same thing on a
  phone and on a monitor where a pixel count does not. Hidden with
  `visibility` rather than unmounted, which is what lets it fade on both edges
  *and* what keeps a control nobody can see out of the tab order and out of
  reach of a click — `opacity` alone does neither. The smooth scroll rides on
  the `scrollTo` call, which asks `prefers-reduced-motion` through
  `matchMedia` itself. **Not `html { scroll-behavior: smooth }`**, which would
  have been
  fewer lines and would also have taken the hash effect's `scrollIntoView`
  with it: a fragment load would animate down the page, and the `scrollY`
  guard in there — the one that stands down once the reader starts scrolling —
  would be reading a position mid-flight.
- `PostCard.tsx` must export only components (fast refresh). `entryPath` lives
  in `api.ts` beside the vocabulary it reads, `fmtDate` in `format.ts`; a
  helper that needs the locale's
  words takes `Messages` and lives in `uiLocale.tsx`, which is where
  `revisionBy` is — both `PostForm` and `PostPage` draw the rule that a revision
  authored by "deleted" says so rather than "edited by deleted", so it lives once.
- **The like says what it does in the locale's own words.** `m.common.like`
  takes whether it is on and the count, because the sentence is not the same
  shape in every language — Korean counts with a suffix and English pluralises
  a noun. It was a `locale === 'ko'` ternary in `PostCard.tsx`, which is a
  locale set to keep in step living in the one file that cannot see
  `src/locales/`.
- **Every date is relative.** `fmtDate` is "4 minutes ago", "2 days ago",
  "5 months ago" — the same scale a feed uses, because every date on this wiki
  is a byline in a list, an edit in a history or a remark under an entry, and
  all three are read to answer how fresh a thing is. It is one function and
  eleven call sites in the wiki, used in JSX and localized message functions;
  it returns a string so callers can compose their bylines. The exact timestamp
  is therefore nowhere on screen here, and where it is wanted it is a `title` on the element
  that carries the date, not a second format for lists to choose between — which
  is what the back office does, in `When` in `admin/ui.tsx` and in eight further
  `fmtDate` calls across the panel. Months are 30 days and a year is twelve of
  those, so "12 months ago" cannot happen.
- Markdown renders on `/p/:id` and `/guide`. Every list shows `plain(body)` — the source
  read back as prose, so `**bold**` and `## ` are not punctuation in a preview —
  clamped to three lines in CSS. `plain()` is a handful of regexes and is not a
  parser; it does not need to be, because the entry itself is one click away.

## Four widths, and what changes shape at each

The breakpoints are places something stops fitting, not round numbers:

| px | what changes |
|---|---|
| 1130 | the form and its History rail stop fitting side by side (680+40+340) |
| 900 | the wordmark, search and three pills stop fitting one line |
| 820 | the entry and its Edit history rail stop fitting side by side |
| 560 | a phone: rows fold, the search takes a row, the numeral stops being a column, the format tabs scroll horizontally |

Between them everything is `clamp()` — the page gutter, the section rhythm,
every heading and every numeral — so dragging a window from 1920 to 320 has
four places where the shape changes and none where a size jumps. Before
reaching for a fifth breakpoint, check whether the thing wants a clamp
instead. Two capability queries carry the rest: `(hover: hover)` for the like
count a pointer reveals, `(pointer: coarse)` for the sizes a fingertip needs.

**320 is the floor, and `body` has `min-width: 320px` to say so.** It is the
number WCAG 2.1 1.4.10 names — content must reflow without a sideways scroll
at 320 CSS px — which makes it both the lowest floor worth declaring and the
highest one allowed. It is not a phone measurement: 320 is what a 1280px
desktop becomes at 400% zoom, and that reader is the reason for the rule.
The layout holds at exactly 320 and comes apart below it one piece at a time
— the band count at 280, the form's buttons at 220, the header into three rows
at 200. The format tabs scroll and so have no width they come apart at.
`min-width` collapses the
rest into one behaviour: under 320 nothing reflows further and the page scrolls
sideways whole. **So 320 is the width to test at, and nothing needs to work
under it.**

The tab strip is a scroll port and 1.4.10 is about the *page*: `body` still
never scrolls sideways at 320, and a strip you move along is the shape the
success criterion contemplates rather than the one it forbids. What the
criterion does ask for is that nothing is lost, which is why the strip is
scrolled to the tab you are on rather than left at its start.

What actually changes shape, rather than size:

- **The header.** One row above 900. Below it the three pills lose their
  labels and keep their icons — `.lbl` is folded to no width, not
  `display: none`, so each link keeps its accessible name — as circles the
  exact height of the search box, sized off `--ctl-font` so they grow with
  the box at a coarse pointer; and the search and the pills stay on one row:
  beside the wordmark while there is room, under it below 560, never a row of
  their own under the search, which makes a phone's header three rows tall
  before the first number. In
  The search carries `margin-left: auto` at every width, so once its cap
  bites the slack goes to the wordmark's side and the pills stay flush right.
  **That cap is the only thing about the group that changes at 900** — 190px
  above it (`--search-max`, 212 at a coarse pointer), 460 below — because the
  group and the box are the same flex items on both sides and a `max-width`
  is something a transition can run: the box draws out while the pills fold.
  `.top` is bottom-aligned on both sides as well, so the row does not step up
  the page at the line; `.acts`'s 340px basis is what makes that safe, being
  one more than a 180px box and three coarse icon pills need, so the group is
  never two rows tall on a line it shares with the wordmark.
  `.acts` carries an explicit flex basis in every band, so set `flex`, never
  `width` — an explicit basis beats `width` outright, and `width: 100%` on it
  did nothing at all.

  **And above 900 it sticks.** `position: sticky; top: 0` with an opaque
  `var(--bg)` and then `backdrop-filter: blur(18px) saturate(160%)` on top of
  it behind an `@supports` — that way round, or a browser without the filter
  gets a translucent bar with the page legible through it. The bar spans the
  content column and not the window, which is not half a job: every child of
  `.wrap` is in that column, so the glass is exactly as wide as the things
  that pass under it and there is no edge to see. The whole block lives inside
  `@media (min-width: 901px)`, and that media query is the entire mechanism
  for keeping it off a phone — below 900 the header wraps to two rows, 128px
  of a 667px screen, a fifth of the device given permanently to chrome. Same
  900 the header already wraps at, because it is the same fact:
  this is a bar while it is one line and a block once it is not.

  `html { scroll-padding-top: 104px }` is in that same block and is the other
  half of the rule — see the hash effect above. Keep the two together; a
  sticky bar without it swallows every fragment on `/guide`.

  **The padding stands down while the search box has the focus**
  (`html:has(.search input:focus)`). The box is inside the bar, so it sits in
  the very padding it asks for, and a browser keeps a caret clear of
  scroll-padding: every focus and every keystroke scrolls the page up to
  uncover a box that is sticky and cannot move. Do not drop that rule as
  redundant.

  The header carries the **only `z-index` in `index.css`** (10), because
  `.select` is `position: relative` and the guide's language picker comes
  after the header in source: two positioned boxes at `auto` and the later one
  wins. That is the point of putting it on the one element that has to be over
  everything — do not answer a stacking problem elsewhere with a second one.
- **A `.card` row** is `[number][title and blurb][thumbnail]` until 560, where
  it folds: number and thumbnail keep the top line, the prose takes the width
  under them. It was a 90px column of three-character lines before.
- **A `.panel-row`** puts its title on a line of its own below 560, whole,
  rather than an ellipsis at twelve characters.
- **The format tabs scroll rather than shorten or wrap**, and they are the one
  strip that does. Six full labels are well past 400px of type against the 288
  a 320px screen has. Wrapping made a strip two rows tall, which has stopped
  being a strip; shortening them to `Int. Dec. Mix. Time Cal. Abbr.` fit, and
  cost every tab its name. `.tabs.fmts` is `nowrap` + `overflow-x: auto` with
  **no media query** — overflow is inert until something overflows, so one rule
  does nothing above about 430px and the right thing below it, and a seventh
  format would need no re-measuring. `flex: none` on the children is not optional: a
  nowrap flex row shrinks them by default, which compresses the labels instead
  of overflowing them.

  Where a box can scroll on one axis alone — `@supports
  named-feature(single-axis-scroll-container)` — the strip is `overflow: auto
  clip` and draws its rule as `.tabs` does, a border with the tab hanging a
  pixel over it. Everywhere else `overflow-x: auto` makes the other axis a
  scroller too, so the rule is an inset shadow and nothing hangs out to be
  scrolled. Two drawings of one strip: change the rule in both.

  **The scroll is only half of it.** The tab you are on can start off the end
  of the strip, and five tabs with no underline on any of them is a page that
  looks like it belongs to none of them. `Index` in `Home.tsx` holds a ref on
  the `<nav>` and a **layout** effect that calls `scrollIntoView({ inline:
  'nearest', block: 'nearest' })` on `[aria-current="page"]`. Each half of that
  is load-bearing: `inline: 'nearest'` moves the strip the least that will do,
  so a tab you reached by tapping it does not slide under your finger;
  `block: 'nearest'` keeps it off the *vertical* scroll, where it would fight
  `ScrollTop` in `App` for where the page starts; and a layout effect rather
  than an effect, or the first paint is at `scrollLeft` 0 and the strip visibly
  jumps. Nothing in CSS can ask which tab is current, so this cannot be moved
  into the stylesheet. `scroll-padding-top` reaches this call and does nothing
  to it — it is `block: 'nearest'` and the strip rests at 106, two clear of
  the 104. Worth knowing if either number moves: the strip would twitch down
  by the difference on a tab press.

  **The strip is spaced into its three sections.** `.apart` from `Home.tsx`
  wherever `sectionOf(f)` differs from the tab before it, drawn by `index.css`
  as `margin-left: 12px` and a 1px `::before` hairline. Four of these tabs
  read digits as a number, one reads a day of the year and one reads letters —
  `UFO`, `CSI`, `NASA` — which is the division in `FORMATS` that decides how a
  value is read, sorted and addressed, and six evenly spaced tabs say there is
  no such division. Two of these dividers are what makes three groups read as
  three. The class is computed from the sections and **not** from a position,
  so reordering `FORMATS` moves the tabs and leaves the gaps where they
  belong. A divider and not an auto margin, which is what this was first: the
  margin pushed Abbreviation to the far end of a wide row, where it read as an
  unrelated action rather than as the next tab along. A fixed gap keeps all
  six in one group and travels with the strip when the strip scrolls, which is
  the case an auto margin cannot answer — free space is the one thing a narrow
  screen has none of.

  The scrollbar is hidden (`scrollbar-width: none` and the `-webkit`
  pseudo-element) and the tab half-cut at the edge is the cue in its place —
  the affordance every native tab strip uses, and there is no pointer at these
  widths to want the bar. `overscroll-behavior-x: contain` because iOS reads a
  swipe past the end of a horizontal scroller as Back, and flicking through
  six tabs must not leave the page.

  **The language tabs on `/p/:id` share `.tabs` and deliberately do not get
  this.** They are `.tabs langs`, they wrap, and they should: they are
  user-supplied with no bound on how many an entry collects, so a strip of them
  is a list to read rather than a row to move along, and wrapped, all of it is
  on screen. Scope anything you add here to `.fmts` or you will change both.
- **`.spacer`** becomes a line break below 560 (`flex: 1 0 100%`), so the
  destructive button — Remove this language — is never beside Save, and the
  credits toggle and Edit take a line of their own rather than sitting beside
  the tags under a thumb.
- **The footer** is a wrapping row rather than a stack: the two paragraphs
  side by side and the links on a line of their own (`flex-basis: 100%` on the
  last, because a row of four links is not a third sentence). The 68ch cap
  stays on the paragraphs and must never go on `.foot`, where it takes the
  `border-top` with it and leaves a rule ending halfway across the page, which
  reads as one more separator in a list rather than as the page stopping. What
  the row fixes is the empty half of the band beside a capped paragraph.
  `flex: 1 1 380px` is the whole breakpoint and it is a measure and
  not a width: two columns hold until one would be under about 55 characters,
  which lands near 860 — **not one of the four widths above, and it does not
  need to be.** This is what the paragraph before this list means by reaching
  for a clamp, or here a basis, before a fifth media query.
- **The rails** stop being rails and become the end of the page — and the
  Edit history stops being a `min(40dvh, 320px)` scroll port inside a scrolling
  page. That cap lives on `.side .revs`, not `.revs`: the same list is the recovery view
  in `PostPage`, where it is the page and holds the only Restore there is.

Mobile browsers, specifically: every box you type in is 16px on a coarse
pointer, because under that iOS Safari zooms the page in on focus and leaves it
zoomed, so a tap on a smaller search box hands back a wiki that scrolls
sideways. `dvh` rather than `vh` wherever a height is capped, since a phone's
toolbars make `vh` a promise it does not keep. `index.html` asks for
`viewport-fit=cover` and `.wrap` maxes its gutter against
`env(safe-area-inset-*)`, which is what keeps a line of text out from under the
notch in landscape; `maximum-scale` and `user-scalable=no` are not there and
must not be — pinch to zoom is how a reader reads a 10px byline.

A markdown table gets a scrolling wrapper from `components={MD}` in
`PostPage`, not `display: block` on the `<table>`. The old CSS did keep the
page still, but a table that is not a table box can stop being announced as
rows and columns, and six columns of data whose headers no longer attach is a
worse answer than a scrollbar.

Deliberately not done, so nobody re-derives them:

- **No hamburger, drawer or bottom bar.** The whole navigation is a search box
  and three pills; on a phone they are two rows that need no state, no focus
  trap and no scrim. A drawer for three links is more machinery than links.
- **No sticky header below 900.** It is two rows tall there and three on the
  narrowest phone, and this is a page you scroll a long index down. Above 900
  it is one 92px row and it does stick — the rule, its `@supports` and its
  `scroll-padding-top` are in the header bullet above, and the reason it is
  written as a `min-width` query rather than a `max-width` one is that the
  sticky behaviour is the exception and the phone is the default.
- **The container stays 1160px on a 1920 screen.** An index of numbers is a
  book index and a 1800px title row is unreadable. What a wide screen buys goes
  into the rails instead — `.detail-layout`'s is `clamp(200px, 22vw, 280px)`.
  `/guide` is the one page that spends the whole 1160 on prose, which is past
  the measure a paragraph wants; it is a page of tables as much as of sentences
  and was asked for that way. If it is ever pulled back, the number to reach
  for is a `max-width` on `.guide`, not a narrower `.wrap`.

## Every control has a name

A `<label>` in `.field` carries `htmlFor` and its control carries the
matching `id` from `useId` — not one of them wrapped its control, so before
this ten of the eleven fields on the form reached a screen reader as an
unnamed edit box. A caption that sits over a *group* rather than a control —
the category chips, and the Languages, Related entries and History panels —
is a `<span className="field-label">` inside a `role="group"` with
`aria-labelledby`, because a `<label>` there names nothing and is invalid.
`.field-label` and `.field label` are the same type; use the one that is
true.

A label and its hint need `{' '}` between them. JSX drops the newline, and
the accessible name comes out as "Titlewhat the number refers to". The space
is a whitespace-only flex item, so it is not rendered and costs nothing.

The hint is 10.5px/400 under a 10.5px/600 label; a hint larger than its label
reads as one string with it. The separation is weight: `--muted`
and `--fainter` are pinned by contrast and are not free to spend here.

Where a control is a toggle it says so — `aria-pressed` on the likes and the
category chips, `aria-current` on the format tabs, the language tabs and the
Recent pill.

**The header's search box is a `combobox` and its suggestions are a
`listbox`.** The arrow keys move a selection through them, and the roles are
what let anything but a sighted reader know: without them a screen reader
announces a text box, and the list opening, the option Down lands on and the
one it leaves are all silent. `aria-activedescendant` is the piece that does
it, because it moves the reader's cursor while the focus stays in the box
being typed into. The listbox holds options and nothing else — "see all
results" is a button *beside* it, since it is not one of the entries the
arrow keys walk. The suggestions close when the query falls under two
characters or the answer is empty, when the focus leaves the search box, and
when a search is committed.

**Closing is `focusout` on the wrapper, not `blur` on the input**, and that is
the part with a trap in it. A click on a suggestion blurs the box *before* the
click lands, so a handler on the input alone closes the list out from under
the pointer and the click hits nothing. `focusout` bubbles, so one handler on
`.search-wrap` covers the box, the options and the button; `relatedTarget`
says where the focus went, and anything inside the wrapper is still part of
searching. Null is the page losing focus altogether, which is a leave.

Committing a search closes it too, in `openSearch` rather than on the
navigation: the focus never leaves the box when Enter is pressed, so there is
no blur to hang it on, and the five-row version of a page hanging over that
page is the question asked twice. Typing reopens it, because after Enter the
box still holds the query that was committed and `onFocus` will not fire
again. Every `Loading…` is a `role="status"` and every error a
`role="alert"`, which is what the three pages that blank their list on
navigation depend on.

## The reader's language

`contentLanguage` in `api.ts` stores the entry-text preference in
`localStorage` under `namba.contentLang`, falling back to the legacy
`namba.lang` key. It defaults to `''`, shown as "As written". `App` holds it in
state and passes it to `Home`, `Browse` and `PostPage`. The list pages refetch
when it changes; `PostPage` selects the translation locally and resets its
selection when the preference or post id changes. Reading `localStorage` in
each page would not notice the footer control. It is not a search param — it
is a standing preference, and every internal `Link` would have to carry it or drop it.

An entry with no translation in that language keeps its own title. Nothing
marks the difference in a list, so a mixed-language index is expected.

The footer picker is always visible. "As written" is always an option,
`/api/languages` supplies the available translations, and a saved choice absent
from the response remains selectable with a zero count. The interface picker
beside it is independent: it changes Namba's controls and dates.

The language tabs on `/p/:id` are absent until the entry has a translation. One tab is a rule drawn across the top of the page
to say the entry is written in the language you are already reading, and on
most of the wiki it would be the first thing above the number.

The form's two language fields — `Written in` and the one in the Languages
panel — are `<select>`s over `LANGS` in `PostForm.tsx`, and typing is not an
option. Free text gets one language written three ways ("Korean", "한국어",
"korean"), which reads as three languages and filters as three. Unlike a tag,
nobody is coining a language, so a list is not a claim about what people may
mean. They are endonyms — the name a language calls itself is the one a reader
of it recognises — each shown with its ISO 639-1 code, `한국어 (ko)`, because an
endonym only recognises the reader back: `ไทย` and `العربية` say nothing to
everyone else and `(th)` and `(ar)` do. `LANG_CODE` is the list itself rather
than a table of codes beside one, so adding a language is still one line. The
code is **display only** — `lang` is stored as the name, `/api/languages`
counts the names, and `langLabel()` falls back to the bare name for a language
`langsWith()` kept but the map has never heard of.

`Written in` has no empty choice: `LANGS[0]` — English, because the wiki is
English-first — is what a new entry starts on and what an entry with nothing
recorded picks up the next time it is saved. An empty default records no
language on most entries, and the credits line under them falls back to a
placeholder.

The Languages panel's first row says `Original (English)` off the **field
above it**, not off the saved `post.lang` — the select is what the entry will
be written in the moment it saves, and a row still reading plain `Original`
disagrees with it on screen. That live value also drops out of the Add-a-
language menu along with every language already on the list: `UNIQUE(post_id,
lang)` turns a second write in the same language into an edit of the version
already there, so an Add that offered it would quietly overwrite one, and a
translation into the entry's own language is the entry twice. Rewriting keeps
its own language on the menu, or the select would show nothing.

`LANGS` is **not** mirrored anywhere: the backend still takes any 40-character
string, and `/api/languages` still reports what the wiki actually says rather
than this list. Adding a language is one line here and no migration. Taking one
out is safe too — `langsWith()` keeps an entry's existing language on the menu
so the form cannot drop it on the next save.

**Calendar replaces that field outright.** A date is two numbers with a fixed
range each and one stored spelling, so there is nothing to type and nothing to
filter: two real `<select>`s, the day list following the month so February
offers 29, and the day clamped when the month shrinks under it —
`monthDayValue()` in `format.ts` is where that happens, and it is the same
function the payload's value comes out of, so what is on screen is what is
stored. The pair is *derived* from `value` every render with today as the
fallback, rather than kept as a third piece of state in step with it. Only on
a create: the value field is `readOnly` on an edit, which is what makes the
selects a create-only branch. The examples in the hint go through
`showValue()` with the format, so they read "December 25 · April 1 ·
February 29" in the reader's own language.

**Calendar is also the one format with a role radio group**: ordinary date,
`On this day`, or `In Memoriam`. The radio group makes the two dated folds
mutually exclusive and gives an editor a way back to an ordinary date. It is *hidden*
rather than cleared when the format moves off Calendar — `grouped` stops
meaning anything on a value with no separators to show, while this goes on
meaning what it meant, and a mis-click on Format and back must not quietly drop
it. What is gated on the format is the **payload**: the flag and the year go to
the API only while Format is Calendar, because what the reader cannot see they
cannot mean, and an Integer entry left on In Memoriam three clicks earlier
is a row in a fold nobody asked for. And its hint is a **rule** rather than a
preview, so it takes the form's own hint colour rather than the accent the
grouped preview wears, and its words sit in one flex item with the label so a
sentence wraps like one. Each dated choice states its own rule beside its
radio: a historical event that happened on the date, and only the date a
deceased person died.

**Picking either dated fold attaches a required `Year` control to Date, and
returning to ordinary clears it** — a year with no event beside it is a year of nothing. It is an
`<input type="number">`, the one control on this form whose range the browser
can enforce, with a `max` that mirrors the API: this year if the day
has already come round, last year if it has not, off `dateValue <=
todayMonthDay()`. That is a convenience and not the rule — the 422 is what
settles it, because a browser is not a trust boundary. It reads the reader's
own clock while the API's is UTC plus fourteen hours, the latest date it is
anywhere, so nothing this `max` allows is ever refused. It sits under the
Date label beside the month and day controls, because it is the third part of a
dated entry's date rather than a separate annotation to fill later. On a narrow row
the three controls wrap rather than squeeze.

The year is drawn off one `.yr` class in three places — leading an index row's
line, leading a card's heading, beside the mark in the entry's meta row — and
as plain digits in every locale, since a year is not grouped. It goes *inside*
`.ix-link`: the row is one click and one ellipsis, and a year outside it would
be a second flex item the clipping has to reason about. In the two dated
folds one day's entries are listed oldest year first, and an entry whose date
and year match the line above it leaves the phrase blank (`.yr.same`) and
keeps the column, so one day's entries read as a group under one date. Blank
is `opacity: 0`, so the date is still in the link's accessible name. The
first entry under a "more" summary says its date again.

**The two placeholders follow the format as well**, because an entry about
`POV` is not titled after a book about 42 and one about April Fools is not
either: `titlePlaceholder` and `detailsPlaceholder` take the section and each
locale answers with three — the Hitchhiker's Guide, POV, April Fools' Day.
They are examples of what to write in that box, so a number's example over an
abbreviation's field is the field explaining itself with the wrong thing. Each
one is also an example of the *value* beside it: `POV` and April 1 both lead
the hint under their field, so the three boxes read as one entry rather than
as three unrelated ones. `detailsHint` says "this value" rather than "this
number" for the same reason; four of the seven locales had already written it
that way.

**Auto-detect is five of the six, and the menu is drawn to say so.**
Calendar is last and sits under an `<hr>` — a real one, which a `<select>`
takes natively; a browser that will not draw it drops the line and leaves the
menu — because `parse_number` cannot return that format: `12-25` is as much a
ratio as a day, so a date is only ever reached by picking it. So do not put
`CALENDAR` back into the `FORMATS.map` above it. The index's tab strip is
*not* reordered to match, because there the order is the order the sections
come in.

**On `/p/:id/edit` the menu offers only what Save would take, because a
section is an address and the open form does not move an entry to a new one.**
Two rules, both off `post` — the entry as loaded — and never off the `format`
state, which would lock the menu on the way past a pick. An entry already at
`/a/` or `/c/` gets the whole select `disabled`: its format is fixed the same
way its value is. An entry at `/n/` keeps the select and loses one line,
Abbreviation, dropped rather than greyed, since a line that can never be
picked is a menu explaining itself. Calendar below the `<hr>` stays for it,
and that asymmetry is the rule: `parse_number` never returns `CALENDAR`, so
picking it is all an entry written before somebody noticed it was a date has,
while `UFO` the parser already guesses. `edit_post` refuses the rest with a
422 — this is only so the menu does not offer it.

Nothing extra is said under the disabled one. The field above already reads
Date or Abbreviation and "fixed — another date is another entry", and a
greyed control repeating the format beside that is the same sentence twice.

**Auto-detect is still on the edit menu, and on a `MIXED` value that looks
like a word it is a 422.** The form sends the stored value with every save, so
Auto-detect re-derives: a `MIXED` `Ufo` comes back `ABBR`, which is the move
the server just refused. Left there because it is the honest control for the
other case — undoing an explicit `TIME` on `09:41` re-derives to `TIME` and
saves — and because the alternative is `parse_number` reimplemented over here
to predict the answer. It fails loudly now, which is the part that changed:
before the section rule the same click moved the entry to `/n/` and said
nothing.

The Format select reshapes the field beside it, down to that field's own label
— with Abbreviation picked, "Number" is the wrong word for the box you are
typing `UFO` into, so the label reads Abbreviation and the filter keeps Latin
letters, digits and `.&/;-`. Case is kept as typed — `SaaS` is spelled `SaaS` —
and the API is what keeps `ufo` and `UFO` on one page, by adopting the spelling
already stored for the word. That filter is a copy of `is_abbr` in
`numfmt.py`, which **refuses** anything else with a 422. It is
not in the root `CLAUDE.md`'s hand-synced table for the same reason a tag's
shape is not: the API is the one that decides and says so out loud. Keeping the
filter in step only spares the reader a rejection they can see coming.

Integer and Decimal have a filter of their own and an API rule behind it too:
`resolve_format` refuses a value `float()` cannot read as a finite number, so
`9 3/4` filed as Integer is a 422 rather than an entry with no sort key. The
filter is `cleanNumberInput`, and it deliberately does **not** rewrite what is
already in the box when the format changes — picking Integer by mistake with
`11/22/63` in there must not silently make it `112263`. So the two do
different jobs: the filter keeps you from typing the wrong thing, and the 422
catches the value that was already there. Do not "finish" the pair by
rewriting on the format change.

They also offer the separator checkbox — from the fourth
digit, because there is no thousand in `100` and a box that ticks with nothing
on the page changing reads as broken rather than as inapplicable. It asks
`canGroupValue(canonical.value)`, which checks that a plain number has at
least four digits before the decimal point; `3.14159` has nothing to group.
The tick survives a value dropping back under four digits — `grouped` is
display only, so nothing shows until the digit comes back.

The checkbox sits under the Number
field, where it stays out of the top row: a third column that comes and goes
with the format re-measures Number and Format underneath the choice, and the
preview it carries belongs under the number it rewrites. The two controls in
that row are given one height in `index.css` rather than each taking its own:
24px of number against 15.5px of select is a pair that sits crooked. Mixed and Time are
plain text with no checkbox, and Abbreviation and Calendar are the third and
fourth with none — there is no thousand in `UFO` or in `12-25` — and
Auto-detect constrains nothing because nothing
has been decided yet. Filtering happens as you type and **never** rewrites what
is already in the field — picking Integer by mistake with `11/22/63` in there
must not turn it into `112263`.

On an **edit** the value field is `readOnly` and its hint says so. An entry is
one meaning of one value and `/n/:value` is a query on that column, so
retyping it there would not correct the entry — it would move it to a page
about a different number and leave the old one short a meaning. Which is why
correcting one is an operator's job and lives in the back office instead: the
same edit, refused to anonymity and allowed to a name that carries a snapshot
and an audit row. Format and the
separator checkbox stay editable either way: they change how the same
characters are read, not which value the entry is about — though changing an
entry to Abbreviation does move it to `/a/` and adopt the word's stored
spelling if one exists, which is the format deciding the spelling and the
address, not the field being retyped. `readOnly` and not `disabled` —
the number is the first thing you check before editing the rest, and `disabled`
takes it out of the tab order and announces it as unavailable.

`showValue(value, grouped)` is display only — **never build a link from it.**
`entryPath()` takes the raw value, and `/n/1,000` is a different page from
`/n/1000`. Index rows use the API's all-entries-agree flag. The `/n/:value`
hero applies the same rule in `Browse.tsx` with `posts.data.every((p) => p.grouped)`;
everywhere a single post is shown, its own flag wins.

## Values are not URL-safe

`11/22/63`, `9¾`, `80/20` are all valid values. Always build a value's link with
`entryPath()` from `api.ts` (it does `encodeURIComponent`), and always pass the
value to the API as a **query param**, never a path segment — `%2F` in a path
gets normalised by the ASGI layer before routing.

`entryPath()` takes the format as well as the value, because the format is what
decides the address: `/a/UFO` for an abbreviation, `/c/12-25` for a date,
`/n/42` for a number. It asks `sectionOf()`, which is the twin of
`section_of()` in `store.py` and the one place either app turns a format into
a section. Take the format off the row you are drawing — a poster may file
`UFO` or `12-25` as Mixed on purpose, and that entry is at `/n/`. It is the twin of `value_path()` in `Namba-backend/seo.py`, which
writes the same link into every canonical and breadcrumb.

Client-side routing decodes the segment correctly, which is why `/n/:value`
works but `/api/numbers/{value}` would not.

## Routes

`Browse.tsx` serves five of them — `/n/:value`, `/a/:value`, `/c/:value`,
`/t/:tag`, `/search` — because they differ only in which filter reaches
`api.posts()`. `/c/:value` goes through `CalendarPage` in `App.tsx` first,
which is four lines and belongs there rather than in `Browse`: a day of the
year is a closed set of 366, so `/c/99-99` is not an empty date page, it is
not a page, and the answer it gets is the `*` route's own `NotFound`. The
other two value sections are open sets and keep their empty state — nobody
has written about `999999` *yet*. Without it the empty page offered "Give it
a meaning", and the link carried a value the form cannot read, so the entry
was filed under today's date instead. `index_html` in `seo.py` draws the same
line with `date_key`, so the `<head>` and the page agree. Add a sixth list view by extending its `mode`, not by copying
the file. `ABOUT_VALUE` in there is the three modes that are about one value:
which section reads the page, and which format the Add pill preselects so a
reader who follows it lands back in the section they came from. Off the mode
and not off the rows, because an empty page is where that pill has to be
right — and `/n/` holds four formats, so it preselects none.

`/guide` is the odd one and the only page here that is prose rather than a
query — `Guide.tsx`, no fetch, no state. It is where the one rule
this app cannot enforce is written down: `3` is a valid value whether it is
the Trinity or the third GTA, so nothing in `numfmt.py` or in a Pydantic model
can tell an entry from a serial number, and the only place the difference can
be said is to the person about to type one. Two links reach it — the footer and
`PostForm`'s intro — and there is no third. **Not the header**: the navigation
is a search box and three pills, and a fourth is the 900px row's fifth
breakpoint.

**The guide has three `<hr>` separators: test/rules, rules/reference and
reference/summary.** Above the second is what somebody about to type a value
reads — the four words the rest of it leans on, one test, four rules, four things that are never entries, and
what happens when an entry breaks one. The definitions come first because
*entry* and *number page* are not the same thing here and everything under them
depends on the difference: `/n/42` is not an entry, it is every entry filed
under 42.
Below it the same questions are asked one subject at a time, as eight tables
of *An entry* against *Not an entry*, which is the half an operator reads
rather than the half a poster does. **A table can leave.** There is no
"Statistics and records" table because a record crossing over into a meaning is
already answered by the first rule and by the works, science and people
tables, and what is left is figures that are not entries — the general case,
not a subject. A section going is the rules moving, so it takes `version` with
it and it has to leave `OUTLINE` and every language file in one commit, which
is what the outline is for. **Every heading carries an `id` for that**:
`/guide#mining` is a link that goes in a delete request, and the `ScrollTop`
hash effect exists because of these.

**A term is not translated word by word, it is chosen per language.** Entry is
`엔트리` in the Korean guide and not `항목`, because that is the word this
product uses; `번역` decisions like it belong to the language file and nowhere
else. **Renaming one is not a find-and-replace**: Korean particles agree with
the final consonant of the word before them, so swapping `항목` (which ends in
one) for `엔트리` (which does not) turns every `항목이` into `엔트리이` and
every `항목은` into `엔트리은`, and no build step can see it. If a term changes,
grep the new word with its
next character and read the list.

**The two Calendar folds keep their English names in all seven locales, and
that is a decision rather than a gap.** `On this day` and `In Memoriam` name
the folds the way a masthead names a paper — one spelling each, so a fold is
the same thing to every reader and on every page it is drawn. Everything
around them is still chosen per language: the group's caption, the ordinary
choice, and the rule under each radio. This is the one place that says so,
because an English label over localized rows is exactly what a missing
translation looks like — the pair has already been reported as one once.

**Section headings are noun phrases — "3. Number mining", not "One work is not
a quarry" — and that is the citation design, not a house style.** The point of
the ids is that a delete request links to a rule; "see §Number mining" reads
and "see §One work is not a quarry" does not. Anything added here is named the
way a reference work names a section, in both languages.

**The words are in `src/guide/`, not in the component, and the shape is in
`outline.ts`, not in either language file.** `OUTLINE` is the document's
sections in the order they read; a language file is a `Record<SectionId,
Section>` of words for them. That is what makes a translation the same document
rather than another one — it cannot reorder a section, drop one or invent one,
and **a language missing a section does not compile**, which is the check
instead of a test this app has no runner for. It is also why the ids are stable
across languages: `/guide?lang=ko#mining` is the rule `/guide#mining` is, so an
operator can quote it to a poster in either.

`GUIDES` in `src/guide/index.ts` is every translation, keyed by the same
endonym `LANG_CODE` uses — which is why `LANG_CODE` and `langLabel` moved from
`PostForm.tsx` into `api.ts`. **This is separate from the footer's content
picker and from `/api/languages`**, which counts what readers translated *entries* into and is
empty on a fresh wiki; this is what the project translated *this document*
into, and the two sets are different. Adding a language is a file and a line in
`GUIDES`.

English is `BASE_LANG` and the one the others are measured against. A rule
changes there first and `version` goes up, so a translation can be left behind
— which is the live hazard of a policy page in two languages, and is therefore
**said on the page**, in that language, above the lede. `stale` is a required
field for exactly that reason: a new translation cannot ship without the
sentence that admits it may be out of date.

The version's date is the **only absolute date in this app**. `fmtDate` is
right everywhere else because every other date here is a byline or an edit,
read to answer how fresh a thing is; a version is read to answer *which* rules,
and "changed 5 months ago" cannot answer that. It is not somebody forgetting
`fmtDate`.

`?lang=ko`, not state and not `contentLanguage`: a rule an operator is quoting has
to travel. The picker navigates with `useNavigate` rather than
`setSearchParams` because a partial path defaults every field it does not name
— `setSearchParams` drops the fragment, and switching language while parked on
`#mining` has to keep you on `#mining`.

**This page takes the container's whole width**, unlike the form beside it in
the stylesheet — it is wider than a reading measure wants, and that is the
call: the eight two-column tables are what the width is for, and at 680px they
sat narrow with half the screen empty. `.wrap`'s 1160 still caps it, so the
1160 rule below is untouched.

The tables take it with the prose (`width: 100%`, `table-layout: fixed`),
**scoped to `.guide`** — eight content-sized tables down a full-width page
came out at eight different widths and read as eight accidents, while a table
in an *entry* is a stranger's and stays sized by what is in it. They wrap in `.tbl`
all the same — the same scroll port `PostPage` hands `react-markdown`, and the
wrapper rather than the `<table>` for the reason `index.css` gives beside it.
Measured at 320px they need it in no case and have it in every one, which is
the right way round for a page anybody can add a row to.

Prose is markdown rendered by `react-markdown` with `remarkGfm` **and not
`remarkBreaks`** — the one difference from an entry body's dialect. That plugin
is there because a reader types into a textarea and expects Enter to break a
line; these are files in the repository, where a wrapped source line is a
wrapped source line.

**Everything `.guide` adds is scoped to `.guide`, and that is specificity
rather than tidiness.** `.body` is a stylesheet written for a stranger's
markdown and it is thorough — `.body p` sets `margin: 0 0 1em` at (0,1,1) and
`.body > :first-child` zeroes a top margin at (0,2,0). A bare `.guide-meta` at
(0,1,0) lost its bottom margin to the first and got 1em of 10px mono instead of
the 4 it asked for; a bare `.guide-meta + h1` tied with `.guide h1` and lost on
source order, since the `.guide` rules were inserted above it. Neither failed
loudly. **Write two classes here, or measure what you got.** The space above
the page is a `padding` on `.guide` for the same reason — a margin on the first
child inside it is the one thing `.body` is guaranteed to erase.

`.body` is the class `/p/:id`'s markdown renders into and carries the whole
prose rhythm; `.guide` rides on `.form`'s rule for the `h1`. Its own rules are
few: the
standfirst (a class, not `:first-of-type`, since the version row became the
first `<p>`) and `.guide-meta`. The table-cell paragraph reset,
`.body td > p { margin: 0 }`, belongs to the shared body rules and also applies
to entry markdown: react-markdown renders cells as paragraphs, and `.body p`'s
bottom margin pushed every table open.

The version row sits on the line above the `h1` and is pushed to the far edge:
the title anchors the left, what is true *about* the document answers on the
right, and the picker's edge lands on the text column's. Spacing is the page's
`clamp(20px, 3vw, 26px)` above — the gap every other page opens on, measured
against `/new` — and 12px below. Still nearer the title than the rule, so the
row belongs to the title's band and not the header's, but not the 4px a kicker
sitting over its own subject would take: across the page from the title, a
capsule that close reads as resting on the `h1` rather than beside it.

And it is **deliberately absent from the `:is()` no-select list**
that every other sentence the app says about itself is in — that rule is there
so a drag across an entry does not come away with band labels sitting on top
of it, this page has no entry on it to contaminate, and a page of rules is the
one thing in this app somebody has a reason to quote at somebody else. Do not
"finish" the list by adding it.

`/n/`, `/a/` and `/c/` are three sections over one column and the mode is what
picks between them: it sends `section` to the API, which reads `/a/` up to case
so that `/a/ufo` still lands on `UFO`, shows the entries' stored spelling in the
hero rather than the link's. The hero says the value and its format and no
sentence about either: how many entries explain it is the list underneath.
`m.common.subject` takes the section, so a Calendar band counts dates. An entry has exactly one address — an abbreviation never answers
at `/n/`, and neither does a date — and `section_where()` in `store.py` is the
single condition that says so.

All five heroes are one shape: a `.kicker` of metadata over an `<h1>` that is
the subject and nothing else. On `/n/:value`, `/a/:value` and `/c/:value` the
kicker is the format alone; on the other two it is the kind of page and the
count. A date's `<h1>` is the localized reading — "25 December", "12월 25일" —
off `showValue()` and the row's own format, while the address stays `/c/12-25`. The count
waits for `posts.data` because "0 entries" before the fetch lands is a result
rather than a wait. `/t/:tag` passes its tag to `PostCard` as `except`, so a
row does not carry a chip linking to the page it is already on — what is left
is the tag that is news, on the entries that have two.

A link inside `.empty` is the only thing to do next on that page, so it is
drawn as a link. Do not let one inherit `--muted` off the paragraph.

`/heatmap` (`pages/Heatmap.tsx`, linked from the footer beside Contributors)
draws three of the index's tabs as tables of counts. They are the three that
band: Integer, Calendar and Abbreviation, picked with `?format=` the way the
index picks a tab. The shade is a cell's share of the fullest cell. The page
reads `api.numbers({ format })` and nothing else, so it needs no route of its
own on the API. Like every route but `/guide`, it is `noindex`.

- **Integer.** A row per power of ten from 10⁰ to 10³ and a column per leading
  digit. The 10000+ band is left off because there are too few entries in it
  to shade. A range cell, whether it covers ten, a hundred or a thousand,
  opens `?from=300&span=100`: a list of every number filed in that range with
  its entries' titles. There is no table one level down, because it would be
  the same list drawn as squares, most of them empty. A 10⁰ cell is one
  number and goes straight to its `/n/` page, under its plain spelling when
  `-5` or `05` shares the cell. A range page links back to the table, and the
  Integer tab stays marked on it.
- **Calendar.** A row per month and a column per day. A day the month does
  not have is a blank cell, not a zero. A day with entries goes to its `/c/`
  page, and an empty one opens the form with that date filled in
  (`/new?value=01-02&format=CALENDAR`), since every valid date is a page
  somebody can be the first to write on. Below a 24px cell the table stops
  shrinking and scrolls sideways.
- **Abbreviation.** A cell per first character, one for each letter and each
  digit, which is the character `bucket_of` reads a band off. The page draws
  two tables on one shading scale. The letters sit in two rows of thirteen,
  and the digits sit below them in one row of ten at the same cell size. Each
  cell names its own character, because the rows share no column head.
  A cell that holds one word goes to its `/a/` page. A cell with several
  words has no page of its own, so it goes to its band on the index.

The tables are built in `src/heatmap.ts`, which has no JSX so that
`heatmap.test.ts` can load it; `Heatmap.tsx` only draws them.

`/random` is a route, so it is linkable and has somewhere to render its wait
and its failure. It replaces rather than pushes — pushing puts `/random` in the
history, and Back from the entry rolls again. The header's Random link still
points at it, but a plain click rolls in place and navigates straight to
`/p/:id`, so the page on screen stays until the entry is known rather than
blanking once for `/random` and again for the entry; a modified click, a new
tab or a failed roll falls through to the route. A `.wait` loading line is
drawn only after 300ms, so a fast load shows no "Loading…" at all.
It rides on `sort=random` in `list_posts`, which is guarded by a test: an
unknown `sort` falls back to `p.id` instead of 422ing, so a typo either side of
the wire is a Random button that works and always lands on the same entry.

Edit history lives in the right-hand `<aside className="side">` of `PostPage`,
not on a route of its own; there is no `/p/:id/history`. It is a read-only
timeline — restoring happens in the History rail of `PostForm`, which is the
same side of the page so that Edit does not move it.

Comments are under it, in the same rail: how the entry got here, then what
people make of it. **Both sections are a `<details>`; comments arrive open and
the edit history arrives shut**, because one is the page continuing and the
other is a record you go looking for — the history's summary carries the edit
count, so shut is still an answer. Neither remembers which way you left it, the
same as the credits toggle: press it and it is closed for as long as you want it
closed. The `<summary>` wears `.ix-fold`, which is where
its caret, its hidden marker and its 24px hit box come from; the
`<h2 className="section">` stays a heading *inside* it, so it is still in the outline and still announced as one.
Nesting a fold in a fold is deliberate: the section, then the rest of the
comments inside it.

Each summary carries a count in a `.n` beside its heading — "Edit history 2",
"Comments 3" — and only when there is one to carry: a section with nothing in it
says so in the line underneath, and a `0` before the fetch lands is an answer
where a wait belongs. **The figure alone, unlike a band on the index**, which
says "12 entries" under a heading of "Under 100": here the heading is the noun
already, and "Comments 8 comments" is the word twice in a row. It counts the
rows *below it*, which `REVISIONS_SHOWN` caps at 50 — a true total would have to
come off the API, and nothing needs one yet. The `.n` needs no font or rule of
its own: it inherits `.ix-fold`'s, and the 7px between it and the heading is
that flex row's `gap`. What it does need is the `{' '}` before it, or the
summary is announced as "Edit history2".

The two sections are divided by a rule (`.side > details + details`), not by
space alone: folded shut, Edit history is one line, and two headings 20px apart
is the gap a heading keeps from its own list everywhere else on this page.

Five, then a `<details>` fold whose summary is the rest's count — the same disclosure the index uses for a number with more entries than a
screen, so the browser owns the collapse and there is no open state anywhere.
The body is plain text on `white-space: pre-wrap` and not markdown: a remark is
a remark, and React escapes it, so there is nothing here to sanitise. `api.comment()`
answers with the whole list, which is why nothing refetches and there is no bump
dep — what came back *is* the state.

**The rail is a scroll port now, and that is what makes the form in it
reachable.** A `position: sticky` box taller than the viewport pins its top and
leaves its bottom out of reach, and the bottom is the box you type in — so the
cap moved out one level, from `.side .revs` to `.side`. The list keeps a cap of
its own, lowered to `min(40dvh, 320px)`: fifty revisions are 2700px of rail to
scroll past before reaching the comment box, and an entry that has been fought
over is exactly the one with something to discuss. Below 820 both caps lift and
the page is the scroller again.

## Read routes read, the edit route writes

`/p/:id` has exactly one control that changes the entry: `Edit`, at the far end
of the meta row, paired with the credits toggle by a `/` and wearing the same
`.meta-btn` as it. Not a pill: a filled capsule at the top of the page offers
to change an entry nobody has read yet. Quiet, at the end of the row, it is a
control you find when you look for
one, which is what an edit link on a wiki is.

Adding a language, rewriting one, unlinking a related entry and restoring a
revision all live in `/p/:id/edit` — Languages and Related entries as bordered
panels in the form, History on a rail to the right of it (`.form-layout`, the
same shape the read page has). Do not put any of them on the read page: five
controls in five places on a read page is what the one home replaces.

**Deleting is not one of them and does not happen here at all.** There is no
delete button in this form and no `api.remove()` behind one, and
`DELETE /api/posts/{id}` answers 405. Removing an entry is a request an
operator decides, and hiding one is a column the operator sets. Do not add a
delete button to this form — the whole point is that the wiki cannot lose an
entry to one stranger's click (ADR-0002).

Where it went is `FlagPanel`, the third `<details>` in the read page's rail. It
is on the read page for the reason the comment box is: it writes something
*beside* the entry rather than changing it. It carries both halves — "something
is wrong" and "it should be removed" — behind one toggle rather than two folds,
because the fields are identical apart from the reason list and a rail with four
sections is a rail nobody reaches the bottom of. Switching sides clears the
chosen reason on purpose: four of the ten reasons are in both lists, so keeping
it would carry "Vandalism" across and silently drop "An advertisement". Only the
removal half asks for a nickname, because only that half has one on the API — a
report is read once by one person, and a byline on it would only ever be a name
to hold against somebody. On success the form is replaced rather than re-offered:
the API refuses a second open one from the same reader, and showing the box again
just to answer 409 is the app pretending it did not take this.

A like is the exception and is not one of them. It writes, but it writes a
counter beside the entry rather than the entry, so it sits in the meta row here
and on every card and index row, the same as anywhere else.

**A comment is the second one, and for the same reason.** It writes something
*beside* the entry, so it belongs where the entry is read rather than at `/edit`
with the five controls that change it — a reader who wants to say the number
means something slightly different should not have to open the editor to say so.
Nothing on the page rewrites or removes one: with no accounts a Remove button
belongs to nobody, and unlike an entry a comment has no revision behind it, so
the button would be the loss rather than the guard against it. Hiding one is an
operator's, in the back office, where the same button is the undo.

The exception is the recovery view in `PostPage`: when the post 404s but its
revisions survive, `Restore` belongs there, because there is no edit form to
reach. Nothing new can land in that state — no route removes a row — but a
snapshot whose entry is gone is still out there, and this is the only door
back to it (ADR-0002 says where those come from).

`PostForm` keeps two rules straight. A restore replaces the entry, so `fill()`
resets the fields to it. Linking or translating only changes what is around the
entry, so those `setPost()` and leave a half-typed title alone. `LinkPanel` and
`TranslationEditor` are deliberately **not** `<form>` elements — nested inside
the entry form, an inner submit bubbles out and publishes the entry.

**The main form autosaves locally (ADR-0031).** `drafts.ts` stores a new-entry
slot and a slot per edited id under `namba.draft.v1:`. `PostForm` waits 350 ms
between writes. The wiki's `createBrowserRouter` supplies `useBlocker`: internal
navigation flushes before the next page renders, and a failed write resets the
blocker while preserving the form and showing the storage error. This covers
Cancel, links, search and browser Back/Forward. Unmount, pagehide, backgrounding
and beforeunload flush as fallbacks; beforeunload also guards document exits.
The recovery choice disables the main fields until Restore or Discard; the
initial server fetch cannot overwrite recovered fields. An unchanged form has
no draft, Cancel keeps unfinished work, and successful publication, explicit
discard or a server revision restore clears the slot. A storage failure is
visible; comparing the last observed value before a write or removal detects
another tab's intervening save. This is a best-effort check, not a transaction
across tabs. The draft tests exercise corruption, storage refusal, separate
entry slots, stale-tab writes and preservation of the original timestamp.

A draft includes the main fields, unfinished category text, nickname, numeric
input locale, `baseUpdatedAt` and the original main content; translation and link editors remain separate
server writes. The numeric input locale follows the recovered text so changing
the interface language while away cannot reinterpret `1.000,5`. Calendar
values keep the actual selected date rather than re-evaluating today's date on
recovery. Images are upload references: the server cannot see local drafts,
so unpublished uploads still expire under its normal collector. A failed image
preview offers removal and re-upload before publishing.

**A 409 keeps the draft.** The API refuses a save built on a copy of the entry
somebody has since replaced (`base_updated_at`), and the refusal is the one
answer this form does not simply print. It fetches the entry as it now stands,
moves `baseUpdatedAt` on and `setPost()`s it, so the next press lands,
and names the fields that moved, comparing the entry the form was *filled*
from against the entry as it is now. Not against what is typed here: the useful
sentence is "they changed the title", not "your title differs from theirs".
Nothing in the form is touched, so pressing Save again writes the draft over
theirs, and the notice links to the entry for a reader who would rather read
first.

`baseUpdatedAt` is separate from `post`: recovering a draft must not adopt the
freshly fetched entry's timestamp. The stored main content is compared as well,
because different server edits can share a second-resolution timestamp. A stale
recovered draft gets the compare-and-save-again notice before submitting. A
translation or link write advances only an already-current base and leaves the fields alone.

It does not merge. Sending only the fields this form actually changed would
let two people editing different fields both land, and that is a decision
about what a save means rather than a way of drawing a refusal — see ADR-0006.

**`ApiError` is why any of that is possible.** `req` throws one, carrying the
status beside FastAPI's `detail`; `errorText` still reads it as the `Error` it
is, so the twenty call sites that only want a sentence are unchanged. A plain
field rather than a constructor parameter property, because `erasableSyntaxOnly`
is on and a parameter property is the one class syntax that is not erasable.

## Mirrors the backend

`FORMATS` in `api.ts` is a hand-copy of `numfmt.py` — six of them now: four
ways of reading digits as a number, `CALENDAR` for a day of the year and
`ABBR` for letters. `numfmt.py`'s parser branch and the localized `m.format`
maps in `src/locales/` must change with it, **in the same position in the
list**, since `test_the_two_apps_still_agree` compares the two as tuples and
the strip draws them in that order. `MONTH_BUCKETS` beside `BUCKETS` and
`ABBR_BUCKETS` is the third band list, compared against `bucket_of` as a set
in both directions. The seven
moderation vocabularies — `DELETE_REASONS`, `REPORT_REASONS`, `POST_STATUSES`,
`REQUEST_STATUSES`, `REPORT_STATUSES`, `BLOCK_TYPES`, `BLOCK_HOURS` — are
hand-copies of `db.py`. Unknown reasons, statuses and block types get a 422;
`BLOCK_HOURS` is the shared menu of suggested durations, while the API accepts
other durations too. `REASON_LABEL` is one map for both
reason lists, because four reasons are in each and a reader picking one neither
knows nor cares which list it came from. Tags are **not** a list any more — do not add one back. The
form's chips come from `api.tags()`, which reports what the wiki actually uses,
and `toggleTag()` normalises a typed tag the same way the API will so that
"Book" turns the existing book chip on rather than looking like a second one.

Tags are lower-case everywhere — stored, displayed, and folded in the coin
field as you type. `tagLabel()` is a `toLowerCase()` and stays a function
because `/t/:tag` can arrive from an upper-case link and one place has to
decide.

## No accounts

The nickname and the set of liked post ids live in `localStorage` — the keys
are `namba.nick` and `namba.liked`, wrapped as `nickname` and `liked` in
`api.ts`. The content preference uses `namba.contentLang` (`contentLanguage`);
`namba.lang` is read only as a legacy fallback. The separate interface locale
uses `namba.uiLocale`. There is no session, no user object,
and no "my posts".
Likes update optimistically and roll back on failure.

The nickname a form submits is the *editor*, never the author — `post.author` is
whoever wrote the entry first and is display-only here. Show both wherever a byline
appears (`written by {author} … edited by {edited_by}`).

## Production

`npm run build` → `dist/`, and **the API serves it** — `main.py` has a catch-all
that returns built assets by path and `index.html` for everything else, so no
rewrite rule is needed for `/n/42`. Build before starting the backend, or that
route 404s with a message saying so.

That is also where the `<head>` comes from — all of it, for every route.
Setting it from React is not an option and never was: a crawler does not run the
JS that would do it, so the head has to arrive already written. **Nothing in this
app should try** to create those metadata tags in React. `canonicalNumber`
in `src/format.ts` normalizes numeric values; it has no relation to canonical
URL tags.

`Namba-backend/seo.py`'s `index_html()` writes a title, description,
canonical, `og:`/`twitter:`
tags and JSON-LD for `/`, `/guide`, `/n/:value`, `/a/:value`, `/t/:tag` and
`/p/:id`, and marks
everything else `noindex` — `/search`, `/random`, `/new`, `/p/:id/edit` and the
`*` route, which answers 200 with "Nothing here" and would otherwise be indexed
as a copy of the front page. Two consequences for work in here:

- **`index.html`'s `<title>` and `<meta name="description">` are rewritten by
  regex.** Reorder an attribute on either, add a second `<title>`, or hardcode
  an `og:` tag beside them and the substitution silently no-ops or duplicates.
  They are the English no-JavaScript defaults. The server replaces them from
  `Namba-backend/seo_locale.py`, which mirrors every `siteTitle` in
  `uiLocale.tsx`; `test_the_site_has_one_name` catches drift between the build
  default, the client titles and all server copies.
- **`public/og.png` is the share card, and it is the only asset in this repo.**
  Vite copies `public/` into `dist/` untouched, which is the whole reason it
  exists here rather than as a route in the API. `seo.py`'s `OG_CARD` points
  every page at it by name, so renaming or resizing the file breaks the card on
  every share and nothing in this app would notice —
  `test_the_share_card_is_a_real_png` in the backend suite holds it at
  1200×630. It is drawn in this app's own tokens (`--bg`, `--accent`) and the
  numeral is `.hero .num`'s treatment, so a palette change here can leave it
  behind: it is a flat PNG and cannot follow a theme, let alone dark mode.
- **A new route is `noindex` until somebody says otherwise**, which is the safe
  way round. If a route added here deserves to be in a search result, it needs a
  branch in `seo.index_html()` — adding the `<Route>` alone is not enough. `/guide` is
  the only route that has ever asked: `head_guide()` gives it a title and blurb
  of its own through `write_head()`; using `head_home()` would put a copy of
  the front page in the result. It is in `sitemap()` for the reason
  every entry is — the footer's link to it is a `<Link>` no crawler runs the
  JavaScript to see.
- **`SiteTitle` in `App.tsx` is the one thing in here that touches the head, and
  it only ever puts it back.** A client-side navigation fetches no document, so
  the tab kept the last server-written title — "book — 17 entries" while you
  read `/p/1`, and a bookmark taken there saved that name. It restores
  the current UI locale's site title (`SITE_TITLE` for English, `m.siteTitle`
  otherwise) and stops. Page-specific titles remain
  server-written. The `siteTitle` values in `uiLocale.tsx` mirror
  `seo_locale.py`; the English default also matches `index.html`, and
  `test_the_site_has_one_name` compares them. A `useRef` keeps the first render
  out of it, or the title the server just wrote is thrown away on mount.

`vite.config.ts`'s proxy is a development convenience only — in production there
is one origin and nothing to proxy.
