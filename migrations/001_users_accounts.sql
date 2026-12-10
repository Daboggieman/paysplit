CREATE TABLE users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email TEXT NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash TEXT NOT NULL,
    pay_day SMALLINT NOT NULL CHECK (pay_day BETWEEN 1 AND 28),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE accounts (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL CHECK (kind IN ('wallet','pot','external','salary_source','in_transit')),
    -- explanation of thr account  unique index: wallet = the users spendasble balance available in paysplit(could be before and after the salary split consisting the salary and leftover),
    -- pot = the users internal savings account, 
    -- external = a users bank account not owned or managed by paysplit, 
    -- salary_source = the source of the users salary, 
    -- in_transit = the account that holds the money while it is being transferred to another user
    label TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Partial unique index: exactly ONE wallet, salary_source and in_transit per
-- user (the WHERE limits the index to those kinds), while pots and external
-- accounts stay unlimited. A plain UNIQUE (user_id, kind) would wrongly
-- forbid a second pot. No balance column anywhere: a balance is the SUM of
-- an account's ledger entries (003) — one source of truth, never drifts.
CREATE UNIQUE INDEX accounts_one_system_account_per_user
    ON accounts (user_id, kind)
    WHERE kind IN ('wallet','salary_source','in_transit');