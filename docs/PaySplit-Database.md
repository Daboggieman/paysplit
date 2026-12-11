# PaySplit: Database Reference

---

## 1. Table overview

| # | Table | Purpose | Written by |
|---|---|---|---|
| 1 | `users` | Login identity and pay day | Auth |
| 2 | `accounts` | Every place money can sit (wallet, pots, outside destinations, system accounts) | Signup, destinations |
| 3 | `destinations` | The user's saved recipients | Destinations API |
| 4 | `split_rules` | The rules the engine applies | Rules API |
| 5 | `split_runs` | One row per user per pay cycle (the double-split guard) | Run service |
| 6 | `split_run_allocations` | What the engine decided for each rule in a run, and what happened | Run service |
| 7 | `ledger_transactions` | One row per money movement | Ledger service |
| 8 | `ledger_entries` | The two (or more) sides of each movement | Ledger service |
| 9 | `kyc_verifications` **(KYC, proposed)** | Identity verification attempts | KYC service |
| 10 | `schema_migrations` | Which migration files have already run | `migrate.py` |

---

## 2. Relationships

```mermaid
erDiagram
    USERS ||--o{ ACCOUNTS : owns
    USERS ||--o{ DESTINATIONS : saves
    USERS ||--o{ SPLIT_RULES : defines
    USERS ||--o{ SPLIT_RUNS : has
    USERS ||--o{ KYC_VERIFICATIONS : submits
    USERS ||--o{ LEDGER_TRANSACTIONS : "is owner of"
    ACCOUNTS ||--o| DESTINATIONS : "backs (1 to 1)"
    DESTINATIONS ||--o{ SPLIT_RULES : "target of"
    SPLIT_RUNS ||--o{ SPLIT_RUN_ALLOCATIONS : contains
    SPLIT_RULES ||--o{ SPLIT_RUN_ALLOCATIONS : "decided for"
    SPLIT_RUNS ||--o{ LEDGER_TRANSACTIONS : produces
    SPLIT_RUN_ALLOCATIONS ||--o{ LEDGER_TRANSACTIONS : "reserve / settle / refund"
    LEDGER_TRANSACTIONS ||--|{ LEDGER_ENTRIES : contains
    ACCOUNTS ||--o{ LEDGER_ENTRIES : "money in / out"
```
---

## 3. Tables(with details)

### 3.1 users

Who can log in, and when their salary cycle runs.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| email | TEXT | no | | UNIQUE, must equal lower(email) | Stored lowercase so "A@x.com" and "a@x.com" are one user |
| password_hash | TEXT | no | | | Output of the hashing function, never the password |
| pay_day | SMALLINT | no | | 1 to 28 | Capped at 28 so every month has that day |
| first_name | TEXT | yes | | | **(KYC, proposed)** for name matching |
| last_name | TEXT | yes | | | **(KYC, proposed)** |
| date_of_birth | DATE | yes | | | **(KYC, proposed)** |
| kyc_status | TEXT | no | 'unverified' | unverified, pending, verified, rejected | **(KYC, proposed)** |
| created_at | TIMESTAMPTZ | no | now() | | |

Created together with the user's three system accounts (see 4.2) in one database transaction.

### 3.2 `accounts`

A ledger account is any place money can be. Every ledger entry points at one.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | |
| kind | TEXT | no | | wallet, pot, external, salary_source, in_transit | See table below |
| label | TEXT | no | | | "Wallet", "Mother", "Emergency pot" |
| created_at | TIMESTAMPTZ | no | now() | | |

Unique index: `(user_id, kind)` where kind is `wallet`, `salary_source` or `in_transit`. A user gets exactly one of each, and any number of pots and external accounts.

| Kind | Meaning | Normal balance |
|---|---|---|
| wallet | The user's spendable PaySplit balance (where leftover sits) | positive |
| pot | An internal savings pot | positive |
| external | An outside recipient (simulated bank account) | positive (money that went there) |
| salary_source | "The outside world" that deposits come from | negative (mirror of all deposits) |
| in_transit | Money reserved for an external transfer that hasn't settled | 0 when nothing is in flight |

