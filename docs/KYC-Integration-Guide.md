# KYC Verification Guide (Mock Provider First)

How to add identity verification to PaySplit, change by change, in prose pseudocode — mock provider now, real provider (Smile ID / Dojah / similar) later through the same seam. The design follows the old draft docs' proposed schema (the appendix's `kyc_verifications` table) — it was right, it was just parked.

---

## 1. The concept (read this first)

KYC = "know your customer": before someone moves real money, you verify WHO they are against an official identity number (BVN or NIN in Nigeria). Three rules shape everything below:

1. **One identity number can verify only one account.** A BVN is a person; two PaySplit users with the same BVN is fraud (or one person gaming bonuses). Enforced by a unique key on the HASHED number.
2. **The raw number is radioactive.** A BVN in a log line or a response body is a data breach. It is hashed on arrival and only ever stored as a keyed hash (HMAC) plus its last four digits for display.
3. **Verification is asynchronous in the real world too** — you submit, it goes `pending`, the result arrives. The mock provider answers instantly; the interface is built for the async shape so the real provider slots in without touching anything else.

## 2. Environment variables (add to `.env` and Render)

- `KYC_HMAC_KEY` — a long random string used to hash identity numbers. Separate secret from the JWT key. Never in the repo (E6).
- `KYC_MOCK_FAIL` — optional; set to `1` to make the mock provider reject, so the rejected path can be tested like `PAYMENTS_FAIL_RATE` does for refunds.

## 3. New migration: `migrations/005_kyc.sql`

Migrations are append-only. In prose:

1. Add to `users`: `first_name TEXT`, `last_name TEXT`, `date_of_birth DATE`, and `kyc_status TEXT NOT NULL DEFAULT 'unverified' CHECK (kyc_status IN ('unverified','pending','verified','rejected'))` — exactly the appendix's proposed columns, which is why they were designed in.
2. Create `kyc_verifications` exactly as the appendix §4.9 describes: id, user_id (FK), id_type CHECK IN ('BVN','NIN'), id_hash (the HMAC — NOT NULL), id_last4, provider (start with 'mock'), provider_ref (the provider's own reference for the check), status CHECK IN ('pending','verified','rejected'), reason, created_at.
3. `UNIQUE (id_type, id_hash)` — the one-identity-one-account rule as a DATABASE guarantee, not a hope (same philosophy as the double-split guard).

## 4. NEW module: `app/kyc/` (schemas.py, service.py, routes.py, provider.py)

Four files, same shape as every other feature module.

**provider.py — the verification provider (the seam):**

- One function: `check(identity_hash, first_name, last_name, date_of_birth)` → returns `verified` or `rejected` with a reason. It "touches the outside" — same one-impurity allowance as the payments module.
- MockProvider: returns `verified` by default (reason "mock verification"); if `KYC_MOCK_FAIL` is set, returns `rejected` with reason "mock rejection". It generates and returns a fake `provider_ref` (e.g. `mock-<random>`).
- The REAL provider (later — Smile ID, Dojah, etc.) implements the SAME function plus a webhook receiver for its result, following the PayStack guide's async pattern: submit → pending → callback → verified/rejected. Because the interface is one function, swapping providers touches one file.

**service.py — the real work:**

`submit_verification(user_id, id_type, id_number, first_name, last_name, date_of_birth)`:

1. Validate the number's SHAPE first: a BVN is exactly 11 digits; a NIN is exactly 11 digits. Wrong shape → 422 with a clear code. This is a cheap check BEFORE any hashing.
2. Compute `id_hash` = HMAC-SHA256 with `KYC_HMAC_KEY` over the raw number. From here on, the raw number NO LONGER EXISTS in the code path — hold it only in the function's parameter and let it go.
3. Compute `id_last4` = the last four CHARACTERS of the raw number (display only).
4. Insert a `kyc_verifications` row: user_id, id_type, id_hash, id_last4, provider 'mock', status 'pending', provider_ref null for now.
   - A UniqueViolation on (id_type, id_hash) → 409 `IDENTITY_ALREADY_IN_USE` — "this ID number is already verified with another account". One BVN, one account: the database's answer, not an if-statement's.
5. Set `users.kyc_status = 'pending'` (and store first/last/dob — needed for name matching by the real provider later).
6. Call the provider: `check(id_hash, first_name, last_name, date_of_birth)`.
7. On `verified`: update the verification row (status, provider_ref, reason) and `users.kyc_status = 'verified'`. On `rejected`: same with 'rejected' and the reason.
8. Return the verification's public view.

`get_status(user_id)`: the user's kyc_status plus their latest verification (id_type, id_last4, status, reason, created_at). NEVER the hash, NEVER the number.

**routes.py — thin, JWT-protected:**

- `POST /api/v1/kyc/verify` — input schema: id_type (one of BVN/NIN), id_number (string, exactly 11 digits — validate in the schema too), first_name, last_name, date_of_birth (date). Output: the verification's public view + the user's new kyc_status.
- `GET /api/v1/kyc/status` — the status view.
- Both require the JWT; both scope every query by the authenticated user id (Repo-Structure rule 9 — ownership is re-checked everywhere, including here).

**schemas.py — the privacy rule in miniature:** the OUTPUT schema has NO field for the identity number or its hash — only id_type, id_last4, status, reason, created_at. What's absent can't leak.

## 5. Logging hygiene (H5, applied here)

Never log: the raw number, the hash, or the full request body of `/kyc/verify`. If you log a verification event, log user_id + id_type + id_last4 + status. A `print` debugging session that pastes a BVN into Render's logs is exactly the breach this rule exists to prevent.

## 6. Enforcing KYC later (one helper, added when you want it)

Write `require_verified(user_id)` in the kyc service: load the user's kyc_status; if it is not 'verified', raise the standard error (403, code `KYC_REQUIRED`, message "Identity verification required"). Then add it at the TOP of the money-moving service functions (deposit, run-split) — one line each. NOT in v1: the current simulated world doesn't need it, and the docs park it deliberately (B3). When real money arrives, KYC enforcement and a REAL payment provider land together — that's the honest pairing.

## 7. What to document (in `PaySplit-Design-Decisions.md`)

- Update B3 (OTP/KYC parked): "mock KYC added <date>; real provider pending" — the decision lives where it can be found.
- New section under B: the one-identity-one-account rule and the radioactive-number rule, both with their WHY (fraud prevention; breach severity).
- The scope table: KYC moves from "skipped" to "mock implemented; real provider is the trigger for enforcement".

## 8. Tests I'll write when you build it (my lane)

- Submit → verified (mock default): users.kyc_status becomes 'verified'; the response has id_last4 but NO id_number and NO id_hash anywhere.
- The same number from a DIFFERENT user → 409 IDENTITY_ALREADY_IN_USE.
- The same number RE-submitted by the SAME user → also 409 (the unique key doesn't care whose).
- Wrong shape (10 digits) → 422.
- `KYC_MOCK_FAIL=1` → rejected, status recorded, reason visible.
- Raw number never appears in: the response, the GET status output, or (structurally) the kyc_verifications table (query the table directly and assert the hash is not the number).
- Both routes require the JWT.
