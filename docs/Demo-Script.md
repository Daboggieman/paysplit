# PaySplit — 3–5 Minute Demo Script

A recording script that shows the key flows working end to end. Everything is copy-paste from [API-Examples.md](API-Examples.md); run against the live deployed URL (recommended — it proves the deployment deliverable) or localhost. Split the screen: browser (Swagger + Render dashboard) on one side, terminal on the other.

**Before recording:** ensure the deployed instance has `SIMULATION_ENABLED=true` temporarily for the demo (flip it back afterwards — say this OUT LOUD in the video; it demonstrates the safety gate).

---

### 0. (15s) What you're showing

Say: *"PaySplit is the backend that splits a salary automatically. I'll sign up a user, give them rules — 10% to savings, 100,000 to mother, 50,000 to brother, 200,000 to a savings pot — deposit a 600,000 salary, run the split, and inspect the money record. The web and mobile clients would consume exactly these endpoints."*

### 1. (20s) It's alive and documented

- Open `GET /health` in the browser → `{"status":"ok"}`.
- Open `/docs` → the auto-generated Swagger page (APIFlask). Scroll briefly: every endpoint documented, schemas included. Say: *"the OpenAPI spec is generated from the same code that validates requests — docs can't drift."*

### 2. (45s) Sign up + log in (auth)

- In Swagger or terminal: `POST /auth/signup` (email, password, pay_day 25). Point out the response carries the user AND their three system accounts — wallet, salary_source, in_transit.
- `POST /auth/login` → JWT. Try one wrong password first → `401 INVALID_CREDENTIALS`: *"one generic message whether the email exists or not — no user enumeration."*

### 3. (45s) Destinations + rules

- Create "Emergency pot" (pot) and "Mother" (external, simulated bank details). Point out the account number comes back masked: `****7890` — *"full numbers never leave the database."*
- Create the rules: 10% (1000 basis points) priority 1, fixed 100,000 priority 2, 50,000 priority 3, 200,000 priority 4.
- Try creating two rules with the same priority → `409`: *"the database makes the engine's order unambiguous."*

### 4. (30s) Preview — show the maths BEFORE money moves

`POST /rules/preview` with 600,000 (60,000,000 kobo). Walk the response: 60,000 + 100,000 + 50,000 + 200,000 = 410,000 allocated, **190,000 leftover**. Say: *"percentages are always off the full salary, rounding is always down — a preview shows exactly this, and nothing moved."*

### 5. (60s) The real run — the core flow

- `POST /simulate/deposit` 600,000 → wallet balance 600,000. Run it twice: *"credited:false — the idempotency key means a retry can't mint money twice."*
- `POST /simulate/run-split` → completed. Then **run it again** → `already_split`: *"one salary, one split per cycle — enforced by a database unique key, not by an if-statement."*
- `GET /wallet` → **190,000** left, pots funded.

### 6. (45s) The money record — the ledger

- `GET /ledger`: walk ONE transaction — e.g. the settle to Mother: `in_transit -100,000 / Mother +100,000`. Say: *"double-entry: every movement has two sides that cancel to zero; balances are derived from these entries, so they can never disagree with history; rows are append-only — corrections are new entries, never edits."*
- `GET /runs`: each rule's outcome with amounts and statuses.

### 7. (30s) Failure handling (the part money apps get wrong)

Show the refund path: with `PAYMENTS_FAIL_RATE=1.0`, run a fresh user's split → externals **fail**: allocations marked `failed`, money **back in the wallet** (`GET /wallet`), run status `completed_with_failures`. Say: *"money is never in the air: reserve, call, settle-or-refund — and no retries in v1, the failed rule is recorded honestly."*

### 8. (20s) Engineering story (close)

*"The split engine is a pure function with 12 tests including 300 randomized invariant checks; the ledger has its own law-tests (zero-sum, idempotency, rollback); every endpoint re-checks ownership. Full design decisions, database reference and the tool-choice writeup are in the repo's docs folder. Deployed on Render with a daily cron that runs the same orchestration code."*

---

**After recording:** set `SIMULATION_ENABLED=false` on the deployed instance again.