### 3.3 `destinations`

The user's saved recipients. Each destination is backed by exactly one account.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | |
| label | TEXT | no | | | "Mother", "Savings" |
| kind | TEXT | no | | pot or external | |
| account_id | BIGINT | no | | FK to accounts, UNIQUE | The ledger account behind this destination |
| bank_name | TEXT | yes | | | External only (simulated) |
| account_number | TEXT | yes | | | External only (simulated) |
| account_name | TEXT | yes | | | External only (simulated) |
| active | BOOLEAN | no | true | | Soft delete |
| created_at | TIMESTAMPTZ | no | now() | | |

Check constraint: an `external` destination must have all three bank fields; a `pot` must have none.

### 3.4 `split_rules`

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | |
| destination_id | BIGINT | no | | FK to destinations | |
| type | TEXT | no | | percent or fixed | |
| value | BIGINT | no | | > 0; if percent, <= 10000 | Basis points for percent, kobo for fixed |
| priority | INTEGER | no | | >= 1 | Lower number is paid first |
| active | BOOLEAN | no | true | | `DELETE /rules/{id}` sets this to false |
| created_at | TIMESTAMPTZ | no | now() | | |

Unique index: `(user_id, priority)` where `active`. Two active rules can't share a priority, which keeps the engine's order unambiguous.

### 3.5 `split_runs`

One row per user per pay cycle. Its unique key is the main protection against splitting the same salary twice.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | |
| cycle_key | TEXT | no | | | e.g. `2026-12` |
| deposit_amount | BIGINT | no | | > 0 | The salary being split, in kobo |
| leftover_amount | BIGINT | no | 0 | >= 0 | Filled in when the run finishes |
| status | TEXT | no | 'running' | running, completed, completed_with_failures | |
| created_at | TIMESTAMPTZ | no | now() | | |
| finished_at | TIMESTAMPTZ | yes | | | |

Constraint: **UNIQUE (user_id, cycle_key)**.

### 3.6 `split_run_allocations`

What the engine decided for each rule in a run, and how it ended. This is what makes "which rules were skipped or failed this month?" answerable.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| run_id | BIGINT | no | | FK to split_runs | |
| rule_id | BIGINT | no | | FK to split_rules | |
| destination_id | BIGINT | no | | FK to destinations | Copied from the rule at run time |
| amount | BIGINT | no | | >= 0 | Kobo. 0 when skipped |
| status | TEXT | no | | skipped, completed, failed | |
| reason | TEXT | yes | | | "not enough balance", "transfer failed" |
| created_at | TIMESTAMPTZ | no | now() | | |

Constraint: UNIQUE (run_id, rule_id).

### 3.7 `ledger_transactions`

One row per money movement. The header; the amounts live in `ledger_entries`.

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | Lets `GET /ledger` filter by user |
| run_id | BIGINT | yes | | FK to split_runs | Null for plain deposits |
| allocation_id | BIGINT | yes | | FK to split_run_allocations | Ties reserve, settle and refund to one rule |
| kind | TEXT | no | | deposit, pot_transfer, reserve, settle, refund | |
| idempotency_key | TEXT | no | | UNIQUE | Posting the same key twice is rejected |
| description | TEXT | yes | | | Human-readable note |
| created_at | TIMESTAMPTZ | no | now() | | |

### 3.8 `ledger_entries`

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| transaction_id | BIGINT | no | | FK to ledger_transactions | |
| account_id | BIGINT | no | | FK to accounts | |
| amount | BIGINT | no | | <> 0 | Signed kobo: negative = out, positive = in |
| created_at | TIMESTAMPTZ | no | now() | | |

Indexes: `(account_id)` for balances, `(transaction_id)` for loading one transaction.

**The golden rule:** the entries of one transaction add up to exactly zero. A balance is `SUM(amount)` over an account's entries.

