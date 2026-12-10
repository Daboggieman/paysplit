# PaySplit: Project Plan

PaySplit is a fintech backend (API plus engine) that automatically routes a user's incoming salary into multiple destinations (savings and transfers to other people) based on rules the user defines, executed every pay cycle, with a clear record of every movement.

**Mandate:** build the backend only. A secure, documented, deployed API plus the core logic: verification, the split engine, the money record (ledger), scheduling, and payments. Separate web and mobile clients consume it. No UI.

**Worked example (used throughout):** salary 600,000 per month. Rules: 10% to one destination, 100,000 to mother, 50,000 to brother, 200,000 to savings. The rules total 410,000, so 190,000 is left over and stays in the user's wallet.

---

## 1. Stack

| Layer | Choice | Your familiarity |
|---|---|---|
| Language | Python | Know it |
| API framework | Flask + **APIFlask** (auto docs and request validation) | Flask is new, simplest option you picked |
| Database | **PostgreSQL** | New; you chose to learn it (you know MySQL, so SQL carries over) |
| DB access | Raw SQL with **psycopg** and plain `.sql` migration files | Default suggestion; not yet explicitly confirmed. SQLAlchemy is the alternative |
| Auth | Password hashing (`werkzeug.security`) + **JWT** (`Flask-JWT-Extended`) | New |
| Scheduling | **cron** running a plain Python script | New |
| Payments | **Simulated** payment module (no real provider) | n/a |
| Tests | **pytest** | Used a bit |
| Packaging and deploy | **Docker** on **Render** (managed Postgres plus a scheduled job) | Know both |

Parked for later (not in v1): OTP verification, KYC, real payment providers (for example Paystack, Flutterwave), multiple rule sets per user, flexible (partial) funding for rules.

---

## 2. Key decisions

**Engine rules**
- Money is stored as whole **kobo** integers (`BIGINT`). Never floats.
- Percentages are stored as **basis points** (10% = 1000).
- Percentages are calculated on the **full salary**, not on what's left.
- Fractions of a kobo are **rounded down**; the lost fraction stays in the wallet.
- Rules are paid in **priority order**, top-down, until the money runs out. A rule that can't be fully funded is skipped and logged.
- **Leftover** (unallocated money) stays in the user's PaySplit wallet.
- **One salary and one rule set per user.**

**Destinations**
- **Internal pot**: a ledger account owned by the user. Moves instantly, cannot fail.
- **External**: goes through the simulated payments module, which can succeed or fail.

**Money record**
- **Double-entry, append-only ledger.** Every movement writes two rows (out of one account, into another). All entries in a transaction sum to zero. Corrections are new rows, never edits or deletes.

**Failure handling (external transfers only)**
1. Reserve: move the amount from the wallet to an "in transit" account.
2. Send via the simulated payment module.
3. Settle: on success, move from in transit to the destination. On failure, **refund to the wallet immediately** and mark the rule as failed (no retries in v1).

**Salary arrival (simulated)**
- A deposit endpoint fake-credits a user's wallet, and it can also be triggered manually. Both are development-only, gated by an environment variable (see Spec 4).

**Idempotency**
- `split_runs` has a unique key on (user, cycle). The same salary can never be split twice.

---

## 3. Scope for 3 to 5 days

**Cut from the full plan**
- Retries on failed transfers (immediate refund instead)
- Reorder endpoint (priority is set when a rule is created)
- Edit and delete for destinations (create and list only; rules get create, list, delete)
- Schedule endpoint (pay day is a field on the user, set at signup)
- Extra history endpoints (only `GET /ledger` and `GET /runs`)

**Stays**
- Auth, the split engine with tests, the double-entry ledger, wallet, simulated deposit, run-split plus cron script, preview, APIFlask docs, Render deploy.

**If you fall behind:** the first thing to drop is double-entry in favor of a simple one-row-per-movement ledger.

---

## 4. Build order

1. **Skeleton**: Flask + APIFlask, Docker, local Postgres, `/health`, pytest set up.
2. **Split engine as a pure function**: salary and rules in, amounts out, no database. Heavy tests: percent, fixed, priority, rounding, not enough salary.
3. **Database tables and migrations** (plain `.sql` files).
4. **Auth**: signup, login, JWT.
5. **Destinations and rules endpoints**, including preview.
6. **Ledger**: double-entry writes with the zero-sum check.
7. **Simulated payments**: reserve, send, settle or refund.
8. **Run-split orchestration**: the idempotent run, simulate-deposit endpoint, cron script.
9. **History endpoints**: `GET /ledger`, `GET /runs`.
10. **Deploy on Render**: Postgres, API, scheduled job.
11. **Hardening and docs polish.**

The engine comes before the database on purpose: it's where a bug costs the most, and it's the easiest part to test in isolation.

### Rough 5-day shape

| Day | Work |
|---|---|
| 1 | Skeleton, split engine, tests |
| 2 | Database and auth |
| 3 | Destinations, rules, ledger |
| 4 | Simulated payments, run-split, cron script |
| 5 | History endpoints, deploy, docs |

---

## 5. New things to learn (in the order you'll hit them)

1. Flask and APIFlask basics (routes, schemas)
2. PostgreSQL specifics (data types, transactions, `psycopg`)
3. Password hashing and JWT
4. cron and running a script on a schedule (Render cron job)
5. Double-entry ledger idea (every movement has two sides, all sums to zero)
