# PaySplit: Design Decisions

Every important choice, what else was on the table, and why we went the way we did. Each entry also says when it would make sense to revisit the decision.

Guiding principles behind most of these:
1. **Use what you know, or what you can learn fast.** Fewer new tools means fewer bugs in money code.
2. **Money must never be lost, duplicated, or unexplained.** When in doubt, pick the safer option.
3. **Fit the 3 to 5 day window.** Cut features, not safety.

---

## A. Tools and stack

### A1. Python + Flask with APIFlask
- **Alternatives:** plain Flask, FastAPI, Django + DRF, flask-smorest, Flask-RESTX, Flasgger.
- **Why:** you know Python, and Flask is the simplest to start with. Plain Flask has no built-in docs or validation, and the brief demands a documented API. APIFlask adds auto-generated OpenAPI/Swagger docs and request validation while keeping routes close to normal Flask.
- **Cost:** one extra library to learn.
- **Revisit when:** the API grows large and you want async or stricter typing (FastAPI).

### A2. PostgreSQL (instead of MySQL)
- **Alternatives:** MySQL/MariaDB (which you know), SQLite, MongoDB.
- **Why:** you chose to learn it. Your SQL knowledge carries over, and Postgres is the common standard in fintech with strong transaction behavior. SQLite isn't suitable for a deployed multi-user money API, and MongoDB makes all-or-nothing guarantees harder.
- **Cost:** a small learning curve on types and syntax quirks.
- **Revisit when:** never needed for v1.

### A3. Raw SQL with psycopg and plain `.sql` migrations
- **Alternatives:** SQLAlchemy + Alembic.
- **Why:** you already know SQL, so this has almost nothing new to learn and you see exactly what hits the money tables. SQLAlchemy would be a week of learning on its own.
- **Status:** confirmed 2026-12-08: raw SQL with **psycopg 3** (PyPI package name `psycopg`, not `psycopg2`).
- **Cost:** more manual work as the app grows; you write your own migration runner (a small script).
- **Revisit when:** the schema grows a lot or you want an ORM on your CV.

### A4. JWT auth with password hashing
- **Alternatives:** server-side sessions, third-party auth providers.
- **Why:** web and mobile clients are separate from the API, and tokens suit that well. Hashing comes built into Flask's `werkzeug.security`, and `Flask-JWT-Extended` handles tokens with a decorator.
- **Cost:** need to learn token expiry and secret handling.
- **Revisit when:** you add refresh tokens, social login, or OTP.

### A5. cron running a Python script for scheduling
- **Alternatives:** APScheduler, Celery + Redis.
- **Why:** none of the options were familiar, so we picked the easiest to learn and the safest for money. One script, one run, easy to log and re-run. APScheduler can fire the same job twice when the app has multiple workers (a double-split risk), and Celery + Redis adds two new moving parts.
- **Cost:** needs a host with scheduled jobs (Render has them).
- **Revisit when:** you need many jobs, retries with backoff, or per-minute scheduling.

### A6. Docker on Render
- **Alternatives:** a VPS, Fly.io, Railway, Heroku.
- **Why:** you've deployed with both Docker and Render before. Render gives managed Postgres and scheduled jobs in one place, and the same Docker image serves the API and the cron job.
- **Revisit when:** costs or scaling needs change.

### A7. pytest
- **Why:** standard for Python, you've used it a bit, and the split engine is the perfect thing to learn it on.

---

## B. Payments and scope

### B1. Simulated payments (no real provider)
- **Alternatives:** Paystack, Flutterwave, Monnify, Mono.
- **Why:** you decided not to use a real payment system. It removes provider approval, KYC paperwork, and real-money risk.
- **How we keep the door open:** all payment calls go through one small module, so a real provider can be plugged into that single place later without rewriting the engine or ledger.
- **Revisit when:** you want real transfers.

### B2. Salary arrives via a simulated deposit (endpoint plus manual trigger)
- **Alternatives:** only a cron-credited fixed salary, only an endpoint.
- **Why:** you wanted both, which is also the best for testing: you can create a deposit on demand.

### B3. OTP and KYC parked
- **Why:** with no real payments, identity checks add work without adding value. Auth still has hashed passwords and JWT. Both can be added later without changing the engine or ledger.

### B4. One salary and one rule set per user
- **Alternative:** multiple rule sets (main job, side income).
- **Why:** simplest, and it keeps the rules table and the run flow small. Multiple sets would add a "plan" layer across the schema and endpoints.
- **Revisit when:** users need more than one income stream.

---

## C. Engine rules

### C1. Money as whole kobo integers
- **Alternatives:** floats, decimals.
- **Why:** floats give errors like 0.1 + 0.2 != 0.3, which is unacceptable on salaries. Integers are exact and fast.

### C2. Percentages as basis points (10% = 1000)
- **Why:** keeps everything integer, and supports values like 12.5% (1250) with no decimals.

### C3. Percentages calculated on the full salary
- **Alternative:** percent of what's left when the rule's turn comes.
- **Why:** predictable. 10% of 600,000 is always 60,000, whatever the other rules are, so users and client UIs can reason about it easily.

### C4. Round down; the leftover fraction stays in the wallet
- **Alternatives:** round to nearest, give the remainder to the last rule.
- **Why:** rounding down can never overspend. The lost fraction of a kobo is simply part of the leftover, which already has a defined home.

### C5. Priority order, top-down, skip what can't be funded
- **Alternatives:** all-or-nothing, proportional scale-down.
- **Why:** gives users control over what matters most (for example family support before savings). It's deterministic and easy to explain. A skipped rule is logged.
- **Cost:** a rule near the end can be skipped in a short month, so the UI should make that visible.

