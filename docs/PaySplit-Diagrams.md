# PaySplit: Diagrams

Visual map of the whole project. Diagrams use Mermaid (renders on GitHub, VS Code with a Mermaid preview extension, and most Markdown viewers). The first one also has a plain-text version that works anywhere.

Contents
1. System overview
2. Layers inside the API
3. Database (ER) diagram
4. Split engine, step by step
5. Run-split flow
6. External transfer: success and failure (sequence)
7. Ledger example with balances
8. Request lifecycle (auth)
9. Deployment on Render
10. Build order and 5-day timeline

---

## 1. System overview

```mermaid
flowchart LR
    W[Web client] -->|HTTPS + JWT| API
    M[Mobile client] -->|HTTPS + JWT| API
    subgraph PaySplit backend
        API[Flask + APIFlask API]
        ENG[Split engine<br/>pure function]
        LED[Ledger service]
        PAY[Simulated payments module]
        API --> ENG
        API --> LED
        API --> PAY
    end
    CRON[Render cron job<br/>run_due_splits.py] --> API
    CRON -.same code.-> ENG
    API --> DB[(PostgreSQL)]
    LED --> DB
```

Plain-text version:

```
 Web client ──┐                                   ┌──> Split engine (pure function)
              ├── HTTPS + JWT ──> Flask API ──────┼──> Ledger service ──┐
 Mobile ──────┘                      │           └──> Simulated payments │
                                     │                                   │
 Render cron job (run_due_splits.py) ┘                                   │
                                     └──────────────> PostgreSQL <───────┘
```

---

## 2. Layers inside the API

Rule: arrows only point downward. The engine knows nothing about the web or the database.

```mermaid
flowchart TB
    R[Routes<br/>HTTP in and out, APIFlask schemas, JWT check]
    S[Services<br/>business steps: signup, create rule, run split]
    E[Engine<br/>pure maths, no I/O]
    L[Ledger<br/>double-entry writes]
    P[Payments<br/>simulated provider]
    D[DB helpers<br/>psycopg, transactions]
    R --> S
    S --> E
    S --> L
    S --> P
    L --> D
    S --> D
```

---

## 3. Database (ER) diagram

```mermaid
erDiagram
    USERS ||--o{ ACCOUNTS : owns
    USERS ||--o{ DESTINATIONS : saves
    USERS ||--o{ SPLIT_RULES : defines
    USERS ||--o{ SPLIT_RUNS : has
    DESTINATIONS ||--o{ SPLIT_RULES : "target of"
    ACCOUNTS ||--o| DESTINATIONS : "backs"
    SPLIT_RUNS ||--o{ LEDGER_TRANSACTIONS : produces
    LEDGER_TRANSACTIONS ||--|{ LEDGER_ENTRIES : contains
    ACCOUNTS ||--o{ LEDGER_ENTRIES : "moves money in/out"

    USERS {
        bigint id PK
        text email UK
        text password_hash
        int pay_day
        timestamptz created_at
    }
    ACCOUNTS {
        bigint id PK
        bigint user_id FK
        text kind "wallet, pot, external, salary_source, in_transit"
        text label
    }
    DESTINATIONS {
        bigint id PK
        bigint user_id FK
        text label
        text kind "pot or external"
        bigint account_id FK
        text bank_details "simulated, external only"
    }
    SPLIT_RULES {
        bigint id PK
        bigint user_id FK
        bigint destination_id FK
        text type "percent or fixed"
        bigint value "basis points or kobo"
        int priority
        boolean active
    }
    SPLIT_RUNS {
        bigint id PK
        bigint user_id FK
        text cycle_key "e.g. 2026-12"
        bigint deposit_amount
        text status
    }
    LEDGER_TRANSACTIONS {
        bigint id PK
        bigint run_id FK
        text kind
        text status
        text idempotency_key UK
    }
    LEDGER_ENTRIES {
        bigint id PK
        bigint transaction_id FK
        bigint account_id FK
        bigint amount "signed kobo"
    }
```

Two safety nets live in the schema: `UNIQUE (user_id, cycle_key)` on `split_runs` (no double split) and `UNIQUE idempotency_key` on ledger transactions.

---

## 4. Split engine, step by step

```mermaid
flowchart TD
    A[Input: salary + rules] --> B[Sort rules by priority]
    B --> C[remaining = salary]
    C --> D{Next rule?}
    D -- no --> J[leftover = remaining]
    D -- yes --> E{Type?}
    E -- percent --> F["amount = floor(salary x bps / 10000)"]
    E -- fixed --> G[amount = value]
    F --> H{amount <= remaining?}
    G --> H
    H -- yes --> I[funded: remaining -= amount]
    H -- no --> K[skipped, logged]
    I --> D
    K --> D
    J --> L[Output: allocations + leftover]
```

Worked example (naira for readability):

```
Salary                         600,000
 1. 10% to destination A   ->   60,000   remaining 540,000
 2. 100,000 to mother      ->  100,000   remaining 440,000
 3. 50,000 to brother      ->   50,000   remaining 390,000
 4. 200,000 to savings     ->  200,000   remaining 190,000
Leftover (stays in wallet)     190,000

Check: 60,000 + 100,000 + 50,000 + 200,000 + 190,000 = 600,000
```