### 3.9 `kyc_verifications` (KYC, proposed)

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| id | BIGINT | no | identity | PK | |
| user_id | BIGINT | no | | FK to users | |
| id_type | TEXT | no | | BVN or NIN | |
| id_hash | TEXT | no | | UNIQUE with id_type | Keyed hash (HMAC) of the number. Never the raw number |
| id_last4 | TEXT | no | | | Last four digits, display only |
| provider | TEXT | no | | | "mock" for now |
| provider_ref | TEXT | yes | | | Provider's reference for the check |
| status | TEXT | no | | pending, verified, rejected | |
| reason | TEXT | yes | | | "name mismatch", "not found" |
| created_at | TIMESTAMPTZ | no | now() | | |

The unique key on `(id_type, id_hash)` means one BVN or NIN can verify only one account.

### 3.10 `schema_migrations`

| Column | Type | Null? | Default | Constraints | Notes |
|---|---|---|---|---|---|
| filename | TEXT | no | | PK | e.g. `001_users_accounts.sql` |
| applied_at | TIMESTAMPTZ | no | now() | | |

---

## 4. Worked example: 600,000 salary, row by row

User Ada signs up with pay day 25. Rules (priority order): 10% to "Emergency pot", 100,000 to Mother, 50,000 to Brother, 200,000 to "Savings pot". Mother and Brother are external; both transfers succeed. All amounts below are **kobo** (naira in brackets).

**users**

| id | email | pay_day |
|---|---|---|
| 1 | ada@example.com | 25 |

**accounts**

| id | user_id | kind | label |
|---|---|---|---|
| 1 | 1 | wallet | Wallet |
| 2 | 1 | salary_source | Salary source |
| 3 | 1 | in_transit | In transit |
| 4 | 1 | pot | Emergency pot |
| 5 | 1 | external | Mother |
| 6 | 1 | external | Brother |
| 7 | 1 | pot | Savings pot |

**destinations**

| id | user_id | label | kind | account_id |
|---|---|---|---|---|
| 1 | 1 | Emergency pot | pot | 4 |
| 2 | 1 | Mother | external | 5 |
| 3 | 1 | Brother | external | 6 |
| 4 | 1 | Savings pot | pot | 7 |

(Mother and Brother also carry simulated bank details.)

**split_rules**

| id | destination_id | type | value | priority |
|---|---|---|---|---|
| 1 | 1 | percent | 1000 (10%) | 1 |
| 2 | 2 | fixed | 10000000 (100,000) | 2 |
| 3 | 3 | fixed | 5000000 (50,000) | 3 |
| 4 | 4 | fixed | 20000000 (200,000) | 4 |

**split_runs**

| id | user_id | cycle_key | deposit_amount | leftover_amount | status |
|---|---|---|---|---|---|
| 1 | 1 | 2026-12 | 60000000 (600,000) | 19000000 (190,000) | completed |

**split_run_allocations**

| id | run_id | rule_id | destination_id | amount | status |
|---|---|---|---|---|---|
| 1 | 1 | 1 | 1 | 6000000 (60,000) | completed |
| 2 | 1 | 2 | 2 | 10000000 (100,000) | completed |
| 3 | 1 | 3 | 3 | 5000000 (50,000) | completed |
| 4 | 1 | 4 | 4 | 20000000 (200,000) | completed |

**ledger_transactions**

| id | run_id | allocation_id | kind | idempotency_key |
|---|---|---|---|---|
| 1 | | | deposit | deposit:1:2026-12 |
| 2 | 1 | 1 | pot_transfer | run:1:alloc:1:pot |
| 3 | 1 | 2 | reserve | run:1:alloc:2:reserve |
| 4 | 1 | 2 | settle | run:1:alloc:2:settle |
| 5 | 1 | 3 | reserve | run:1:alloc:3:reserve |
| 6 | 1 | 3 | settle | run:1:alloc:3:settle |
| 7 | 1 | 4 | pot_transfer | run:1:alloc:4:pot |

(The run row for the deposit can be created first or the deposit can be linked after; either way its key is unique.)

**ledger_entries** (every transaction sums to zero)