### C6. Leftover stays in the user's wallet
- **Alternatives:** force rules to total 100%, auto-send leftover to a default destination.
- **Why:** nothing moves unless a rule says so. It's the simplest and safest, and the leftover needs no extra ledger rows.

### C7. Engine is a pure function, built and tested first
- **Why:** it's where a bug costs the most and is the easiest part to test in isolation (no database, no network). Everything else is built around a part you already trust.

### C8. Strict-only funding in v1; flexible parked
- **Decision:** every rule is strict — fully funded or skipped.
- **Alternative (parked):** flexible rules, which accept a partial amount: `min(requested, remaining)`. Useful for savings top-ups, whereas all-or-nothing suits obligations like family support.
- **Why parked:** strict is simpler and can never surprise a user with a partial transfer; flexible slots into the engine's single funding decision later without touching the ledger or schema.

---

## D. Money record (ledger)

### D1. Double-entry ledger
- **Alternative:** simple ledger (one row per movement).
- **Why:** every movement has two sides and the totals must cancel to zero, so bugs show up immediately rather than weeks later. It's also how real fintech works.
- **Cost:** more to learn and about half a day extra.
- **Fallback:** if the 5-day plan slips, switching to a simple ledger is the first cut.

### D2. Append-only (no edits, no deletes)
- **Why:** an honest history. Corrections are new transactions, so you can always reconstruct what happened and why.

### D3. Balances computed from entries
- **Why:** one source of truth. Balances can't drift from the history because they come from it.

### D4. Internal pots and external destinations (both supported)
- **Why:** savings often stay inside the app, while family transfers go outside. Pots are ledger-only and can't fail, which keeps the risky path small (external only).

---

## E. Failure handling and safety

### E1. Reserve, send, settle or refund
- **Why:** money is never "in the air". It is always in exactly one ledger account, even while a transfer is in progress.

### E2. Immediate refund on failure (no retries in v1)
- **Alternatives:** auto-retry a few times, hold in transit until the user decides.
- **Why:** you first chose three automatic retries, then cut them to hit the 5-day window. Refund-to-wallet is the simplest safe behavior, and the user can trigger the split again.
- **Revisit when:** real providers make transient failures common (bring retries back first).

### E3. Idempotent runs
- **How:** unique key on (user, cycle) in `split_runs`, plus a unique idempotency key on ledger transactions.
- **Why:** crons can run twice, and clients can retry requests. Neither should ever split the same salary twice.

### E4. Each ledger movement is its own database transaction
- **Why:** a crash can't leave money half-moved — at every moment it sits in exactly one account (in `in_transit` while a transfer is in flight). The payment call itself never happens inside a transaction: holding one open across a slow external call locks the ledger for everyone.
- **Cost:** a crash mid-run leaves the run row `running` and its money in `in_transit`; v1 handles that state by hand, an automatic recovery job is parked.

### E5. Soft delete for rules (and destinations if added later)
- **Why:** ledger history must keep pointing at things that existed, so we mark them inactive instead of deleting.

### E6. Secrets only in environment variables
- **Why:** nothing sensitive in the repo or in Docker images.

### E7. A timeout is not a failure
- **Why recorded now:** the simulated provider always answers instantly, so this rule is invisible in v1 and easy to forget. When a real provider arrives, a lost network response says nothing about whether the money moved. An unknown outcome must be verified by the same stable reference before any retry — blind retries are how a recipient gets paid twice.

### E8. The cron splits the cycle's deposited salary, never the wallet balance
- **Why:** the wallet still holds prior-cycle leftovers. Splitting the whole wallet would re-offer old money to the rules and make percent rules compound month after month. The split base is the cycle's deposit amount, read back from the ledger (the `deposit:<user>:<cycle>` transaction), falling back to the wallet only when a cycle has no deposit. Found by review 2026-12-09; enforced in `cycle_deposit_amount` and pinned by tests.

---

## F. Scope cuts for the 5-day window

| Cut | What we did instead | Bring back when |
|---|---|---|
| Transfer retries | Refund immediately | Real provider integration |
| Reorder endpoint | Set priority on rule creation | Users complain about editing order |
| Edit and delete destinations | Create and list only | Early user feedback |
| Schedule endpoint | `pay_day` field on the user | Pay cycles vary by user |
| Extra history endpoints | Only `GET /ledger` and `GET /runs` | Clients need run detail pages |
| OTP and KYC | Skipped | Real money enters the picture |

Kept on purpose, even though it costs time: the double-entry ledger, idempotent runs, preview, and tests for the engine. These are the parts a money app can't safely skip.

---

## G. Open items

- ~~Exact cron selection query~~ — settled at build step 8 (2026-12-09): due = today's day-of-month >= pay_day (pay_day is capped at 28, so no short-month wrap-around exists) AND no `split_runs` row for the current cycle. The real double-run guard is the unique key, not the query.
- Confirm current Render settings (Postgres, cron job) at build step 10.

---

## H. Practices adopted from the earlier draft docs (2026-12-08)

Carried over from `docs/old_but_useful/` when the v1 plan was reviewed. Each is a practice, not new scope:

1. **Simulate endpoints are development-only**, gated by a `SIMULATION_ENABLED` environment variable. Their rule: never trust a client that merely claims a salary arrived — in this design the endpoint creates money out of nothing.
2. **The payment call never happens inside a database transaction** (E4).
3. **Ownership is re-checked on every query** (`WHERE id = %s AND user_id = %s`; 404 for someone else's resource) — a valid JWT proves who you are, not what you may touch.
4. **One consistent JSON error shape** with a machine-readable code (defined in Spec 7).
5. **Logging hygiene:** never log passwords, hashes, JWTs, secrets or full account numbers; mask account numbers to their last four digits in responses.
