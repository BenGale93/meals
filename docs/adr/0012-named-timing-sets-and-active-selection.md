# 0012: Store named timing sets with one active set per user

- Status: Accepted
- Date: 2026-11-25

## Context

The timings table held one row per user. `TimingsRepository` enforced that rule in code, and
`PATCH /api/v1/timings` was an upsert for that single row. The editor and the seed script
assumed the same shape.

The page was described as a roast timer, but the data (a finish time and steps with minute
offsets) works for any meal. A user who cooks more than one kind of meal needs several plans
and a way to choose the one the page opens with. The existing singleton API also has to keep
working for `meals-seed` and simple clients.

## Decision

A timing set has a name, a finish time, steps, an optional recipe link, and an active flag.
The `timings` table keeps its name and gains `name`, `is_active`, and `recipe_pk`. The
`StoredTimings` model name stays as well.

The database enforces two rules:

- `UniqueConstraint("user_pk", "name")` makes names unique within a user.
- A partial unique index on `user_pk WHERE is_active = 1` allows at most one active set per
  user.

Creating a set makes it active and clears the previous active flag. Deleting the active set
promotes the remaining set with the lowest primary key. Deleting a recipe sets the timing's
`recipe_pk` to `NULL` rather than deleting the timing.

The JSON API keeps the singleton endpoints:

- `GET /api/v1/timings` returns the active set.
- `PATCH /api/v1/timings` updates the active set's finish time and steps. It creates a set
  named `"Default"` when the user has none, and promotes an existing set if one is present
  but inactive.

The collection endpoints are added alongside them:

- `GET /api/v1/timings/all`
- `GET`, `PUT`, `DELETE /api/v1/timings/{pk}`
- `POST /api/v1/timings/{pk}/activate`

`TimingsCreate` carries the name and optional recipe; `TimingsUpdate` carries only the finish
time and steps, so the compatibility PATCH cannot rename a set or clear its recipe link.

The web editor lists the sets in a selector, shows an active badge, and offers new,
activate, and delete controls. A new set is created from a draft and becomes active. A failed
create re-renders the editor with the submitted values and an error banner; a failed update
keeps the form and writes the error to `#form-result`.

## Consequences

Existing rows are migrated with the name `"Default"` and `is_active = 1`. The downgrade drops
the name, active flag, and recipe link, and leaves multiple rows in the old singleton table,
so it is lossy.

The CLI seed path does not change: `PATCH /timings` still updates the active set and leaves
its name and recipe link alone. The `timings.yaml` schema is unchanged.

The timings page now loads the user's recipe list on every editor request. That is one extra
query on a page that already queries timing sets; if it becomes slow, the selector can load
on demand.

The active-set rule is enforced by the database, so a code path that forgets to clear the
old flag fails with an integrity error instead of leaving two active sets.

## Alternatives considered

- **A separate `timing_sets` table with a foreign key from the old table**: the old table had
  no data worth preserving in a second shape, and the migration would be larger without
  making the model clearer.
- **Replacing the singleton API outright**: `meals-seed` and the compatibility tests use
  `PATCH /timings`; keeping it as an active-set upsert avoids a coordinated CLI change.
- **Storing the active set on the user row**: it adds a second write and a foreign key, and
  the partial unique index already makes "one active set" a database invariant.
- **Selecting the active set by a timestamp instead of a flag**: the page needs one explicit
  choice, not the most recently edited set, and timestamps would not prevent two active
  rows.