---

## 5. Run-split flow

```mermaid
flowchart TD
    T[Trigger: cron job or POST /simulate/run-split] --> A{split_runs row for<br/>user + cycle exists?}
    A -- yes --> STOP[Stop: already split]
    A -- no --> B[Insert split_runs row]
    B --> C[Load active rules + deposit amount]
    C --> D[Run split engine]
    D --> E{For each funded allocation}
    E --> F{Destination kind?}
    F -- pot --> G[One ledger txn:<br/>wallet to pot]
    F -- external --> H[Reserve:<br/>wallet to in_transit]
    H --> I[Call simulated payment]
    I -- success --> J[Settle:<br/>in_transit to destination]
    I -- failure --> K[Refund:<br/>in_transit to wallet<br/>mark rule failed]
    G --> E
    J --> E
    K --> E
    E -- done --> L[Set run status:<br/>completed or completed_with_failures]
```

---

## 6. External transfer: success and failure (sequence)

```mermaid
sequenceDiagram
    participant S as Run service
    participant L as Ledger
    participant P as Simulated payments
    participant DB as PostgreSQL

    S->>L: reserve(wallet -> in_transit, 100,000)
    L->>DB: insert transaction + 2 entries
    S->>P: send_transfer(mother, 100,000)
    alt success
        P-->>S: success
        S->>L: settle(in_transit -> mother, 100,000)
        L->>DB: insert transaction + 2 entries
    else failure
        P-->>S: failure
        S->>L: refund(in_transit -> wallet, 100,000)
        L->>DB: insert transaction + 2 entries
        S->>DB: mark allocation failed
    end
```

Money is never "in the air": at every moment it sits in exactly one account.

---

## 7. Ledger example with balances

Salary 600,000, then the four rules from the example (mother's transfer is external and succeeds). Amounts in naira.

| # | Transaction | Entries | Wallet after |
|---|---|---|---|
| 1 | Deposit | salary_source -600,000, wallet +600,000 | 600,000 |
| 2 | Rule 1: 10% pot | wallet -60,000, pot A +60,000 | 540,000 |
| 3 | Rule 2: reserve (mother) | wallet -100,000, in_transit +100,000 | 440,000 |
| 4 | Rule 2: settle (mother) | in_transit -100,000, mother +100,000 | 440,000 |
| 5 | Rule 3: reserve (brother) | wallet -50,000, in_transit +50,000 | 390,000 |
| 6 | Rule 3: settle (brother) | in_transit -50,000, brother +50,000 | 390,000 |
| 7 | Rule 4: savings pot | wallet -200,000, savings +200,000 | 190,000 |

Final wallet balance = **190,000** = the leftover. Every transaction's entries sum to zero, and the sum of all entries in the whole ledger is zero.

(In the example, rule 1 is shown as a pot for simplicity; it can be either kind.)

---

## 8. Request lifecycle (auth)

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant DB as PostgreSQL

    C->>A: POST /auth/signup (email, password, pay_day)
    A->>DB: insert user (hashed password) + wallet account
    A-->>C: 201 created
    C->>A: POST /auth/login
    A->>DB: load user, check password hash
    A-->>C: JWT
    C->>A: GET /wallet (Authorization: Bearer JWT)
    A->>A: verify JWT, get user id
    A->>DB: query only this user's data
    A-->>C: 200 balance
```

---

## 9. Deployment on Render

```mermaid
flowchart LR
    GH[GitHub repo] -->|deploy on push| WEB[Render web service<br/>Docker image: API]
    GH -->|same image| JOB[Render cron job<br/>python scripts/run_due_splits.py]
    WEB --> PG[(Render Postgres)]
    JOB --> PG
    ENV[Environment variables:<br/>DATABASE_URL, JWT_SECRET] -.-> WEB
    ENV -.-> JOB
    CL[Web and mobile clients] -->|HTTPS| WEB
```

Check the exact Render settings when we reach build step 10; the dashboard options change over time.

---

## 10. Build order and 5-day timeline

```mermaid
flowchart LR
    S1[1 Skeleton] --> S2[2 Split engine + tests]
    S2 --> S3[3 Tables + migrations]
    S3 --> S4[4 Auth]
    S4 --> S5[5 Destinations + rules + preview]
    S5 --> S6[6 Ledger]
    S6 --> S7[7 Simulated payments]
    S7 --> S8[8 Run-split + cron script]
    S8 --> S9[9 History endpoints]
    S9 --> S10[10 Deploy on Render]
    S10 --> S11[11 Hardening + docs]
```

```mermaid
gantt
    title PaySplit: 5-day plan
    dateFormat  YYYY-MM-DD
    axisFormat  Day %d
    section Day 1
    Skeleton, engine, tests        :d1, 2026-01-01, 1d
    section Day 2
    Database and auth              :d2, after d1, 1d
    section Day 3
    Destinations, rules, ledger    :d3, after d2, 1d
    section Day 4
    Payments, run-split, cron      :d4, after d3, 1d
    section Day 5
    History, deploy, docs          :d5, after d4, 1d
```

The dates in the Gantt chart are placeholders; only the order and length matter.
