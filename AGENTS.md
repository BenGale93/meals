# Repository Guidelines

Single-user, self-hosted meal planner: FastAPI + HTMX (fasthx/htmy), async SQLAlchemy over
SQLite, Pydantic models rendered to HTML. Runs as a systemd service on a Raspberry Pi, reached
over the LAN or Tailscale; basic auth is a deliberate placeholder (ADR 0008). There is no CI and
CI is out of scope (ADR 0007, ADR 0010) — do not add workflows.

## Commands

- `just` — lint, type check, then test. Run it before finishing any change (~20 s).
- `just lint` / `just l` — ruff format, ruff check --fix, import-linter contracts.
- `just type_check` / `just tc` — pyrefly strict over `src/` and `tests/`.
- `just test` / `just t` — pytest, then `coverage report --fail-under=100`.
- `just start` — `uv run fastapi dev src/main.py` on :8000 (uses `meals.db` locally).
- One test: `uv run pytest tests/api/test_recipes.py::TestRecipesAPI::test_create_and_get_recipe`
  (add `-p no:randomly` only to debug an ordering failure).

Host/Pi operations — do not run from a dev checkout unless the user asks: `just migrate`
(alembic upgrade head, honours `.env`), `just backup` (SQLite backup API against the live DB),
`just deploy` (verified backup, pull, sync, restart, health check), `just candidate
[start|promote|stop|clean]` (blue/green release on :8001). See `deploy/README.md`.

## Schema and data

- Alembic owns the schema (`migrations/`); the app never creates tables at start-up. Tests build
  from `Base.metadata`, so a model change without a migration passes the suite and breaks
  production. After editing `src/meals/database/models.py`, apply pending migrations, then
  `uv run alembic revision --autogenerate -m "describe the change"`; review the generated
  upgrade/downgrade before committing. `render_as_batch=True` handles SQLite's limited ALTER.
- `PRAGMA foreign_keys=ON` is set per connection (`meals/database/session.py`), so
  `ON DELETE CASCADE` in the models is real, not advisory.
- `meals.db` and `backups/` are data. `timings.yaml` is committed seed input; `recipes.yaml` is
  gitignored. The root `conftest.py` pins `DATABASE_URL` to in-memory before `meals` is imported
  so tests can never open the configured database.

## Layers

`meals.api | meals.web` → `meals.services | meals.auth` → `meals.database`, enforced by
import-linter (ADR 0003). `schemas`, `exceptions`, `settings`, logging, middleware,
error handlers, and `constants` are core modules and may not import upward. Entry point
`src/main.py` → `meals/app.py`; repositories in `meals/database/repository.py`; Pydantic
`from_attributes` schemas re-exported from `meals.schemas`.

## Relationship loading

`StoredRecipe.ingredients`, `StoredRecipe.labels`, `StoredIngredient.recipes`, and both sides of
`recipe_ingredients` are `lazy="raise_on_sql"`: unloaded access raises `InvalidRequestError`
instead of issuing SQL.
`User.recipes/timings/planned_days` stay default-lazy because their foreign keys carry no
`ON DELETE CASCADE`, so deleting a user has to load them. Any query returning objects a response
model serialises must pass `RECIPE_LOAD_OPTIONS`, `PLANNED_DAY_LOAD_OPTIONS`, or
`TIMINGS_LOAD_OPTIONS`, or a new tuple beside them. Recipe-owned collections use
`passive_deletes=True`. Declare new relationships `raise_on_sql` unless they take part in a
Python-side cascade (ADR 0004).

## Tests

- Real SQLite per test with one outer transaction rolled back at the end; request sessions join it
  through savepoints. Use the `tests/conftest.py` fixtures (`client`, `user_two_client`,
  `bad_client`, `db_session`, `db_engine`) rather than wiring your own.
- 100% branch coverage is enforced: every new branch needs a test, and a test that cannot fail
  when the code is reverted is not coverage. Verify new tests by breaking the change.
- Web tests assert targeted markup through `tests/web/assertions.py`; API tests use small
  inline-snapshot payloads, updated with `--inline-snapshot=fix` after reviewing the diff. Do not
  reintroduce full-page HTML snapshots.
- Organise by domain (`tests/api/test_<domain>.py`, `tests/web/test_<domain>.py`); bug fixes
  start with a failing test in the domain file (ADR 0010).

## HTMX and Alpine

- `htmy` escapes text: wrap inline JavaScript in `SafeStr` or quotes become entities and the
  script fails.
- Define Alpine component functions (`labelEditor`) once in `page()` in `src/meals/web/core.py`,
  never in an HTMX fragment; fragments can arrive after Alpine starts.
- Markup tests do not execute JavaScript. Click through changed HTMX/Alpine behaviour in a browser
  and check the console; assert the raw script text where practical.
- Front-end assets are CDN-pinned to exact versions in `core.py`. No build step; do not add one.

## Backlog and docs

GitHub Issues is the backlog. Labels mark the type (`bug`, `architecture`, `admin`, `feature`,
`idea`) and priority: `P1` affects the single user today, `P2` is latent, quality, or
operational hygiene, and `P3` is optional. Bugs and architecture outrank features at the same
priority. Latent multi-user issues stay low priority because the app is single-user; raise
multi-user support before treating them as work. Close a finished issue with a comment naming
the change and the tests covering it. Durable decisions go in `docs/adr/` (index
`docs/adr/README.md`); read the relevant ADR first. README covers setup, config, seeding,
deployment, backups, and logging.

## Product and UI decisions

Page structure, navigation, where a control lives, and the wording users see are the user's
calls. Raise these before implementing: describe the options, recommend one, and wait for an
answer rather than picking one and finishing the change. A backlog item's acceptance criteria
usually leave placement open, and meeting them through one page does not make that page the
right home. Ask first when a change adds a section, form, or control to a page, or alters what
a page is for. The same applies to unspecified product behaviour, such as whether a missing
record is an error or a silent fallback.

## Writing style

Plain, direct prose with concrete nouns and verbs. Avoid paired-metaphor headings,
"X is not Y, it's Z" constructions, triads, and filler such as "single source of truth", "at the
boundary", "deliberate exception, not a shortcut", "production shape", "surface an error".
Describe what the code does instead of presenting it as a principle. The same rules apply to
commit subjects ("Added users with basic login"), comments, docstrings, and ADRs; ADRs keep
`Context` / `Decision` / `Consequences` / `Alternatives considered`.
