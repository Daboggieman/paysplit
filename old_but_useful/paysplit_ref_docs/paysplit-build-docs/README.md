# PaySplit — Build Documentation

**Document purpose:** the implementation reference for the PaySplit backend  
**Version:** 1.0 — 7 December 2026  
**Status:** planning decisions consolidated; provider and regulatory dependencies remain open

PaySplit is a backend-only financial automation API. It lets a user define how eligible salary income should be allocated to savings and beneficiary bank accounts. When a qualifying salary event is received, PaySplit calculates allocations, creates auditable financial records, and coordinates outgoing transfers through a payment-provider adapter.

This documentation records the agreed decisions, explains the concepts behind them, describes why they matter, and identifies foreseeable implementation and operational issues.

> **Important scope boundary:** Paystack Test Mode can exercise Paystack's own test transfer workflow, but Paystack transfers are funded from the Paystack integration balance. It does not, by itself, provide permission to monitor arbitrary deposits in a user's existing bank account or debit that bank account. The first prototype must therefore simulate/submit a trusted salary event or integrate a separate bank-data/open-banking provider. Do not describe the prototype as a complete live salary-sweeping product.

## Document map

| Document | Purpose |
|---|---|
| [Architecture](architecture.md) | System components, boundaries, request/event flows and diagrams |
| [Decisions](decisions.md) | Locked decisions, reasons, alternatives and trade-offs |
| [Domain and workflows](domain-workflows.md) | Salary events, split rules, allocation engine and transfer lifecycle |
| [Data and ledger](data-ledger.md) | PostgreSQL model, money representation, accounting and consistency |
| [API and security](api-security.md) | REST conventions, authentication, validation, webhooks and documentation |
| [Jobs and deployment](jobs-deployment.md) | Celery, Redis, Render topology, operations and failure handling |
| [Delivery plan](delivery-plan.md) | Four-to-five-day build sequence, acceptance criteria and known risks |

## Product scope

### In scope for the first backend version

- User registration, login and authenticated API access.
- Password hashing with Argon2id.
- User-owned beneficiary and split-rule management.
- Fixed and percentage allocations.
- User-defined rule priority.
- Strict and flexible allocation behaviour.
- Salary-event ingestion through a webhook-shaped endpoint.
- Idempotent event processing.
- A split calculation engine that is independent of any payment provider.
- Transfer recipient creation and transfer initiation through a provider adapter.
- Transfer status tracking, retry scheduling and manual escalation.
- Immutable financial records and a double-entry ledger model.
- API documentation through Flasgger / Swagger UI.
- Automated tests with pytest, pytest-cov and Faker.
- Deployment on Render.

### Not promised by the prototype

- Direct access to every Nigerian bank account.
- Automatic detection of salary deposits in arbitrary personal accounts.
- Authority to debit funds from an arbitrary personal bank account.
- Live-money operation or production regulatory approval.
- A full KYC/AML programme.
- A customer-facing web or mobile interface.
- Multi-currency support beyond designing currency fields sensibly; the initial implementation is NGN-focused.

## Operating principles

1. **Never move money based only on a client-side claim.** A salary event must come from a trusted provider or a clearly labelled development simulator.
2. **Never process the same event twice.** Webhook delivery is at-least-once in practice; idempotency is mandatory.
3. **Never use floating-point arithmetic for money.** Store NGN in kobo as integers.
4. **Never let provider-specific payloads leak into the split engine.** Normalize them at the adapter boundary.
5. **Never treat a timeout as proof of transfer failure.** Verify the provider state before retrying.
6. **Never silently redistribute an allocation after a transfer failure.** The failed allocation remains reserved until its final state is known.
7. **Keep a financial audit trail.** Do not delete posted ledger entries; correct them with reversals or compensating entries.
8. **Separate prototype simulation from production capability.** Test mode is not a live banking mandate.

## Key terms

| Term | Meaning |
|---|---|
| Salary event | A verified notification that an eligible salary deposit has occurred |
| Split rule | A user's instruction to allocate an amount or percentage to a destination |
| Priority | The order in which rules are considered by the allocation engine |
| Strict rule | Allocate the full requested amount or skip the rule |
| Flexible rule | Allocate as much as available, up to the requested amount |
| Allocation | The calculated amount assigned to a rule for one salary cycle |
| Beneficiary | A destination account or savings destination |
| Provider adapter | An internal interface that hides provider-specific API details |
| Ledger | Immutable accounting entries recording financial obligations and movements |
| Idempotency | Processing a repeated request/event without creating duplicate effects |
| Reconciliation | Comparing PaySplit's records with provider/bank records to find mismatches |
| Outbox | A durable database record of work that must be sent to a background worker |

## Current critical dependency

Before production, identify a regulated partner/provider that can (a) observe incoming transactions on the user's nominated account with consent and (b) support the legally permitted debit/transfer flow. Validate account access, mandate model, fees, settlement, webhook events, reversal handling, and licensing responsibilities. Paystack's transfer API uses the Paystack integration balance as the transfer source; that is not equivalent to debiting the user's existing salary account.
