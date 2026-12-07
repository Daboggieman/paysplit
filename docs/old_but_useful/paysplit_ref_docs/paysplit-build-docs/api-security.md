# 5. REST API, authentication and security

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
