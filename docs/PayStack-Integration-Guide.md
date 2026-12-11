# PayStack Integration Guide (Test Mode)

How to replace the simulated payment provider with PayStack in test mode, change by change, in prose pseudocode. Written for the codebase as it stands after the v1 build (December 2025). Nothing here changes the ledger, the engine, or the run flow's SAFETY rules — it changes one module's *shape* and adds one webhook.

---

## 1. The conceptual change (read this first)

Today `app/payments/provider.py` answers instantly: success or failure in the same breath. PayStack is a different *shape* of world:

- You ask it to move money → it answers **"received, pending"** — the real outcome arrives LATER, as a webhook it sends you, or when you ask "did reference X finish?"
- Transfers need a **recipient code**: PayStack's handle on a bank account, created once per destination from (account number, bank code, account name), then stored.
- The transfer you initiate carries a **reference** — and we already have a perfect one: our ledger idempotency key (`run:<run_id>:alloc:<allocation_id>:transfer`). One identity for the transfer everywhere: our ledger, PayStack, and the webhook all speak the same string.

**This is why decision E7 exists** (recorded long before PayStack): a timeout is an UNKNOWN outcome, never a failure. When PayStack doesn't answer, the money's fate is unknown — you must VERIFY by reference before doing anything. Blind retries are how a recipient gets paid twice.

**Test-mode honesty (D10, carried from the old docs):** test transfers are simulated and funded from your PayStack integration balance. Test success proves your PLUMBING works — it does not prove real banking, and it has nothing to do with detecting salary deposits. Keep saying this out loud.

## 2. Environment variables (add to `.env` and Render dashboard)

- `PAYMENT_PROVIDER` — `simulated` (default, current behavior) or `paystack`. One toggle switches the whole app's provider.
- `PAYSTACK_SECRET_KEY` — your `sk_test_...` key. Secrets from the environment only; never in the repo (E6).

Also add `requests` to requirements.txt — the HTTP library for talking to PayStack.

## 3. New migration: `migrations/004_payments.sql`

Migrations are append-only — never edit 002; add a new file. In prose:

1. `ALTER TABLE destinations ADD COLUMN recipient_code TEXT` — PayStack's recipient code, filled the first time this destination is used (or at creation).
2. `ALTER TABLE destinations ADD COLUMN bank_code TEXT` — PayStack's bank code for the account's bank, needed to create the recipient.
3. `ALTER TABLE split_run_allocations DROP CONSTRAINT split_run_allocations_status_check;` then re-add it allowing one NEW state: `('skipped','completed','failed','pending')` — because with a real provider, "we asked" is no longer "it happened". `pending` means: money is in `in_transit`, the provider has our request, the outcome has not arrived yet.
4. `split_runs` needs the same treatment: drop and re-add its status check to include `'pending'` — a run with any pending allocation is not finished.

(First find the exact constraint names with the database's own catalog if the drop fails — constraint names are auto-generated; look them up with a query against information_schema, don't guess.)

## 4. `app/payments/provider.py` — from one function to a small interface

Replace the single function with a provider INTERFACE plus two implementations plus a factory. In prose:

**The interface** — every provider must offer exactly three operations:

1. `create_recipient(bank_name, account_number, account_name)` → returns a recipient code.
2. `initiate_transfer(recipient_code, amount_kobo, reference)` → returns one of: `pending`, `success`, `failure`. NEVER `unknown` from a definitive answer — only from a timeout/network error.
3. `verify_transfer(reference)` → returns `success`, `failure`, or `unknown` (still pending at PayStack).

**SimulatedProvider** — what exists today, wrapped in this shape: create_recipient returns a fake code instantly; initiate_transfer applies the fail rate and returns success/failure immediately; verify_transfer returns the same as initiate did (nothing is ever pending in simulation).

**PaystackProvider** — the real adapter. Each operation in prose:

- `create_recipient`: send an authenticated POST to `https://api.paystack.co/transferrecipient` (Bearer header with the secret key) with body: type `nuban`, name = account_name, account_number, bank_code. You need PayStack's bank CODE, not its display name — obtain it by first calling `GET https://api.paystack.co/bank?currency=NGN` (cache the bank list in memory for the process's lifetime; it changes rarely). Return the recipient_code from the response.
- `initiate_transfer`: POST to `https://api.paystack.co/transfer` with body: source `balance`, amount in KOBO (PayStack also uses kobo — same convention, no conversion), recipient = the code, reference = OUR idempotency key, currency NGN. Map the response: `status: true` and `data.status: "success"` → success; `data.status: "pending"` (or "otp" in live mode) → pending; an explicit rejection (insufficient balance, bad recipient) → failure. If the request raises a TIMEOUT or returns a 5xx → return `unknown` — that is E7 working; it is NOT an error to raise.
- `verify_transfer`: GET `https://api.paystack.co/transfer/verify/<reference>`, same auth. Map `data.status`: `success` → success; `failed`/`reversed`/`abandoned` → failure; anything else (`pending`, `otp`) → unknown.
- Every request carries an explicit timeout (suggest 10 seconds) — a hung provider must become `unknown`, not an app hang.

**The factory** — a one-line function `get_provider()`: read `PAYMENT_PROVIDER` from the environment; `paystack` → PaystackProvider; anything else → SimulatedProvider. Every caller uses the factory and never a provider class directly — that single line is the entire switch.

