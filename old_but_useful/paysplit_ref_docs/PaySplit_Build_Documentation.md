# PaySplit — Complete Build Documentation

**Version:** 1.0  
**Date:** 7 December 2026  
**Purpose:** A single, consolidated Markdown reference for planning, understanding, building and testing the PaySplit backend.

> This file combines the project overview, architecture, all agreed decisions, workflows, database and ledger design, API/security guidance, deployment plan, implementation schedule and foreseeable risks.


---

# Project Overview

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


---

# Architecture and System Boundaries

## 1.1 Architectural choice

PaySplit uses a **modular monolith**: one Flask application, organized into focused modules, backed by PostgreSQL. Background work runs in Celery workers. Redis is the broker and Celery Beat scheduler. Payment providers are hidden behind an adapter interface.

This is deliberately not a microservice architecture. A single deployable application is easier to build, debug, test and deploy within the four-to-five-day target. Internal modules preserve separation without introducing network calls between services.

## 1.2 Context diagram

```mermaid
flowchart LR
    Client[Web / Mobile clients] -->|HTTPS REST| API[PaySplit Flask API]
    Bank[Bank data / open-banking partner] -->|Verified transaction event| WH[Webhook endpoint]
    Paystack[Paystack Test Mode] <-->|Provider API| Adapter[Provider adapter]
    API --> DB[(PostgreSQL)]
    WH --> DB
    API --> Redis[(Redis)]
    WH --> Queue[Celery queue]
    Queue --> Worker[Celery worker]
    Beat[Celery Beat] --> Queue
    Worker --> DB
    Worker --> Adapter
    Adapter <-->|REST + webhooks| Paystack
```

**Boundary note:** the bank-data partner and Paystack are separate responsibilities unless a future provider demonstrably offers both. A trusted test event can replace the bank-data partner during the prototype, but it must be marked as simulated.

## 1.3 Container/deployment diagram

```mermaid
flowchart TB
    subgraph Render
      Web[Flask Web Service]
      Worker[Celery Worker Service]
      Beat[Celery Beat Service]
      PG[(Managed PostgreSQL)]
      R[(Managed Redis)]
    end
    Internet[Clients and provider webhooks] --> Web
    Web --> PG
    Web --> R
    R --> Worker
    R --> Beat
    Worker --> PG
    Worker --> External[Payment provider API]
    Beat --> R
```

- **Flask Web Service:** handles API requests and webhooks; must return quickly.
- **Celery Worker:** performs transfer calls, retries, reconciliation and other slow tasks.
- **Celery Beat:** enqueues scheduled tasks, such as retry checks and reconciliation.
- **PostgreSQL:** authoritative application and accounting data.
- **Redis:** transient task broker; it is not the source of truth for money or transfer state.

## 1.4 Internal module diagram

```mermaid
flowchart TB
    Routes[Blueprint routes] --> Services[Application services]
    Services --> Domain[Domain logic]
    Services --> Repos[SQL queries / repositories]
    Domain --> Split[Split allocation engine]
    Services --> Providers[Provider interface]
    Providers --> Paystack[Paystack adapter]
    Services --> Ledger[Ledger service]
    Repos --> DB[(PostgreSQL)]
    Ledger --> DB
    Tasks[Celery tasks] --> Services
```

### Responsibilities

| Module | Owns | Must not own |
|---|---|---|
| `auth` | Registration, login, JWT issuance | Split calculations |
| `users` | User profile and settings | Provider transfer mechanics |
| `accounts` | Connected/source-account metadata and beneficiaries | Salary classification logic buried in route handlers |
| `splits` | Rule CRUD and allocation engine | Paystack response parsing |
| `payments` | Transfer orchestration and transfer state | Ledger implementation details |
| `transactions` | Incoming salary events and normalized transaction records | Password/auth logic |
| `ledger` | Journal entries, balancing and reversals | Provider HTTP requests |
| `notifications` | Notification records and delivery abstraction | Financial decisions |
| `providers` | Provider interface and Paystack implementation | Business allocation rules |
| `tasks` | Asynchronous task entry points and scheduling | Duplicated business logic |

## 1.5 Request flow vs background flow

