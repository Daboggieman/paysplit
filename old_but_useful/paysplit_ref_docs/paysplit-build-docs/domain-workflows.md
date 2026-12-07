# 3. Domain concepts and business workflows

## 3.1 Core domain model

```mermaid
erDiagram
    USER ||--o{ BENEFICIARY : owns
    USER ||--o{ SPLIT_RULE : configures
    USER ||--o{ SALARY_EVENT : receives
    SALARY_EVENT ||--o{ ALLOCATION : produces
    SPLIT_RULE ||--o{ ALLOCATION : determines
    BENEFICIARY ||--o{ ALLOCATION : destination
    ALLOCATION ||--o{ TRANSFER : creates
    TRANSFER ||--o{ TRANSFER_ATTEMPT : records
    SALARY_EVENT ||--o{ JOURNAL_ENTRY : posts
    TRANSFER ||--o{ JOURNAL_ENTRY : posts
```

This is a conceptual model, not a final SQL schema. The implementation schema may introduce join tables, account tables, outbox records and provider-event tables.

## 3.2 User

A user is the authenticated owner of a PaySplit configuration. Every user-owned resource must carry an owner relationship and be checked on every read/update/delete.

**Why it matters:** A valid JWT must not let one user access another user's beneficiary, rules, salary event or transfer.

## 3.3 Beneficiary / destination

A beneficiary is where an allocation is intended to go. For the first version, this can be a Nigerian bank account represented by bank code, account number, display name and provider recipient code.

**Security:** Mask account numbers in normal API responses and logs. Encrypt sensitive account data at rest where feasible. Avoid returning full account details unnecessarily.

**Verification distinction:** Account-name enquiry / resolution is not the same as KYC, proof of account ownership, or proof that a transfer is authorized.

## 3.4 Split rule

A split rule contains at minimum:

- Owner (`user_id`)
- Destination (`beneficiary_id` or a supported savings destination)
- Rule type: `fixed` or `percentage`
- Value: integer kobo for fixed rules, basis points for percentage rules
- Priority
- Funding mode: `strict` or `flexible`
- Active flag
- Optional effective date/version metadata

Do not store percentage as a floating-point number. A basis-point integer is convenient: 10,000 basis points = 100%.

## 3.5 Salary event

A salary event is a normalized record of a qualifying deposit notification. It should include:

- Internal event ID
- User/source account
- Provider and external event/transaction ID
- Amount in kobo
- Currency
- Event/settlement timestamp
- Sender/reference/description fields if supplied
- Verification state
- Processing state
- Raw payload reference or securely stored payload, subject to data-minimization rules

A salary event must not be trusted merely because a client sends JSON saying “salary received.” In development, a protected test-only simulator can create clearly marked simulated events. In production, only a verified partner/provider event or an authorized bank-data connection should trigger real processing.

## 3.6 Allocation calculation

### Agreed rules

1. Use the original salary amount as the percentage basis.
2. Sort rules by user-defined priority.
3. For each rule, calculate its requested amount.
4. Apply Strict or Flexible behavior against the remaining available amount.
5. Never allocate more than the amount available.
6. Persist the complete allocation plan before initiating transfers.
7. A failed transfer does not cause the engine to redistribute the amount to a lower-priority rule automatically.

### Formula

Let:
- `S` = original salary in kobo
- `R_i` = requested amount for rule i
- `A_i` = amount allocated to rule i
- `B_i` = balance available immediately before rule i

For a fixed rule:

`R_i = fixed_amount_kobo`

For a percentage rule:

`R_i = round_policy(S × percentage_basis_points / 10,000)`

Then:

- Strict: `A_i = R_i` if `R_i <= B_i`, otherwise `A_i = 0`.
- Flexible: `A_i = min(R_i, B_i)`.
- Next balance: `B_(i+1) = B_i - A_i`.

### Example

Salary: ₦600,000 = 60,000,000 kobo.

| Priority | Rule | Requested | Mode | Allocated |
|---:|---|---:|---|---:|
| 1 | Parent | ₦100,000 | Strict | ₦100,000 |
| 2 | Sibling | ₦50,000 | Strict | ₦50,000 |
| 3 | Savings | 40% of salary = ₦240,000 | Flexible | ₦240,000 |
| 4 | Other destination | ₦100,000 | Flexible | ₦100,000 |
| | **Total** | **₦490,000** | | **₦490,000** |

If the available amount were only ₦400,000, the final flexible rule would receive ₦10,000 rather than ₦100,000. If a strict rule requests more than the remaining balance, it receives zero and later rules may still be considered.

### Diagram

