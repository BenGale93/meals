# 0013: Serve liveness and readiness probes from separate endpoints

- Status: Accepted
- Date: 2026-12-03

## Context

`/health` returned a fixed JSON body and is what `scripts/deploy.sh` and `scripts/candidate.sh`
poll before and after a cutover. The Pi runs from an SD card, so free space and database
connectivity are the failures that show up first, and neither was visible from outside. The
deploy scripts poll with plain `curl`, so a probe cannot require Basic auth.

A health check that does I/O would make a deploy fail, and trigger a rollback, when the database
is slow or the card is full. That is the moment the new code may be needed, so the cheap check
has to stay separate from the detailed one.

## Decision

- Keep `GET /health` as a liveness probe: no I/O, a fixed body, and `200` while the process
  serves requests. `deploy.sh` and `candidate.sh` keep polling it.
- Add `GET /health/ready` reporting the database check (`SELECT 1` on a fresh connection), the
  installed package version, and free and total space on the volume that holds the database
  file. The directory comes from the engine's URL, not `DATABASE_URL`, so the probe describes
  the database actually in use.
- Return `503` only when the database cannot be reached. Free space under 1 GiB, an unreadable
  disk, or a database that is not a file sets the overall status to `degraded` and stays `200`.
- Both probes are unauthenticated, like `/health` before them (ADR 0008): status, version, and
  free space are not user data. They stay exempt if a session cookie is added later.
- Failures are logged with their traceback to `meals.health`. The response carries a generic
  detail, so paths and driver messages stay in journald.
- `/health` and `/health/ready` return JSON from the global error handlers, so an unexpected bug
  produces a parseable body rather than an HTML fragment.

## Consequences

- The deploy scripts keep their cheap check, and a person can read `/health/ready` after a
  deploy to see the version, the database, and the SD card.
- Readiness runs one query and one `statvfs` per request. Nothing polls it automatically, so the
  cost does not matter.
- The version comes from installed package metadata (`0.1.0` today) and does not identify a
  commit. `deploy.sh` prints the release commit; deriving one at runtime would need the checkout
  or a deploy-time file.
- There are no metrics, no history, and no alerting. The endpoint and `journalctl` are the whole
  observability surface.
- Backup age and the Alembic revision are not reported. Both need a decision about what counts
  as healthy before they belong in the payload.

## Alternatives considered

- **Make `/health` run the checks**: rejected. A full SD card or a slow database would then fail
  a deploy and roll it back, and liveness would inherit a database round trip.
- **Return 503 for low disk**: rejected for the same reason; `degraded` reports the condition
  without blocking a cutover.
- **Require auth on `/health/ready`**: rejected because the deploy scripts poll without
  credentials and the payload carries no user data.
- **Report the git commit**: deferred; it needs a subprocess or a deploy-time file, and the
  deploy script already prints the commit.
- **Prometheus metrics or OpenTelemetry**: rejected for a single-user app with no scraper.