A normal API request should validate input, authorize the user, persist a change, and return. It should not wait for a long provider operation.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Flask API
    participant S as Service
    participant D as PostgreSQL
    C->>A: POST /split-rules
    A->>A: Validate JWT + request
    A->>S: Create rule
    S->>D: Check ownership + insert rule
    D-->>S: Saved rule
    S-->>A: Rule result
    A-->>C: 201 Created
```

For salary processing:

```mermaid
sequenceDiagram
    participant P as Trusted source/provider
    participant W as Webhook route
    participant D as PostgreSQL
    participant Q as Celery/Redis
    participant X as Worker
    participant E as Split engine
    participant Pay as Provider adapter
    P->>W: Salary event
    W->>W: Verify signature / source
    W->>D: Insert event using unique external ID
    W->>D: Insert durable processing/outbox job
    W-->>P: 200 OK
    D-->>Q: Outbox dispatcher enqueues job
    Q->>X: Process salary event
    X->>D: Load user rules and event
    X->>E: Calculate allocations
    E-->>X: Allocation plan
    X->>D: Save plan + ledger + transfer intents
    X->>Pay: Initiate transfer(s)
    Pay-->>X: Provider reference/status
    X->>D: Save provider result
```

The diagram is conceptual. Implementing a transactional outbox is preferred because a process can crash after committing a database record but before publishing a Celery task. If time is extremely constrained, use a durable `pending` job table and a periodic dispatcher rather than relying only on an in-memory enqueue.

## 1.6 Why a provider adapter?

The product decision is to support multiple providers and both user-selected and automatic provider selection. The adapter gives the application one internal contract while each provider has its own payloads, authentication and status names.

```mermaid
flowchart LR
    Engine[PaySplit services] --> Router[Provider router]
    Router --> Interface[Common provider interface]
    Interface --> P1[Paystack adapter]
    Interface --> P2[Future provider adapter]
    P1 --> API1[Paystack API]
    P2 --> API2[Other provider API]
```

The first version only implements Paystack. The interface is still useful because it prevents the domain logic from becoming coupled to Paystack.

A sensible minimal contract:

```python
class PaymentProvider:
    def create_recipient(self, beneficiary): ...
    def initiate_transfer(self, transfer_request): ...
    def verify_transfer(self, reference): ...
    def normalize_webhook(self, headers, raw_body): ...
```

Do not build a complex plugin framework. Use a small interface, a provider registry/factory, and one real adapter.

## 1.7 Data flow ownership

- PostgreSQL owns users, rules, salary events, allocation plans, transfers and ledger entries.
- Redis transports task messages; losing Redis must not erase financial state.
- Paystack owns its transfer processing status and provider-side references.
- A bank/open-banking partner owns the source-account data it supplies.
- PaySplit stores normalized copies and references needed for audit and reconciliation.

## 1.8 Foreseeable architecture issues

| Issue | Why it happens | Mitigation |
|---|---|---|
| Provider payload changes | Provider API evolves | Normalize payloads in adapter; test adapter contracts |
| Duplicate webhooks | Providers retry deliveries | Unique provider event ID; idempotent handler |
| API request timeout | Provider/network is slow | Persist intent, enqueue work, return promptly |
| Redis outage | Broker unavailable | Keep durable work in PostgreSQL; alert and re-dispatch |
| Worker runs task twice | At-least-once task delivery | Idempotent task state transitions and unique constraints |
| Multiple salary events overlap | Concurrent webhooks/workers | Lock salary event/user-cycle rows during allocation |
| Provider success but DB update fails | Network and DB cannot share one transaction | Store reference before/with call where possible; reconcile by reference |
| Provider unavailable | External dependency | Backoff, status checks, manual review |
| False salary classification | Similar-looking transfers | Only accept trusted source events or explicit simulation in dev |


---

# Architectural Decisions and Rationale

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


---

# Domain Concepts and Business Workflows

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


---

# Database, Money Handling and Ledger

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


---

# API Design and Security

## 5.1 API design

The API is consumed by separate web and mobile clients. It should be predictable, versioned and independent of client implementation.

Recommended prefix: `/api/v1`

Use:
- `GET` to read
- `POST` to create or initiate an action
- `PATCH` to partially update
- `DELETE` to remove an unprocessed configuration resource
- Consistent JSON response structures
- Appropriate HTTP status codes
- Pagination for list endpoints
- Explicit validation errors

Do not delete completed financial records. A user may deactivate a rule or beneficiary, but historical allocations and transfers must remain.

## 5.2 Suggested endpoint groups

These are a starting contract, not a claim that every endpoint must be built on day one.

| Group | Example endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh` |
| User | `GET /users/me`, `PATCH /users/me` |
| Beneficiaries | `GET/POST /beneficiaries`, `GET/PATCH/DELETE /beneficiaries/{id}` |
| Split rules | `GET/POST /split-rules`, `GET/PATCH/DELETE /split-rules/{id}`, `PATCH /split-rules/reorder` |
| Salary events | `GET /salary-events`, `GET /salary-events/{id}` |
| Allocations | `GET /allocation-runs`, `GET /allocation-runs/{id}` |
| Transfers | `GET /transfers`, `GET /transfers/{id}` |
| Provider webhook | `POST /webhooks/{provider}` |
| Development simulator | `POST /dev/salary-events` — disabled outside development/test |

