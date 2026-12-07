# 1. Architecture and system boundaries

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
