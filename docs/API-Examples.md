# PaySplit — API Examples (curl)

A complete copy-paste flow. All requests go to `BASE=http://localhost:5000` (or your deployed URL). Everything except signup/login/health needs `Authorization: Bearer <token>`.

> Tip: the interactive version is always live at `/docs` (Swagger UI), machine-readable at `/openapi.json`. Errors always use the same shape: `{"error": {"code", "message", "details"?}}`.

---

## 0. Health (no auth)

```bash
curl http://localhost:5000/health
# {"status":"ok"}
```

## 1. Sign up

```bash
curl -s -X POST http://localhost:5000/api/v1/auth/signup \
  -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"correct horse battery staple","pay_day":25}'
```

Returns `201`: the user and their three system accounts (`wallet`, `salary_source`, `in_transit`). A duplicate email returns `409 EMAIL_ALREADY_REGISTERED`.

## 2. Log in (get the token)

```bash
TOKEN=$(curl -s -X POST http://localhost:5000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"correct horse battery staple"}' \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
echo "$TOKEN"
```

Wrong email/password (either): `401 INVALID_CREDENTIALS` — identical, so nobody can probe which emails exist.

## 3. Who am I?

```bash
curl -s http://localhost:5000/api/v1/auth/me -H "Authorization: Bearer $TOKEN"
```

## 4. Create destinations

```bash
# An internal savings pot
curl -s -X POST http://localhost:5000/api/v1/destinations \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"label":"Emergency pot","kind":"pot"}'

# An external recipient (simulated bank details; account numbers are masked in responses)
curl -s -X POST http://localhost:5000/api/v1/destinations \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"label":"Mother","kind":"external","bank_name":"Sim Bank","account_number":"1234567890","account_name":"MOTHER OLUE"}'
```

Note the ids from the responses (`"id": N`) — rules need them. An `external` without all three bank fields is `422`.

## 5. Create split rules (priority = order paid)

```bash
# 10% (1000 bps) -> Emergency pot
curl -s -X POST http://localhost:5000/api/v1/rules \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"type":"percent","value":1000,"priority":1,"destination_id":4}'

# 100,000 (10,000,000 kobo) -> Mother
curl -s -X POST http://localhost:5000/api/v1/rules \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"type":"fixed","value":10000000,"priority":2,"destination_id":5}'
```

Two active rules can't share a priority (`409 PRIORITY_ALREADY_IN_USE`). List with `GET /api/v1/rules`; soft-delete with `DELETE /api/v1/rules/{id}` (history keeps pointing at it).

## 6. Preview (dry run — nothing moves)

```bash
curl -s -X POST http://localhost:5000/api/v1/rules/preview \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"salary":60000000}'
```

Returns the allocations and `leftover` for 600,000 (in kobo: 60,000,000) — with zero database rows written.

## 7. Simulate the salary (dev only — gated by SIMULATION_ENABLED)

```bash
curl -s -X POST http://localhost:5000/api/v1/simulate/deposit \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"amount":60000000}'
# {"credited": true, "wallet_balance": 60000000}
```

Posting it again in the same cycle returns `credited: false` — no double money (idempotency key per user+cycle).

## 8. Run the split

```bash
curl -s -X POST http://localhost:5000/api/v1/simulate/run-split \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{}'
```

Returns the run: status `completed` (or `completed_with_failures`), allocations, and `leftover`. Running it again in the same cycle returns `already_split` — **the same salary can never be split twice**.

With `PAYMENTS_FAIL_RATE=1.0`, external transfers fail: their money is refunded to the wallet and the allocation is marked `failed` with reason `transfer failed`.

## 9. See the results

```bash
# Wallet + pot balances (derived from the ledger)
curl -s http://localhost:5000/api/v1/wallet -H "Authorization: Bearer $TOKEN"

# Every movement, newest first (each transaction's entries sum to zero)
curl -s "http://localhost:5000/api/v1/ledger?page=1&page_size=20" -H "Authorization: Bearer $TOKEN"

# The run with its per-rule outcomes (funded / skipped / failed + reasons)
curl -s "http://localhost:5000/api/v1/runs" -H "Authorization: Bearer $TOKEN"
```

## In production

`/simulate/*` are disabled (`SIMULATION_ENABLED=false` → they answer 404). The salary arrives via your integration; the daily cron (`scripts/run_due_splits.py`) splits every user whose pay day has arrived and whose cycle hasn't been split.