## 5.3 Authentication vs authorization

```mermaid
flowchart LR
    Request[HTTP request] --> Token[Verify JWT]
    Token -->|Invalid| Deny[401 Unauthorized]
    Token -->|Valid| Identity[Authenticated user ID]
    Identity --> Resource[Load requested resource]
    Resource --> Owner{Resource belongs to user?}
    Owner -->|No| Forbidden[403 or 404]
    Owner -->|Yes| Action[Perform authorized action]
```

A user must not be able to change a URL ID and read another person's data. Every user-scoped query should include the authenticated owner ID.

For example, prefer:

```sql
SELECT id, amount_kobo
FROM transfers
WHERE id = %s AND user_id = %s;
```

rather than loading by ID and trusting the client.

## 5.4 JWT considerations

- Keep signing keys in environment variables.
- Use short-lived access tokens.
- Define refresh-token behavior.
- Provide a revocation strategy if refresh tokens can be compromised.
- Validate issuer/audience where appropriate.
- Do not store secrets in the repository.
- Do not put sensitive personal or financial details in JWT claims.

## 5.5 Password handling

- Hash with Argon2id.
- Never store plaintext passwords.
- Never log submitted passwords or hashes.
- Use generic login failure messages.
- Rate-limit registration and login.
- Tune Argon2 parameters on the actual deployment hardware.
- Consider password reset only if it can be implemented securely within scope.

## 5.6 Webhook security

A webhook endpoint is public by network design, but it must authenticate the sender cryptographically.

For Paystack, verify the `x-paystack-signature` HMAC SHA-512 signature using the secret key and the exact raw request body, according to the provider's current webhook documentation. Do not verify a JSON object after re-serializing it. See the official [Paystack Webhooks documentation](https://docs-v2.paystack.com/payments/webhooks/).

Also:
- Reject invalid signatures.
- Deduplicate event IDs.
- Validate expected currency, amount, reference and event type.
- Avoid trusting user IDs supplied in an unverified payload.
- Persist event before acknowledging it.
- Return quickly; process in the worker.
- Do not log API keys, signatures, full account numbers or unnecessary payload data.

## 5.7 Input validation

Validate:
- Email syntax and uniqueness.
- Password length/quality.
- Currency code.
- Positive amount and maximum supported amount.
- Percentage basis points within the supported range.
- Rule type and funding mode enums.
- Beneficiary ownership.
- Bank code and account-number shape.
- Priority uniqueness/order.
- IDs and pagination bounds.

Pydantic can be used for request schemas if selected during implementation, but it was not part of the locked stack. Do not add it automatically if Flask-native validation or another already-known option is sufficient.

## 5.8 API error model

A consistent response shape might be:

```json
{
  "error": {
    "code": "INSUFFICIENT_AVAILABLE_AMOUNT",
    "message": "The strict rule could not be fully allocated.",
    "details": {
      "requested_amount_kobo": 10000000,
      "available_amount_kobo": 7000000
    }
  }
}
```

