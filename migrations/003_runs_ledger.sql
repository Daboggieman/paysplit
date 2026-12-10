-- 003: runs and ledger
-- =====================
-- The double-split guard, what the engine decided, and the append-only
-- money record. Written by the run service (build step 8) and the ledger
-- service (build step 6). NEVER updated or deleted once written.

CREATE TABLE split_runs (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          BIGINT NOT NULL REFERENCES users(id),
    cycle_key        TEXT NOT NULL,
    -- The salary being split, in kobo.
    deposit_amount   BIGINT NOT NULL CHECK (deposit_amount > 0),
    -- Filled in when the run finishes: unallocated money that stayed in the wallet.
    leftover_amount  BIGINT NOT NULL DEFAULT 0 CHECK (leftover_amount >= 0),
    status           TEXT NOT NULL DEFAULT 'running'
                     CHECK (status IN ('running','completed','completed_with_failures')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at      TIMESTAMPTZ,
    -- THE double-split guard: one run per user per pay cycle, enforced by
    -- the database itself. A crashed or repeated cron hit is stopped here.
    UNIQUE (user_id, cycle_key)
);

CREATE TABLE split_run_allocations (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id          BIGINT NOT NULL REFERENCES split_runs(id),
    rule_id         BIGINT NOT NULL REFERENCES split_rules(id),
    -- Copied from the rule AT RUN TIME (a mini snapshot): if the rule is
    -- later edited or deactivated, this row still says which destination
    -- the money was decided for back then.
    destination_id  BIGINT NOT NULL REFERENCES destinations(id),
    -- Kobo. 0 when the rule was skipped.
    amount          BIGINT NOT NULL CHECK (amount >= 0),
    status          TEXT NOT NULL CHECK (status IN ('skipped','completed','failed')),
    reason          TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, rule_id)
);

CREATE TABLE ledger_transactions (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id          BIGINT NOT NULL REFERENCES users(id),
    run_id           BIGINT REFERENCES split_runs(id),
    -- Ties reserve, settle and refund movements back to one rule's allocation.
    allocation_id    BIGINT REFERENCES split_run_allocations(id),
    kind             TEXT NOT NULL
                     CHECK (kind IN ('deposit','pot_transfer','reserve','settle','refund')),
    -- THE idempotency guard on money movements: the same key can never be
    -- posted twice (e.g. run:1:alloc:2:reserve).
    idempotency_key  TEXT NOT NULL UNIQUE,
    description      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ledger_entries (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transaction_id  BIGINT NOT NULL REFERENCES ledger_transactions(id),
    account_id      BIGINT NOT NULL REFERENCES accounts(id),
    -- Signed kobo: negative = out of the account, positive = into it.
    -- The CHECK bans zero-amount rows: a movement that moves nothing is
    -- not a movement (the engine never reports a 0 "funded" allocation).
    amount          BIGINT NOT NULL CHECK (amount <> 0),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ledger_entries_account_idx     ON ledger_entries (account_id);
CREATE INDEX ledger_entries_transaction_idx ON ledger_entries (transaction_id);
CREATE INDEX ledger_transactions_user_idx   ON ledger_transactions (user_id, created_at DESC);