| id | transaction_id | account | amount |
|---|---|---|---|
| 1 | 1 | salary_source (2) | -60000000 |
| 2 | 1 | wallet (1) | +60000000 |
| 3 | 2 | wallet (1) | -6000000 |
| 4 | 2 | Emergency pot (4) | +6000000 |
| 5 | 3 | wallet (1) | -10000000 |
| 6 | 3 | in_transit (3) | +10000000 |
| 7 | 4 | in_transit (3) | -10000000 |
| 8 | 4 | Mother (5) | +10000000 |
| 9 | 5 | wallet (1) | -5000000 |
| 10 | 5 | in_transit (3) | +5000000 |
| 11 | 6 | in_transit (3) | -5000000 |
| 12 | 6 | Brother (6) | +5000000 |
| 13 | 7 | wallet (1) | -20000000 |
| 14 | 7 | Savings pot (7) | +20000000 |

**Resulting balances** (sum of entries per account)

| Account | Balance (kobo) | In naira |
|---|---|---|
| Wallet | 19,000,000 | 190,000 (the leftover) |
| Salary source | -60,000,000 | -600,000 |
| In transit | 0 | 0 |
| Emergency pot | 6,000,000 | 60,000 |
| Mother | 10,000,000 | 100,000 |
| Brother | 5,000,000 | 50,000 |
| Savings pot | 20,000,000 | 200,000 |
| **Total** | **0** | **0** |

**What a failure looks like:** if Mother's transfer failed, transaction 4 would be a `refund` instead (in_transit -10,000,000, wallet +10,000,000), allocation 2 would be `failed`, the wallet would end at 29,000,000 (290,000), and the run status would be `completed_with_failures`.

---

## 5. Rules enforced in code, not in the database

The database can't easily check these, so the services do, and the tests prove them:

1. Each ledger transaction's entries sum to zero.
2. A transaction's entries are all written in one database transaction (all or nothing).
3. The wallet balance can't go negative from a split (the engine never allocates more than the deposit).
4. The sum of percent rules is not required to be 100%, but each percent must be 1 to 10000.
5. `pot` destinations never go through the payments module.
6. Only `ledger/service.py` inserts into `ledger_transactions` or `ledger_entries`.

An optional extra later: a deferred constraint trigger in Postgres that enforces rule 1 inside the database itself.

---

## 6. Useful queries

**Balance of one account**

```sql
SELECT COALESCE(SUM(amount), 0) AS balance_kobo
FROM ledger_entries
WHERE account_id = %s;
```

**All balances for a user** (wallet, pots, destinations, system accounts)

```sql
SELECT a.id, a.kind, a.label, COALESCE(SUM(e.amount), 0) AS balance_kobo
FROM accounts a
LEFT JOIN ledger_entries e ON e.account_id = a.id
WHERE a.user_id = %s
GROUP BY a.id, a.kind, a.label
ORDER BY a.id;
```

**Find any broken transaction** (should always return zero rows)

```sql
SELECT transaction_id, SUM(amount) AS total
FROM ledger_entries
GROUP BY transaction_id
HAVING SUM(amount) <> 0;
```

**Whole-ledger check per user** (should always be 0)

```sql
SELECT t.user_id, SUM(e.amount) AS total
FROM ledger_entries e
JOIN ledger_transactions t ON t.id = e.transaction_id
GROUP BY t.user_id
HAVING SUM(e.amount) <> 0;
```

**A user's ledger history, newest first, paginated**

```sql
SELECT t.id, t.kind, t.description, t.created_at,
       a.label AS account, e.amount
FROM ledger_transactions t
JOIN ledger_entries e ON e.transaction_id = t.id
JOIN accounts a ON a.id = e.account_id
WHERE t.user_id = %s
ORDER BY t.created_at DESC, t.id DESC
LIMIT %s OFFSET %s;
```

**A run with its allocations**

```sql
SELECT r.cycle_key, r.deposit_amount, r.leftover_amount, r.status,
       d.label AS destination, al.amount, al.status, al.reason
FROM split_runs r
JOIN split_run_allocations al ON al.run_id = r.id
JOIN destinations d ON d.id = al.destination_id
WHERE r.id = %s
ORDER BY al.id;
```