Do not return stack traces, SQL errors, secret values or provider credentials to clients.

## 5.9 Idempotency

Idempotency prevents repeated requests from causing repeated effects.

For external events, use the provider's event ID. For transfer creation, use a stable transfer reference. For client actions that may be retried, accept an idempotency key and persist its result.

A duplicate salary event should return/acknowledge the already-recorded event and must not create a second allocation run.

## 5.10 Flasgger documentation

Document:
- Authentication requirements.
- Request fields and validation.
- Response schemas and examples.
- Error codes.
- Pagination.
- Webhook payload expectations.
- Which endpoints are development-only.

Keep Swagger UI disabled or access-controlled in production if it reveals internal operations.


---

# Background Jobs, Deployment and Operations

## 6.1 Why background jobs?

A transfer API call may take time or fail due to network/provider conditions. HTTP requests should not remain open while PaySplit retries transfers. Celery moves such work to a separate process.

## 6.2 Celery roles

| Component | Responsibility |
|---|---|
| Flask process | Accept API requests and webhooks |
| Celery worker | Execute queued tasks |
| Redis broker | Carry task messages |
| Celery Beat | Schedule periodic tasks |
| PostgreSQL | Durable business state and task intent |

Redis is not a ledger and must not be the only place where a transfer job exists.

## 6.3 Tasks to implement

| Task | Trigger | Responsibility |
|---|---|---|
| `process_salary_event` | New durable salary-event job | Snapshot rules and calculate allocations |
| `initiate_transfer` | New transfer intent | Call provider adapter and persist response |
| `retry_transfer` | Retry schedule | Verify status and safely retry eligible transfer |
| `reconcile_transfers` | Celery Beat | Check old pending/unknown transfers |
| `dispatch_outbox` | Periodic or after commit | Publish durable pending work to Celery |

Keep tasks thin: they should call service-layer functions rather than duplicate business logic.

## 6.4 Retry/backoff

A simple bounded schedule might be 1 minute, 5 minutes, then 15 minutes, followed by manual review. This is an initial engineering policy, not a provider guarantee. Use jitter if many tasks could retry simultaneously.

Do not retry:
- Invalid beneficiary data.
- Unsupported currency.
- Authorization/permission failures.
- Confirmed successful transfers.
- Unknown transfers until the provider has been queried.

## 6.5 Deployment topology on Render

```mermaid
flowchart TB
    User[API clients] --> Web[Render Web Service: Flask]
    Provider[Provider webhooks] --> Web
    Web --> DB[(Render PostgreSQL)]
    Web --> Redis[(Redis-compatible service)]
    Redis --> Worker[Render Background Worker: Celery]
    Redis --> Beat[Render service: Celery Beat]
    Worker --> DB
    Worker --> ProviderAPI[Paystack API]
    Beat --> Redis
```

Each process needs the same application code and relevant environment variables, but different start commands.

Illustrative commands:
- Web: `gunicorn 'app:create_app()'`
- Worker: `celery -A tasks.celery_app.celery worker --loglevel=info`
- Beat: `celery -A tasks.celery_app.celery beat --loglevel=info`

The exact import paths depend on the final code layout. Confirm commands with the actual module names before deployment. Run one Beat scheduler instance to avoid duplicate scheduled jobs.

## 6.6 Environment configuration

Example variable names (values belong only in Render environment settings or local `.env`, never Git):

```env
FLASK_ENV=production
SECRET_KEY=
JWT_SECRET_KEY=
DATABASE_URL=
REDIS_URL=
PAYSTACK_SECRET_KEY=
PAYSTACK_PUBLIC_KEY=
PAYSTACK_WEBHOOK_SECRET=
PAYMENT_PROVIDER=paystack
```

Use separate test and production credentials. Ensure `.env` is in `.gitignore`. Do not expose secret keys to frontend clients.

## 6.7 Logging and monitoring

Log:
- Request correlation ID.
- Internal salary event ID.
- Allocation run ID.
- Transfer ID and provider reference.
- Task ID and retry count.
- State transition and error category.

