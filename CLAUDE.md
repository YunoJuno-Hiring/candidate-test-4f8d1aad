# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project context

This is a take-home exercise: companies book freelancers on contracts, freelancers log hours, admins approve them, and approved hours roll up into invoices. `README.md` offers three tasks, and this submission implements **Task B (monthly billing run)** only.

- Task A (approval inbox) and Task C (webhooks) are out of scope. Their stubs and the `TODO` comments in existing code are deliberate. Assume someone else builds those tasks later.
- Don't fix rough edges outside Task B unless they block it. If one does, fix it and record it in `CANDIDATE_NOTES.md`.
- `CANDIDATE_NOTES.md` is a graded deliverable (half a page to a page). The submission is a pull request.

## Commands

`node`, `pnpm` and `task` come from the Nix flake, so run `nix develop` from the repo root first (add `--extra-experimental-features 'nix-command flakes'` if Nix complains).

```bash
pnpm --dir frontend install --frozen-lockfile   # once per clone; `task frontend` does not install

task up         # Postgres (5432) and Mailpit (UI 8025, SMTP 1025)
task seed       # migrate, then load seed data
task backend    # http://localhost:8000
task frontend   # http://localhost:3000, proxies /api to the backend
task test       # full backend suite; needs Postgres running
```

From `backend/`:

```bash
uv run pytest contracts/tests/test_timesheets.py                       # one file
uv run pytest contracts/tests/test_timesheets.py::test_patch_approve   # one test
uv run python manage.py makemigrations billing
```

Type-check the frontend with `pnpm --dir frontend exec tsc --noEmit`. No linter or frontend test runner is configured.

Seed logins are in `seed_users.md`.

## Architecture

**Backend** (`backend/`, Django + DRF). Each domain app owns its slice of `/api/` through its own `urls.py`, all included from `config/urls.py`. Dependencies run `accounts` ← `contracts` ← `billing`.

- **Roles** are not a field. A user is an admin or freelancer depending on whether the reverse one-to-one `user.company_admin` or `user.freelancer` exists, checked with `hasattr`.
- **Access control** is inline in each `APIView`: querysets are scoped to the admin's company or the freelancer, out-of-scope objects return 404, and wrong-role actions return 403. The company always comes from the logged-in user, never the request body.
- There is no task queue. Email goes through Django's SMTP backend to Mailpit.

**Frontend** (`frontend/src/`, React + TypeScript + Vite). Pages call the typed functions in `api/*.ts` through TanStack Query. `api/client.ts` holds the shared types, the auth header and `ApiError`. The auth token lives in `localStorage` through `hooks/useAuth.tsx`.

**Tests** use the shared fixtures in `backend/conftest.py`. `admin_client` and `freelancer_client` both mutate the same `api_client` instance, so requesting both in one test leaves only the last one's credentials in effect.

## Billing (Task B)

`billing/` starts as stub views with no models. The existing frontend fixes these contracts:

- `POST /api/billing/runs/` takes `{"month": "YYYY-MM"}` and returns `run_id`, `invoices_generated` and `status`.
- `GET /api/invoices/?month=YYYY-MM` returns a plain array; each item needs an `id`.
- `GET /api/invoices/<int:pk>/` is shown as raw JSON, so its other fields are free to choose.

Requirements and traps:

- `billing/models.py` specifies one invoice per company × freelancer × month, idempotent. A freelancer can have several contracts with one company, so an invoice may span contracts and rates.
- Creating an invoice emails the company's `billing_email` and the freelancer (`freelancer.user.email`). What happens if the email fails after the invoice commits is an explicit assessment point.
- `Contract.daily_rate` is per day but `TimesheetEntry.hours` is in hours. The only existing conversion assumes an 8-hour day (`ContractDetail.tsx`).
- `PATCH /api/timesheets/<id>/` lets either role change `status`, `hours`, `date` and `contract`, even after approval. Freelancers can therefore approve their own hours, and entries can change after being invoiced.
- Seed dates are relative to today, and entries are spread thinly across each contract. The current month has no approved entries, so pick an earlier month when testing by hand.
- Re-running `task seed` resets the status and hours of seeded timesheet entries.

## Known README mismatches

The webhook receiver is not in `docker-compose.yml`. It runs through `task receiver`, which needs `npm`, and the Nix shell deliberately leaves `npm` out.
