# 7. Delivery plan and acceptance criteria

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