Do not log:
- Passwords or password hashes.
- JWTs.
- API secret keys.
- Full bank account numbers.
- Raw authentication headers.

Minimum operational alerts:
- Worker down.
- Beat down.
- Redis unavailable.
- Database connection failures.
- Transfers stuck in pending/unknown.
- Retry exhaustion/manual review.
- Webhook signature failures spike.
- Reconciliation mismatches.

## 6.8 Backup and recovery

Use managed PostgreSQL backups and verify restore procedures. Redis should be treated as rebuildable transport; if queued messages disappear, pending durable outbox rows should be redispatched. A recovery procedure must never blindly recreate transfers without checking provider references/status first.

## 6.9 Security and production readiness

Before live funds:
- Confirm the legal entity and provider eligibility.
- Confirm regulatory obligations and licensed partner responsibilities in Nigeria.
- Obtain explicit user consent/mandates for source-account access and debits.
- Confirm provider capabilities and live settlement model.
- Complete KYC/AML, sanctions and fraud requirements with qualified compliance advice.
- Establish incident response and reconciliation ownership.
- Perform security review and penetration testing.
- Define customer support and dispute/reversal processes.

This is a technical build document, not legal or regulatory advice.


---

# Implementation Plan and Acceptance Criteria

## 7.1 Delivery strategy

The target is four to five days. The plan prioritizes a demonstrable end-to-end test flow, not production banking access. The biggest risk is not Flask or SQL; it is the external source-account and payment mandate required by the product concept.

## 7.2 Suggested 5-day sequence

### Day 1 — Foundation and authentication
- Create backend repository and Flask application factory.
- Configure blueprints, settings and environment loading.
- Connect PostgreSQL using Psycopg 3.
- Initialize Alembic and create initial schema.
- Implement registration, login, Argon2id hashing and JWT protection.
- Add pytest fixtures and basic API tests.

**Exit criteria:** users can register/login; protected endpoints reject invalid tokens; database migrations work from an empty database.

### Day 2 — Beneficiaries and split rules
- Implement beneficiary CRUD with ownership checks.
- Implement split-rule CRUD.
- Validate fixed amounts, percentage basis points, priority and Strict/Flexible mode.
- Implement and unit-test allocation engine independently of Flask/provider code.

**Exit criteria:** deterministic allocations match test cases, including strict skip, flexible partial, percentage basis and no-over-allocation invariant.

### Day 3 — Salary event and ledger foundation
- Implement trusted/simulated salary event ingestion for test environment.
- Add webhook signature verification interface and provider event deduplication.
- Add allocation-run persistence and rule snapshots.
- Add ledger tables/service with balanced-entry validation.
- Add durable outbox records and Celery/Redis setup.

**Exit criteria:** one salary event produces exactly one allocation run; duplicate event delivery does not duplicate allocations; event processing survives worker restart.

### Day 4 — Paystack adapter and transfer lifecycle
- Implement provider interface and Paystack Test Mode adapter.
- Create transfer recipients and initiate test transfers.
- Persist transfer references and attempts.
- Normalize provider status and handle webhook updates.
- Add bounded retry/manual review behavior.
- Test uncertain timeout handling and duplicate transfer prevention.

**Exit criteria:** test allocations create test transfer intents; transfer statuses update correctly; retries do not create duplicate logical transfers.

### Day 5 — Documentation, deployment and hardening
- Complete Flasgger endpoint documentation.
- Add integration tests and coverage report.
- Deploy Flask, worker and Beat services on Render.
- Configure PostgreSQL, Redis, environment secrets and webhook URL.
- Run a full end-to-end test using simulated salary event + Paystack test transfer.
- Write known limitations and production dependency list.

**Exit criteria:** deployed test API works end to end; no secrets in repository; test webhook and duplicate delivery behavior are verified.

## 7.3 Four-day compressed version

If only four days are available:
- Day 1: foundation, database and auth.
- Day 2: beneficiaries, split rules and allocation engine.
- Day 3: simulated salary event, ledger, Celery and Paystack adapter.
- Day 4: tests, API docs, Render deployment and hardening.