```mermaid
flowchart TD
    Start([Salary event accepted]) --> Load[Load active rules for event date]
    Load --> Sort[Sort by priority]
    Sort --> Init[Set remaining = salary amount]
    Init --> Next{Another rule?}
    Next -- No --> Save[Persist allocation plan]
    Next -- Yes --> Calc[Calculate requested amount]
    Calc --> Mode{Strict or Flexible?}
    Mode -- Strict --> Enough{Remaining >= requested?}
    Enough -- Yes --> Full[Allocate full request]
    Enough -- No --> Skip[Allocate zero / mark skipped]
    Mode -- Flexible --> Partial[Allocate min(requested, remaining)]
    Full --> Reduce[Reduce remaining]
    Skip --> Next
    Partial --> Reduce
    Reduce --> Next
    Save --> End([Create transfer intents])
```

## 3.7 Percentage rounding

Use basis points for percentage input and integer arithmetic for the amount. The implementation must choose and test one rounding rule. Recommended initial rule: round down to the nearest kobo for each percentage calculation, avoiding allocation above the mathematically calculated amount. The unused fractional kobo remains unallocated.

Example:

`amount_kobo = salary_kobo * basis_points // 10_000`

This uses integer floor division. Do not use Python `float`.

## 3.8 Allocation snapshot

When processing a salary event, snapshot the exact rules and values used. If a user edits a rule after the salary event, the historical allocation must remain explainable.

Recommended fields on allocation:
- `split_rule_id`
- `rule_version` or copied rule values
- `requested_amount_kobo`
- `allocated_amount_kobo`
- `status` (`allocated`, `partial`, `skipped`, `cancelled`)
- `reason`
- `priority_at_execution`

## 3.9 Transfer lifecycle

A transfer is not complete merely because PaySplit sent an HTTP request.

```mermaid
stateDiagram-v2
    [*] --> planned
    planned --> queued: intent committed
    queued --> submitting: worker claims task
    submitting --> pending: provider accepted
    submitting --> failed: definite rejection
    submitting --> unknown: timeout / ambiguous response
    pending --> succeeded: verified success webhook
    pending --> failed: confirmed failure
    pending --> reversed: provider reversal
    unknown --> pending: provider confirms processing
    unknown --> succeeded: provider confirms success
    unknown --> failed: provider confirms failure
    failed --> retry_scheduled: retry eligible
    retry_scheduled --> queued: retry limit not reached
    failed --> manual_review: retries exhausted
    unknown --> manual_review: cannot establish outcome
    reversed --> manual_review: review/reconciliation required
```

Provider-specific states should be normalized into a small internal state model, while retaining the original provider status for audit.

### Retry rules

- Use a stable transfer reference for one logical transfer.
- Retry only when the provider confirms the previous attempt did not succeed or its API explicitly supports safe same-reference retry.
- For timeouts, query/verify by the same reference before resubmitting.
- Record each attempt separately.
- Apply bounded exponential backoff.
- After the configured retry limit, set `manual_review`.
- Never create a new reference for a retry of the same logical transfer unless the provider contract requires it and duplicate protection is established.

### Why no automatic redistribution?

If a transfer fails, PaySplit may not know whether the destination was credited, whether the provider reversed funds, or whether the transfer is still processing. Reassigning that allocation to another rule could over-allocate the salary or cause duplicate transfers. The amount stays associated with the original allocation until final reconciliation.

## 3.10 Webhook processing

```mermaid
flowchart TD
    Incoming[Incoming webhook] --> Raw[Read raw request bytes]
    Raw --> Sig[Verify provider signature]
    Sig -->|Invalid| Reject[Reject / log security event]
    Sig -->|Valid| Event[Normalize event]
    Event --> Duplicate{External event ID already seen?}
    Duplicate -->|Yes| Ack[Return successful acknowledgement]
    Duplicate -->|No| Persist[Persist event + durable job]
    Persist --> Ack
    Persist --> Worker[Worker processes event]
```

**Important implementation details:**
- Verify the signature using the raw body, not re-serialized JSON.
- Compare signatures safely.
- Store a unique key such as `(provider, external_event_id)`.
- Return a quick success response after durable persistence.
- Do not perform the split calculation or provider transfer synchronously inside the webhook request.
- Store enough metadata to investigate malformed or unexpected events without logging secrets.

## 3.11 Rule changes and cycle consistency

For the first version, define a clear cut-off: the rule set is snapshotted when the salary event is accepted for processing. A rule update after that point affects future salary events, not an already-created allocation plan.

This avoids a race where one worker sees half of an old rule set and half of a new one.
