# 2. Architecture decision record

This document distinguishes **locked choices** from implementation interpretation. A locked choice should not be silently changed during coding.

## Decision summary

| ID | Area | Decision | Status |
|---|---|---|---|
| D01 | Provider architecture | Provider-agnostic adapter; user can choose provider or allow automatic selection | Locked |
| D02 | Language/framework | Python + Flask | Locked |
| D03 | Database | PostgreSQL | Locked |
| D04 | Database access | Raw SQL + Psycopg 3; no ORM | Locked |
| D05 | Background jobs | Celery + Redis + Celery Beat | Locked |
| D06 | Authentication | Flask-JWT-Extended | Locked |
| D07 | Password hashing | Argon2id via `argon2-cffi` | Locked |
| D08 | API docs | Flasgger / Swagger UI | Locked |
| D09 | Migrations | Alembic; raw SQL statements via `op.execute()` | Locked |
| D10 | Payment integration | Paystack Test Mode | Locked for prototype |
| D11 | Application shape | Modular REST API, Flask Blueprints, one deployable app | Locked |
| D12 | Tests | pytest, pytest-cov, Faker | Locked |
| D13 | Deployment | Render | Locked |
| D14 | Repository | Backend-only repository `paysplit-backend` | Locked |
| D15 | Money movement | Direct transfers to destinations; no PaySplit custodial wallet | Locked |
| D16 | Salary event | Webhook-first event ingestion | Locked |
| D17 | Rule order | User-defined priority | Locked |
| D18 | Insufficient funds | Per-rule Strict or Flexible behaviour | Locked |
| D19 | Failed transfers | Automatic retry, then manual escalation | Locked |
| D20 | Accounting | Double-entry ledger | Locked |
| D21 | Money values | Integer minor units (NGN kobo), PostgreSQL BIGINT | Locked |
| D22 | Percentage basis | Original salary amount | Locked |

---

## D01 — Provider abstraction and routing

**Decision:** PaySplit supports more than one provider at the architecture level. Users may select a provider, or PaySplit may automatically select an available provider according to configured criteria.

**Concept:** An adapter translates a provider's API into a stable internal interface. A router chooses which adapter to use.

**Why:** Providers differ in request fields, authentication, webhooks, errors, limits and status names. Without an adapter, provider-specific details spread through the application and make future changes expensive.

**Importance:** High. It is a core product requirement.

**Trade-off:** A small amount of abstraction is required before a second provider exists. Keep it minimal; do not implement a dynamic plugin marketplace.

**Foreseeable issues:** Provider availability, fee differences, transfer limits, recipient compatibility and different finality/status semantics. Automatic routing must never switch providers after an uncertain transfer unless the original provider is confirmed not to have paid.

## D02 — Python + Flask

**Decision:** Python with Flask.

**Concept:** Flask is a lightweight WSGI web framework. It provides routing and request/response handling while allowing the project to choose its own database and validation components.

**Why:** The user already knows Python and the project can be built without learning a larger framework under a short deadline.

**Importance:** High; it determines the application framework and integration ecosystem.

**Trade-off:** Flask leaves more architectural choices to the project. That flexibility requires consistent module boundaries, error handling and validation.

**Risks:** Inconsistent route design, global state, circular imports and putting business logic inside routes. Use an application factory, extensions module, blueprints and service functions.

## D03 — PostgreSQL

**Decision:** PostgreSQL.

**Concept:** A relational database stores structured records and enforces constraints, relationships and transactions.

**Why:** The user has relational SQL experience and PostgreSQL offers strong transaction and constraint support suitable for financial records.

**Importance:** Critical; it is the authoritative store for money-related state.

**Trade-off:** The user is less familiar with PostgreSQL than MySQL. Keep SQL conventional and learn only the required PostgreSQL features.

**Risks:** Connection exhaustion, migration mistakes, race conditions and incorrect transaction boundaries. Use constraints, indexes, transactions and a bounded connection strategy.

## D04 — Raw SQL + Psycopg 3

**Decision:** Use SQL directly through Psycopg 3; no ORM.

**Concept:** Psycopg is the Python PostgreSQL driver. It sends SQL statements and maps returned rows into Python values.

**Why:** The user knows raw SQL and wants to understand the database rather than learn an ORM during the deadline.

**Importance:** High; it is the database access layer.

**Trade-off:** More SQL and row-mapping code must be written and maintained.

**Risks:** SQL injection, duplicated queries, forgotten commits/rollbacks and connection leaks. Always parameterize values; never concatenate user input into SQL. Centralize query functions and use context managers.

## D05 — Celery + Redis + Celery Beat

**Decision:** Celery workers execute background tasks; Redis is the broker; Celery Beat schedules recurring tasks.

**Concepts:**
- A task queue lets the web process hand slow work to a separate worker.
- Redis carries task messages.
- Celery Beat periodically enqueues scheduled jobs.