Reduce scope by postponing advanced notifications, extensive reconciliation dashboards, full password-reset flows, multiple providers, complex admin tooling and full KYC workflows. Do not remove idempotency, ownership checks, money-safe arithmetic or transfer status verification.

## 7.4 Minimum acceptance tests

### Allocation engine
- Fixed allocation is correct.
- Percentage uses original salary.
- Priority order is honored.
- Strict rule is fully funded or skipped.
- Flexible rule can be partially funded.
- Sum of allocations never exceeds available salary.
- Percentage rounding is deterministic.
- Inactive rules are ignored.
- Rule snapshot remains stable after later edits.

### Webhooks and idempotency
- Valid signature accepted.
- Invalid signature rejected.
- Duplicate event ID does not duplicate processing.
- Unknown event type safely acknowledged or rejected according to provider policy.
- Event persisted before acknowledgement.
- Two concurrent deliveries still create one allocation run.

### Transfers
- Provider adapter maps request fields correctly.
- Provider reference is persisted.
- Pending status is not treated as success.
- Confirmed success is terminal.
- Confirmed failure is retryable only under policy.
- Timeout triggers verification, not blind resubmission.
- Retry exhaustion escalates to manual review.
- Reversal is recorded distinctly.

### Security
- Invalid JWT rejected.
- User A cannot access User B's beneficiary/rule/transfer.
- Password hash is not returned.
- SQL values are parameterized.
- Secrets are not present in logs or Git.

### Database/ledger
- Migrations work on empty DB.
- Foreign keys prevent orphan records.
- Duplicate external IDs are rejected.
- Posted journal entries balance.
- Posted entries are not edited/deleted.
- Multi-step database operation rolls back on failure.

## 7.5 Explicitly deferred

- Live bank-account transaction feed.
- Live source-account debit mandate.
- Additional payment providers.
- Full KYC/AML implementation.
- Complex role-based access control.
- Customer notifications beyond basic event/status records.
- Advanced analytics and reporting.
- Multi-currency allocation.
- Customer-facing UI.
- Multi-region/high-availability architecture.

## 7.6 Main risks and mitigation register

| Risk | Severity | Mitigation / decision |
|---|---|---|
| No provider can detect salary in user's existing bank account | Critical | Prototype with trusted simulated event; identify open-banking partner before live product |
| Paystack transfers funded from integration balance, not arbitrary user bank account | Critical | Treat Paystack as outgoing test adapter only; do not claim full direct-debit flow |
| Regulatory/mandate requirements not met | Critical | Partner with appropriately licensed provider and obtain specialist compliance advice |
| Duplicate salary webhook | High | Unique external event ID and idempotent processing |
| Duplicate transfer after timeout | Critical | Stable reference, provider verification, reconciliation |
| Wrong allocation due to rounding | High | Integer kobo, basis points, deterministic floor policy |
| Concurrent salary processing | High | DB locks, unique constraints and idempotent workers |
| Ledger incorrectly implies custody | High | Model observed/initiated/settled stages; confirm chart of accounts with actual funds flow |
| Worker/Redis outage | Medium-high | Durable outbox in PostgreSQL and redispatch |
| Deployment secrets leaked | Critical | Render secret environment variables; `.env` ignored; rotate exposed keys |
| Deadline overrun | High | Keep one provider, one currency, no client UI, minimal notification scope |

## 7.7 Definition of done

The prototype is complete when:
1. A user can register and authenticate.
2. A user can create beneficiaries and ordered split rules.
3. A simulated/trusted salary event can be ingested once.
4. The split engine calculates correct allocations.
5. Allocation results are persisted and auditable.
6. Transfer intents are sent through Paystack Test Mode.
7. Provider status updates are stored and duplicate-safe.
8. Failed/uncertain transfers follow the retry/manual-review policy.
9. The ledger model records balanced entries for the defined accounting events.
10. Tests cover the critical invariants.
11. Swagger documentation is usable.
12. The API and background services are deployed on Render.
13. The README clearly states that source-bank salary detection/debit is not implemented by Paystack Test Mode.

A passing prototype demonstrates the software workflow. It does not demonstrate production authorization to access or move money from a user's personal bank account.