**Has this cycle already been split?** (the double-split guard, in query form)

```sql
SELECT 1 FROM split_runs WHERE user_id = %s AND cycle_key = %s;
```

(In the real code, rely on the unique constraint: insert, and treat a unique-violation error as "already split".)

**Active rules in priority order**

```sql
SELECT id, destination_id, type, value, priority
FROM split_rules
WHERE user_id = %s AND active
ORDER BY priority;
```

---

## 7. Postgres help for MySQL users (added for myself)

| Topic | MySQL | Postgres |
|---|---|---|
| Auto ID | `AUTO_INCREMENT` | `GENERATED ALWAYS AS IDENTITY` |
| Get the new row's ID | `LAST_INSERT_ID()` | Add `RETURNING id` to the INSERT |
| Boolean | `TINYINT(1)` | real `BOOLEAN` with `true` / `false` |
| Text | `VARCHAR(n)`, `TEXT` | `TEXT` is fine and just as fast |
| Timestamps | `DATETIME`, `TIMESTAMP` | `TIMESTAMPTZ` (stores UTC, converts on display) |
| Identifier quoting | backticks | double quotes (and avoid needing them by using snake_case) |
| Case sensitivity | often case-insensitive text comparison | text comparison is case-sensitive; use `lower()` or `ILIKE` |
| Upsert | `ON DUPLICATE KEY UPDATE` | `ON CONFLICT (...) DO UPDATE` or `DO NOTHING` |
| Partial indexes | not available | `CREATE UNIQUE INDEX ... WHERE condition` (we use these) |
| Multiple statements | often fine | psycopg runs one statement per `execute()` |
| Transactions | autocommit common | psycopg opens a transaction automatically; commit explicitly, or use `with conn:` |

**psycopg placeholders:** always `%s`, never string formatting.

```python
cur.execute("SELECT * FROM users WHERE email = %s", (email,))   # safe
# never: cur.execute(f"SELECT * FROM users WHERE email = '{email}'")  # SQL injection
```

**Inserting and getting the ID back**

```python
cur.execute(
    "INSERT INTO users (email, password_hash, pay_day) VALUES (%s, %s, %s) RETURNING id",
    (email, password_hash, pay_day),
)
user_id = cur.fetchone()[0]
```

**Handling the double-split guard**

```python
from psycopg import errors
try:
    cur.execute("INSERT INTO split_runs (user_id, cycle_key, deposit_amount) VALUES (%s, %s, %s)", (...))
except errors.UniqueViolation:
    # this cycle was already split: stop, nothing to do
    ...
```

**Handy `psql` commands** (inside the Postgres container)

| Command | Does |
|---|---|
| `\dt` | list tables |
| `\d table_name` | show a table's columns, indexes, constraints |
| `\di` | list indexes |
| `\x` | toggle expanded output (easier reading of wide rows) |
| `\q` | quit |

Run `psql` inside the Docker Postgres container with `docker compose exec db psql -U <user> -d paysplit` (adjust service and user names to match your compose file).

---
```sql
-- KYC (proposed) ---------------------------------------------------------

CREATE TABLE kyc_verifications (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id       BIGINT NOT NULL REFERENCES users(id),
    id_type       TEXT NOT NULL CHECK (id_type IN ('BVN','NIN')),
    id_hash       TEXT NOT NULL,
    id_last4      TEXT NOT NULL,
    provider      TEXT NOT NULL,
    provider_ref  TEXT,
    status        TEXT NOT NULL CHECK (status IN ('pending','verified','rejected')),
    reason        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id_type, id_hash)
);

-- Migration bookkeeping --------------------------------------------------

CREATE TABLE schema_migrations (
    filename    TEXT PRIMARY KEY,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**Order matters:** tables that others point at (`users`, `accounts`, `destinations`, `split_rules`, `split_runs`, `split_run_allocations`, `ledger_transactions`) must be created before the tables that reference them.