**Why:** Transfers, retries, reconciliation and notification delivery should not hold open HTTP requests.

**Importance:** High for reliable asynchronous processing.

**Trade-off:** More services to configure and operate. Redis and Celery are new learning areas for the user.

**Risks:** Duplicate execution, lost/late tasks, worker crashes and Beat running twice. Persist task intent in PostgreSQL, make tasks idempotent, run one Beat instance, and use database state as truth.

## D06 — Flask-JWT-Extended

**Decision:** JWT authentication using Flask-JWT-Extended.

**Concept:** After login, the server issues a signed token. The client presents it on later requests. The API verifies the signature and claims before granting access.

**Why:** It integrates with Flask and supports protected routes without building token cryptography from scratch.

**Importance:** Critical because user financial records must be private.

**Risks:** Long-lived stolen tokens, weak signing secrets, missing ownership checks and accepting tokens with inappropriate claims. Use environment secrets, sensible expiry, token revocation/refresh policy, and verify the requested resource belongs to the authenticated user.

**Important:** Authentication answers “who are you?” Authorization answers “may you access this particular record?” JWT alone does not provide resource ownership.

## D07 — Argon2id password hashing

**Decision:** Use Argon2id via `argon2-cffi`.

**Concept:** Password hashing is intentionally slow and memory-intensive. The database stores a salted password hash, never the original password. At login, the submitted password is checked against the stored hash.

**Why:** Argon2id is designed to resist large-scale password guessing and is a suitable modern password-hashing choice.

**Importance:** Critical; a password database leak must not reveal user passwords directly.

**Risks:** Weak parameters, plaintext logging, accidentally returning hashes in API responses and allowing unlimited login attempts. Use library defaults as a starting point, tune on deployment hardware, rate-limit login, and never log passwords or hashes.

## D08 — Flasgger

**Decision:** Flasgger provides Swagger UI and API documentation.

**Concept:** OpenAPI describes endpoints, parameters, authentication and response shapes. Swagger UI renders an interactive API reference.

**Why:** It is straightforward to use with Flask and makes the API easier to inspect and test.

**Importance:** Medium-high; web/mobile clients need a reliable API contract.

**Risks:** Documentation drifting from actual behavior. Document request/response schemas and keep examples aligned with tests. Do not expose internal/admin endpoints publicly by accident.

## D09 — Alembic

**Decision:** Alembic for database schema migrations; migration operations use explicit SQL through `op.execute()` where appropriate.

**Concept:** A migration is a versioned, ordered change to database structure. Alembic records which migrations have been applied.

**Why:** The schema will evolve during implementation and deployment. A repeatable migration history is safer than manually editing production tables.

**Importance:** Critical for reproducible deployment.

**Trade-off:** New tool for the user; a short learning curve.

**Risks:** Editing an already-applied migration, destructive changes, mismatch between database and migration history. Keep migrations small, test upgrade from an empty database, and do not use ad-hoc production schema edits.

## D10 — Paystack Test Mode

**Decision:** Paystack Test Mode is the first payment-provider integration.

**Concept:** Test keys and test-domain API operations allow integration development without sending real money.

**Why:** It gives a concrete provider API to implement and test.

**Importance:** High for testing the transfer adapter.

