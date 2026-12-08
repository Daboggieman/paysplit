# PaySplit: Repo Structure

How the code is organized, what each folder is for, and the rules that keep it clean. This is the target layout; folders get created as you reach each build step, not all on Day 1.

---

## 1. Full tree

```
paysplit/
├── app/
│   ├── __init__.py            # create_app(): builds the APIFlask app, registers blueprints
│   ├── config.py              # reads environment variables (DATABASE_URL, JWT_SECRET, ...)
│   ├── db.py                  # connection helper, transaction helper (psycopg)
│   ├── errors.py              # shared error types and JSON error responses
│   │
│   ├── auth/
│   │   ├── routes.py          # POST /auth/signup, POST /auth/login, GET /me
│   │   ├── schemas.py         # APIFlask input/output schemas
│   │   └── service.py         # hash password, check password, create user + wallet
│   │
│   ├── destinations/
│   │   ├── routes.py          # GET, POST /destinations
│   │   ├── schemas.py
│   │   └── service.py
│   │
│   ├── rules/
│   │   ├── routes.py          # GET, POST, DELETE /rules, POST /rules/preview
│   │   ├── schemas.py
│   │   └── service.py
│   │
│   ├── wallet/
│   │   ├── routes.py          # GET /wallet
│   │   └── service.py
│   │
│   ├── history/
│   │   ├── routes.py          # GET /ledger, GET /runs
│   │   ├── schemas.py
│   │   └── service.py
│   │
│   ├── simulate/
│   │   └── routes.py          # POST /simulate/deposit, POST /simulate/run-split
│   │
│   ├── engine/
│   │   └── split.py           # PURE function: salary + rules -> allocations + leftover
│   │
│   ├── ledger/
│   │   └── service.py         # post_transaction(), balance(), zero-sum check
│   │
│   ├── payments/
│   │   └── provider.py        # simulated send_transfer(); real provider would plug in here
│   │
│   ├── runs/
│   │   └── service.py         # run_split(user, cycle): the orchestration
│   │
│   └── health.py              # GET /health
│
├── migrations/
│   ├── 001_users_accounts.sql
│   ├── 002_destinations_rules.sql
│   ├── 003_runs_ledger.sql
│   └── ...                    # numbered, run in order, never edited after they've run
│
├── scripts/
│   ├── migrate.py             # applies new .sql files in order, records which have run
│   └── run_due_splits.py      # the cron entry point
│
├── tests/
│   ├── conftest.py            # shared fixtures (test client, test database)
│   ├── engine/
│   │   └── test_split.py      # the most important tests in the repo
│   ├── ledger/
│   │   └── test_ledger.py
│   ├── payments/
│   │   └── test_provider.py
│   └── api/
│       ├── test_auth.py
│       ├── test_rules.py
│       └── test_runs.py
│
├── docs/
│   ├── PaySplit-Plan.md
│   ├── PaySplit-Spec.md
│   ├── PaySplit-Diagrams.md
│   ├── PaySplit-Repo-Structure.md
│   └── PaySplit-Design-Decisions.md
│
├── Dockerfile                 # builds the image used by both the API and the cron job
├── docker-compose.yml         # local dev: API + Postgres
├── requirements.txt           # pinned dependencies
├── pytest.ini
├── .env.example               # names of variables, no real secrets
├── .gitignore                 # includes .env, __pycache__, venv
└── README.md                  # how to run, test, deploy
```

---

## 2. What each part is for

| Path | Job | Knows about |
|---|---|---|
| `app/<feature>/routes.py` | Receive HTTP, validate with schemas, call a service, return JSON | services, schemas |
| `app/<feature>/schemas.py` | Describe request and response shapes (also generates the docs) | nothing else |
| `app/<feature>/service.py` | The real work for that feature | db, ledger, engine, payments |
| `app/engine/split.py` | Salary maths | **nothing** (no db, no Flask) |
| `app/ledger/service.py` | Write balanced ledger transactions and compute balances | db |
| `app/payments/provider.py` | Pretend to send money | nothing |
| `app/runs/service.py` | Glue: run the engine, then ledger and payments, per allocation | engine, ledger, payments, db |
| `migrations/` | Database structure over time | n/a |
| `scripts/` | Entry points for things that aren't web requests | app code |
| `tests/` | Mirrors `app/` so each piece has a test home | app code |

---

## 3. Rules that keep it clean

1. **Dependency direction is one-way:** routes -> services -> (engine, ledger, payments, db). Never the other way.
2. **The engine imports nothing from `app`.** If you ever need Flask or the database inside `split.py`, something is in the wrong place.
3. **Routes stay thin.** No SQL and no business logic in `routes.py`.
4. **All SQL lives in services or `db.py`**, never in routes.
5. **All money moves go through `ledger/service.py`.** Nothing else inserts into `ledger_entries`.
6. **Migrations are append-only.** Fix a mistake with a new numbered file.
7. **Nothing secret in the repo.** Only `.env.example` is committed.
8. **Cron script reuses app code** (`runs/service.py`); it must not have its own copy of the logic.
9. **Every by-id query filters by the owner too** (`WHERE id = %s AND user_id = %s`); another user's resource answers 404, not 403.
10. **Never log passwords, JWTs, secrets or full account numbers**; account numbers are masked to their last four digits in API responses.

---

## 4. Build-step to folder map

| Build step | Folders and files you create |
|---|---|
| 1 Skeleton | `app/__init__.py`, `config.py`, `health.py`, `Dockerfile`, `docker-compose.yml`, `requirements.txt`, `pytest.ini`, `tests/conftest.py`, `.env.example`, `.gitignore`, `README.md` |
| 2 Split engine | `app/engine/split.py`, `tests/engine/test_split.py` |
| 3 Tables | `migrations/`, `scripts/migrate.py`, `app/db.py` |
| 4 Auth | `app/auth/`, `tests/api/test_auth.py` |
| 5 Destinations and rules | `app/destinations/`, `app/rules/`, `tests/api/test_rules.py` |
| 6 Ledger | `app/ledger/`, `app/wallet/`, `tests/ledger/` |
| 7 Payments | `app/payments/`, `tests/payments/` |
| 8 Run-split | `app/runs/`, `app/simulate/`, `scripts/run_due_splits.py`, `tests/api/test_runs.py` |
| 9 History | `app/history/` |
| 10 Deploy | Render settings (and optionally a `render.yaml`), env vars on Render |
| 11 Hardening | error handling in `app/errors.py`, README polish, docs review |

---

## 5. Naming and style conventions

- Python files and folders: `snake_case`.
- One feature per folder under `app/`; add the three files (`routes`, `schemas`, `service`) only as needed.
- Money variables end in `_kobo` when it isn't obvious (for example `amount_kobo`), and percentage variables end in `_bps`.
- Routes are plural nouns (`/rules`, `/destinations`); actions that aren't resources live under `/simulate`.
- Every route has a schema, so the Swagger page is complete.
- Tests are named after what they prove (`test_rounds_down_and_keeps_remainder`).

---

## 6. Environment variables (`.env.example`)

```
DATABASE_URL=postgresql://user:password@localhost:5432/paysplit
JWT_SECRET=change-me
FLASK_ENV=development
PAYMENTS_FAIL_RATE=0
SIMULATION_ENABLED=true
```

`PAYMENTS_FAIL_RATE` lets you make the simulated provider fail (0 to 1) so the refund path can be tested. `SIMULATION_ENABLED` gates the `/simulate/*` endpoints — true in development, must be false (or unset) in production, since they create money out of nothing.
