-- 002: destinations and rules
-- ============================
-- The user's saved recipients and the rules the engine applies.
-- Created by the destinations/rules API (build step 5). Deleting is soft:
-- history (003) must keep pointing at things that existed.

CREATE TABLE destinations (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id),
    label           TEXT NOT NULL,
    kind            TEXT NOT NULL CHECK (kind IN ('pot','external')),
    account_id      BIGINT NOT NULL UNIQUE REFERENCES accounts(id),
    -- Simulated bank details, external only. The CHECK below enforces the
    -- business rule in the database: an external destination must carry all
    -- three bank fields; a pot must carry none.
    bank_name       TEXT,
    account_number  TEXT,
    account_name    TEXT,
    active          BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT destinations_bank_fields CHECK (
        (kind = 'external'
            AND bank_name IS NOT NULL
            AND account_number IS NOT NULL
            AND account_name IS NOT NULL)
        OR
        (kind = 'pot'
            AND bank_name IS NULL
            AND account_number IS NULL
            AND account_name IS NULL)
    )
);

CREATE TABLE split_rules (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id         BIGINT NOT NULL REFERENCES users(id),
    destination_id  BIGINT NOT NULL REFERENCES destinations(id),
    type            TEXT NOT NULL CHECK (type IN ('percent','fixed')),
    -- Basis points for percent (10% = 1000), kobo for fixed. The second
    -- CHECK keeps percent values within 1..100%.
    value           BIGINT NOT NULL CHECK (value > 0),
    priority        INTEGER NOT NULL CHECK (priority >= 1),
    active          BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT split_rules_percent_range CHECK (type <> 'percent' OR value <= 10000)
);

-- Partial unique index: two ACTIVE rules of one user can never share a
-- priority, so the engine's order is unambiguous by construction. Inactive
-- (deleted) rules may keep their old priority — history stays explainable.
CREATE UNIQUE INDEX split_rules_unique_active_priority
    ON split_rules (user_id, priority)
    WHERE active;