**Critical limitation:** Paystack's transfer API uses `source: balance`; it sends funds from the Paystack integration balance. Its test transfer flow is simulated and test transfers always return success. It does not by itself monitor arbitrary salary deposits in users' existing bank accounts or authorize debiting those accounts. See official Paystack transfer documentation: [Single Transfers](https://docs-v2.paystack.com/docs/transfers/single-transfers/) and [Transfer API](https://docs-v2.paystack.com/docs/api/transfer/).

**Implication:** For the prototype, salary-event ingestion must be simulated or provided by a separate trusted source. For production, a suitable bank-data/open-banking and debit/transfer mandate partner must be identified. Never represent a simulated test success as proof that live salary splitting works.

**Risks:** Confusing test success with live settlement; insufficient integration balance; business eligibility; provider transfer limits; webhook signature errors; OTP/approval requirements.

## D11 — Modular monolith and Flask Blueprints

**Decision:** One Flask application divided into domain modules and blueprints.

**Concept:** A modular monolith is one deployable program with internal boundaries. Blueprints group routes by feature.

**Why:** It preserves a clean structure without the deployment and networking overhead of microservices.

**Importance:** High; it makes the project maintainable while fitting the deadline.

**Risks:** Modules becoming tightly coupled. Routes should call services; services should call domain logic, database functions and provider interfaces through explicit boundaries.

## D12 — pytest, pytest-cov and Faker

**Decision:** pytest for tests, pytest-cov for coverage and Faker for realistic generated test data.

**Concept:** Unit tests check isolated logic; integration tests check database/provider boundaries; API tests exercise HTTP behavior.

**Why:** Financial calculations and duplicate-event handling must be verified rather than trusted by manual testing.

**Importance:** Critical for correctness.

**Risks:** Tests that only assert HTTP 200, tests that share state, and fake provider behavior that does not match the real adapter contract. Test invariants and failure cases, not just happy paths.

## D13 — Render

**Decision:** Render hosts the Flask API, worker, Beat process, PostgreSQL and Redis-compatible service.

**Why:** A managed deployment platform reduces server administration and fits the project timeline.

**Importance:** High for a deployable demonstration.

**Risks:** Free-tier sleep/limits where applicable, environment misconfiguration, worker process commands, database connection limits and secret exposure. Check current Render plan constraints before selecting paid resources.

## D14 — Backend-only repository

**Decision:** Repository name `paysplit-backend`.

**Why:** The web/mobile clients are separate consumers of a documented API.

**Importance:** Keeps backend scope clear and avoids mixing client code into the backend deployment.

## D15 — Direct transfers, not a PaySplit wallet

**Decision:** Salary is intended to land in the user's existing account; PaySplit then coordinates separate transfers to destinations.

**Concept:** PaySplit is an instruction/orchestration layer, not a custodial wallet in the first design.

**Why:** This matches the product behavior selected by the user.

**Importance:** Critical to the actual financial architecture.

**Risks:** It requires lawful access to source-account transaction data and an authorized debit/transfer rail. A transfer API funded from the platform's own balance is not the same thing. Do not build assumptions around a wallet or hold customer funds unless the product scope and compliance model are explicitly changed.

## D16 — Webhook-first salary event ingestion

**Decision:** A trusted provider webhook is the primary trigger.

**Concept:** A webhook is an HTTP request sent by an external system when an event occurs. It avoids frequent polling.

**Why:** Salary events should be processed when reported by the source.

**Importance:** Critical to automation.

**Risks:** Duplicate, delayed, forged or out-of-order webhooks. Verify signatures over the raw request body, store provider event IDs uniquely, acknowledge quickly, and process asynchronously.

## D17 — User-defined priority

**Decision:** The user chooses the order in which split rules are processed.

**Why:** The user controls which obligations take precedence when available funds are insufficient.

**Importance:** High; it determines allocation outcomes.

**Risks:** Tied priorities and changing rules during a cycle. Enforce unique priority per user or add a deterministic tie-breaker. Snapshot rule versions when a salary event is processed.

## D18 — Strict and Flexible rules

**Decision:** Each rule is Strict or Flexible.

- Strict: allocate the full requested amount or allocate zero.
- Flexible: allocate up to the remaining available amount.

**Why:** Some obligations must be fulfilled completely; others can accept partial funding.

**Importance:** High; it makes insufficient-funds behavior explicit.

**Risks:** Users misunderstanding a skipped strict rule, or a partial flexible allocation being treated as a complete transfer. Return clear allocation status and amount in API responses.

## D19 — Automatic retries, then manual escalation

**Decision:** Retry eligible failures automatically, then escalate to manual review after the configured limit.

**Why:** Temporary provider/network failures should not require immediate user intervention, but infinite retries are unsafe.

**Importance:** High; transfers are external side effects.

**Risks:** Duplicate payment if a timeout is retried blindly. Verify provider status using the same stable reference before deciding to retry. A confirmed failure is different from an unknown outcome.

## D20 — Double-entry ledger

**Decision:** Record financial events with balanced debit/credit journal entries.

**Concept:** Each journal transaction has at least two lines and total debits equal total credits. Account types determine the meaning of each side; debit does not universally mean “money out” and credit does not universally mean “money in.”

**Why:** It creates an auditable record and exposes accounting inconsistencies.

**Importance:** Critical for financial integrity and reconciliation.

**Scope warning:** The ledger is PaySplit's accounting record of observed events, allocations and transfer obligations. It does not prove PaySplit holds the user's bank funds. Account design must be reviewed against the actual legal and settlement flow before production.

## D21 — Integer minor units

**Decision:** Store NGN in kobo as integers (`BIGINT` in PostgreSQL and `int` in Python).

**Why:** Floating-point values cannot represent many decimal fractions exactly. Integer minor units avoid binary rounding errors.

**Importance:** Critical for money correctness.

**Example:** ₦100,000 = 10,000,000 kobo.

**Risks:** Confusing naira with kobo, overflow in extreme values, and inconsistent percentage rounding. Name fields with `_kobo`, validate positive ranges and centralize conversion.

## D22 — Percentages use original salary

**Decision:** Percentage rules are calculated from the original eligible salary amount, not the shrinking remainder.

**Why:** It makes percentage rules predictable and independent of their position in the priority sequence. Priority determines whether the calculated request can be funded, not the calculation base.

**Importance:** High; it defines the split engine's arithmetic.

**Risks:** Percentage requests can exceed the salary in aggregate. The priority and Strict/Flexible rules handle this; the engine must never allocate more than available funds. Use integer basis points (for example 12.5% = 1,250 basis points) and a documented rounding policy.
