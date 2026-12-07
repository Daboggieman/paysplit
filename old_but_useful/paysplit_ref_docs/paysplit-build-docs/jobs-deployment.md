# 6. Background processing, deployment and operations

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