## 5. `app/destinations/service.py` — recipients at creation

In prose, inside `create_destination`, when kind is `external`:

1. After validating bank fields, ask the provider (via the factory) to `create_recipient` with the bank details — resolve bank_name to bank_code first.
2. Store both `recipient_code` and `bank_code` on the destination row (the migration's new columns).
3. If recipient creation fails (network/provider error), fail the destination creation with 502-ish error — no destination exists without a working recipient, so the run flow never has to improvise.

## 6. `app/runs/service.py` — the external branch becomes three-outcome

In prose, replacing today's reserve → call → settle-or-refund:

1. Reserve exactly as today (own transaction, committed BEFORE anything else).
2. Call `initiate_transfer(recipient_code, amount, reference)` where reference = the reserve's idempotency key (so one string identifies this logical transfer forever).
3. Now THREE outcomes instead of two:
   - `success` (possible in test mode — some transfers settle immediately): settle NOW exactly as today, mark allocation completed.
   - `failure` (definitive rejection): refund NOW exactly as today, mark allocation failed, reason "transfer rejected".
   - `pending` OR `unknown`: mark the allocation **`pending`** (reason: "awaiting provider") — and DO NOT settle, DO NOT refund, DO NOT retry. The money sits in `in_transit`, exactly where decision E1 says it must be. The run's status becomes `pending` (see the migration) and the run row stays unfinished.
4. The run's final status: only set `completed` / `completed_with_failures` when NO allocation is pending anymore. If any are pending, the run stays pending — the webhook or the verify job finishes it later.

Everything else in the run flow — the engine, pots, the double-split guard, per-movement transactions, the payment call OUTSIDE any transaction — stays exactly as built.

## 7. NEW: the webhook route — `app/webhooks/routes.py` + blueprint

A webhook is PayStack CALLING US. Register a blueprint WITHOUT the JWT guard (PayStack has no user account) but WITH signature verification — this is the old docs' section 5.6, now real. In prose:

1. Route: `POST /api/v1/webhooks/paystack`, accepting the RAW request body.
2. Read the request body as RAW BYTES — never re-serialized JSON (a single changed space breaks the signature; re-serializing changes spaces).
3. Compute HMAC-SHA512 of those raw bytes using `PAYSTACK_SECRET_KEY`, and compare it in constant time (Python's hmac.compare_digest) with the `x-paystack-signature` header. Mismatch → respond 401 and log a warning (never process; never leak why beyond "invalid signature").
4. Parse the verified JSON. Dispatch on `event`:
   - `transfer.success`: the `data.reference` is OUR idempotency key. Perform the SETTLE movement (in_transit → destination account) using the settle idempotency key `run:<r>:alloc:<a>:settle` — same keys as today. Then mark that allocation completed, and if the run has no pending allocations left, finalize the run status.
   - `transfer.failed` (and `transfer.reversed`): perform the REFUND movement (in_transit → wallet) with the refund key, mark the allocation failed with the provider's reason, finalize the run if nothing else is pending.
   - Anything else: acknowledge and ignore.
5. ALWAYS respond 200 quickly (a small JSON ack). PayStack retries webhooks it didn't ack — and our replays are harmless because THE LEDGER'S UNIQUE IDEMPOTENCY KEY already dedupes: a second settle for the same key returns "already posted" and changes nothing. Our existing guard covers webhook replays for free — this is the payoff of building idempotency first.
6. To find the destination/in_transit account ids from the reference: parse the run and allocation ids out of the reference string, or (cleaner) load the allocation row by those ids and join its destination's account. All lookups by our own keys — never by trusting amounts or user ids in the webhook payload (an attacker can't forge the signature, but stay in the habit of trusting only our database).

## 8. NEW: the verify/reconcile job — `scripts/reconcile_transfers.py`

Webhooks get missed (deployments restart, networks drop). The verify job is the safety net that makes missed webhooks a latency problem, not a money problem. In prose:

1. Find every allocation whose status is `pending`.
2. For each, rebuild its transfer reference (the reserve's key), call `verify_transfer(reference)`.
3. `success` → settle + mark completed (same code path as the webhook — share it; write the settle/complete logic ONCE in the runs service and call it from both).
4. `failure` → refund + mark failed (same).
5. `unknown` → leave pending, move on; it'll be picked up next pass.
6. Log each outcome. This job is idempotent by construction — the ledger keys make double-settling impossible.
7. Schedule it next to the daily cron (any external scheduler; on the free tier even every-5-minutes from a cron service works, it's cheap queries).

## 9. What to document (in `PaySplit-Design-Decisions.md`)

- New section B5: "PayStack test mode is the first real provider" — the D10 honesty line, the async shape, the three outcomes.
- Update E7: it is no longer dormant — the `pending`/`unknown` path is now real code.
- Update the scope-cut table: "transfer retries" — still cut; the verify job is NOT a retry, it's a status check.

## 10. Tests I'll write when you build it (my lane)

- Provider mapping: fake HTTP layer; success/pending/failure/timeout→unknown for all three operations.
- Webhook: valid signature processed; tampered signature rejected 401; replayed webhook causes NO second movement (the idempotency proof).
- Run flow: a pending allocation leaves money in in_transit and the run pending; the webhook settle finishes it; the verify job finishes a MISSED webhook.
