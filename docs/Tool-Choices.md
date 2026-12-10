# PaySplit — Tool Choices and Why

Every meaningful tool choice, the alternatives on the table, and why we went the way we did. (This is the short, submission-ready version; [PaySplit-Design-Decisions.md](PaySplit-Design-Decisions.md) has the full record including revisit conditions.)

Guiding principles behind the choices:
1. **Use what you know, or what you can learn fast** — fewer new tools means fewer bugs in money code.
2. **Money must never be lost, duplicated, or unexplained** — when in doubt, pick the safer option.
3. **Fit the build window** — cut features, never safety.

## Language: Python

Known well; the entire team skill-set carries over. The split engine is integer maths and pure functions — a language with exact integers matters more than a fancy type system for money correctness.

## Framework: Flask + APIFlask

- **Why Flask:** minimal, explicit, and the simplest way to a clean modular layout (blueprints per feature, thin routes, service layer).
- **Why APIFlask on top:** the brief demands a *documented* API. APIFlask adds auto-generated OpenAPI/Swagger docs and request validation while staying 100% Flask-shaped — every schema doubles as documentation, so the docs cannot drift from the code.
- **Alternatives considered:** FastAPI (async + strict typing — more new concepts than the window allowed), Django/DRF (heavier than needed for ~15 endpoints), plain Flask (no docs/validation).
- **Sandboxes/exercise:** Swagger UI at `/docs` plus a committed [Postman collection](../postman_collection.json) and [curl examples](API-Examples.md) so reviewers can exercise the API without reading code.

## Database: PostgreSQL

The standard in fintech: strict transactions, strong constraint support, partial unique indexes (used twice: one wallet per user; no two active rules sharing a priority). The user knew MySQL — SQL carried over; the Postgres-specific parts are documented in [PaySplit-Database.md](PaySplit-Database.md) §8.

## Database access: raw SQL + psycopg 3 (no ORM, no Alembic)

- **Why:** you see exactly what touches the money tables; SQL was already known; and a small self-written migration runner (~100 lines, statement-splitting, idempotent, append-only) beats learning an ORM + migration tool inside the window.
- **Alternatives:** SQLAlchemy + Alembic (a week of learning on its own), psycopg2 (the older driver; psycopg 3's context-manager transaction semantics are exactly the money-safety shape the ledger needs).
- **Cost:** more manual SQL as the app grows — revisit when the schema outgrows it.

## Auth: hashed passwords + JWT (flask-jwt-extended)

Separate web and mobile clients consume a stateless API — tokens fit that. Passwords are hashed with werkzeug's battle-tested implementation; the JWT secret comes from the environment and the app refuses to boot without it. Login failures return one generic message (no user enumeration). Ownership is re-checked in every query — authentication answers *who you are*, never *what you may touch*.

## Scheduling: cron running a plain Python script

One script, one run, easy to log and re-run — and the double-split guard (unique key per user per cycle) makes double-firing harmless. **Alternatives:** Celery + Redis (two new moving parts for one daily job), APScheduler (can double-fire with multiple workers).

## Payments: simulated provider

No real money in v1 — a single module (`app/payments/provider.py`) with one function, configurable to fail (env `PAYMENTS_FAIL_RATE`) so the refund path is *tested*, not just written. It is the only place a real provider (Paystack, Flutterwave, …) would plug in. One recorded rule for that day: **a timeout is an unknown outcome, never a failure** — verify by reference before any retry.

## Testing: pytest

Standard, and perfect for the build order used here: the pure split engine was tested into trust **first** (12 tests incl. a 300-case random invariant hammer), then the ledger laws (zero-sum, idempotency, rollback), then the API surface end to end. 67 tests total; every engine/ledger guarantee in the spec has a test that fails if it regresses.

## Packaging & hosting: Docker + Render

One Dockerfile (layer-cached installs) serves the API. Render's free tier hosts the web service (Docker, deploy-on-push); Postgres runs externally on **Neon** (free tier, pooled connection string — the app disables psycopg prepared statements for pooler compatibility). Daily splits run via `scripts/run_due_splits.py`, which is idempotent and can be scheduled by any external cron or run manually on the free tier. **Alternatives:** a VPS (more ops), Fly.io/Railway/Heroku (fine, less familiar).

## Money representation: integer kobo + basis points

Not a library but the most important "tool": all money is whole kobo in `BIGINT`/`int` (never floats — 0.1 + 0.2 ≠ 0.3 must never be possible on a salary), percentages are integer basis points, and percent maths is `salary * bps // 10000` — multiply first, floor-divide once, in pure integers.
