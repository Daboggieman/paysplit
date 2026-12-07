# 4. Data model, PostgreSQL and financial ledger

## 4.1 Database principles

- PostgreSQL is the source of truth.
- Use foreign keys and unique constraints to enforce invariants.
- Store money in integer minor units.
- Use database transactions for multi-row financial state changes.
- Index frequently queried foreign keys, external references and status/time columns.
- Keep raw provider payloads only when needed, protect them, and minimize personal data.
- Never delete posted accounting entries to “fix” a transaction.

## 4.2 Suggested logical tables

This is a logical starting point. Confirm exact columns and constraints during schema implementation.

| Table | Purpose | Important fields / constraints |
|---|---|---|
| `users` | Account and authentication | `id`, email unique, `password_hash`, timestamps |
| `beneficiaries` | User destination bank accounts | `id`, `user_id`, bank code, encrypted/masked account data, provider recipient code |
| `split_rules` | User allocation instructions | `user_id`, beneficiary, type, amount/basis points, priority, funding mode, active |
| `salary_events` | Normalized incoming salary events | provider, external event ID, user, amount, currency, state; unique provider/event ID |
| `allocation_runs` | One calculation for one salary event | salary event unique, original salary, total allocated, remaining amount, state |
| `allocations` | Per-rule calculation result | run, rule snapshot, requested/allocated amount, status |
| `transfers` | Logical outgoing transfer | allocation, provider, reference unique, amount, normalized status |
| `transfer_attempts` | Each external API attempt | transfer, attempt number, request/response metadata, outcome |
| `ledger_accounts` | Chart of accounts | account code, account type, owner/context |
| `journal_entries` | One accounting event header | source type/id, posted state, timestamp |
| `journal_lines` | Debit/credit lines | journal, account, debit, credit; one side positive |
| `provider_events` | Received webhook deduplication/audit | provider, external event ID unique, event type |
| `outbox_events` | Durable asynchronous work | event type, payload/reference, status, retry metadata |
| `idempotency_keys` | Client-request deduplication where needed | user, key, endpoint, response reference |

## 4.3 Important constraints

Examples of invariants to enforce in SQL:

- Email is unique.
- `(provider, external_event_id)` is unique.
- One allocation run per salary event, unless an explicit version/reprocessing model is added.
- `(provider, transfer_reference)` is unique.
- One allocation per split rule per allocation run.
- Priority is unique per user among active rules, or tie-break order is explicitly deterministic.
- Amounts are non-negative.
- Journal line has either a debit or a credit, not both.
- Each posted journal entry balances: total debit = total credit. This aggregate rule may need to be checked in the ledger service or with a deferred constraint trigger; a simple row-level CHECK cannot enforce a sum across rows.

## 4.4 Raw SQL and Psycopg 3

Use parameter placeholders, not string formatting:

```python
cur.execute(
    "SELECT id, email FROM users WHERE email = %s",
    (email,),
)
```

Do not do:

```python
# Unsafe: do not interpolate user-controlled values into SQL.
query = f"SELECT * FROM users WHERE email = '{email}'"
```

Use transaction/context management so exceptions roll back changes and connections/cursors are returned correctly. Do not keep one global database connection shared across concurrent requests or workers.

## 4.5 Money representation

NGN has two decimal places. Store the smallest unit:

- ₦1 = 100 kobo
- ₦100,000 = 10,000,000 kobo

Use:
- Python: `int`
- PostgreSQL: `BIGINT`
- API input/output: clearly named integer minor-unit fields or decimal string fields with an explicit conversion boundary.

For internal APIs, prefer explicit fields such as `amount_kobo`. If an external client sends a naira decimal string, parse it with `Decimal`, validate no more than two decimal places, then convert to kobo. Never parse money with `float`.

## 4.6 Double-entry ledger explained

A ledger records the accounting effect of events. Every posted journal entry must balance:

`sum(debits) = sum(credits)`

A debit is not inherently “money leaving” and a credit is not inherently “money arriving.” Their meaning depends on account type and normal balance.

### Conceptual account categories

| Account type | Typical normal balance |
|---|---|
| Asset | Debit |
| Expense | Debit |
| Liability | Credit |
| Equity | Credit |
| Revenue | Credit |

### Important product boundary

Because PaySplit is designed as a direct-transfer orchestrator, do not automatically invent a “PaySplit customer wallet cash” asset. If PaySplit never controls the customer's source funds, its ledger should not claim that it does. The final chart of accounts depends on the actual bank/provider settlement and legal model.

### Illustrative journal pattern

Suppose a trusted source confirms that ₦100,000 has been received into the user's bank account, and PaySplit creates an obligation/instruction to transfer ₦20,000 to a beneficiary. The correct accounting depends on whether PaySplit or its partner controls funds, whether a debit mandate exists, and whether the amount has actually been debited. The documentation should therefore distinguish:
1. **Observed event** — an external bank deposit was reported.
2. **Allocation intent** — PaySplit calculated ₦20,000 for a destination.
3. **Transfer initiation** — provider accepted a request.
4. **Settlement confirmation** — provider confirms final outcome.
5. **Reversal** — a previously expected transfer is returned.

Do not post a settled cash movement at step 2 or step 3. The production accounting entries must be designed with the actual settlement partner's accounting and compliance model.

## 4.7 Immutable journal entries

Once a journal entry is posted:
- Do not edit or delete its lines.
- If it is wrong, post a reversal entry referencing the original.
- Post a corrected entry separately.
- Keep the external reference and source event on the journal header.

This makes audit history explainable.

## 4.8 Database transaction boundaries

A salary processing transaction should atomically:
1. Lock/claim the salary event for processing.
2. Confirm no allocation run already exists.
3. Snapshot active rules.
4. Calculate allocations.
5. Insert allocation run and allocation rows.
6. Insert transfer intents.
7. Insert ledger records appropriate to the current accounting stage.
8. Mark event state and create outbox work.

Do not hold a database transaction open while making a slow external HTTP request. Commit durable intent first; call the provider outside the transaction; then persist the provider result in a new transaction.

## 4.9 Concurrency and race conditions

Two salary webhooks may arrive close together; a provider may retry; Celery may execute the same task twice. Use:
- Unique constraints for provider event IDs and transfer references.
- `SELECT ... FOR UPDATE` when claiming event/run rows.
- Conditional state updates (for example, update only if state is `queued`).
- Idempotent task functions.
- A unique allocation run per salary event.
- A deterministic rule snapshot.

Do not rely on “check then insert” in application code alone. Two workers can both pass the check before either inserts; the database constraint is the final guard.

## 4.10 Reconciliation

Reconciliation compares internal transfer records with provider-side final statuses and, when available, bank-side settlement records.

At minimum:
- Find transfers stuck in `pending` or `unknown` beyond a threshold.
- Fetch provider status by stable reference.
- Update normalized state.
- Detect provider events with no matching local transfer.
- Detect local transfers with no provider reference.
- Escalate unresolved differences for manual review.

Reconciliation is not optional for a real financial product. It is a prototype-friendly job to build early in a minimal form.
