"""Run-split orchestration (Spec §5, as amended by Design Decisions E4/H2):
one run per user per pay cycle; each LEDGER MOVEMENT commits in its own
database transaction; the payment call happens OUTSIDE any transaction.

Money is never in the air: reserve -> (call, nothing open) -> settle or refund.
A crash mid-run leaves the run 'running' and its money parked in in_transit.
"""

from datetime import date

import psycopg

from app.db import get_connection
from app.engine.split import calculate_split
from app.ledger.service import account_id_by_kind, post_transaction
from app.payments.provider import send_transfer


def current_cycle_key() -> str:
    """The pay period a run belongs to, e.g. '2026-12' (Database doc §9)."""
    return date.today().strftime("%Y-%m")


def cycle_deposit_amount(user_id: int, cycle_key: str) -> int:
    """The salary that arrived in this cycle — read from the cycle's DEPOSIT
    ledger transaction (idempotency key 'deposit:<user>:<cycle>'), NOT from
    the wallet balance.

    Why it matters: the wallet still holds prior leftovers. Splitting the
    wallet would re-offer old money to the rules and make percent rules
    compound month over month (review finding, 2026-12-09). The spec fixes
    the percent base to the full salary (C3) — that salary is what was
    deposited in THIS cycle. When no deposit exists, fall back to the
    wallet (cron runs still split something rather than nothing).
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT e.amount FROM ledger_entries e "
            "JOIN ledger_transactions t ON t.id = e.transaction_id "
            "WHERE t.idempotency_key = %s AND e.amount > 0",
            (f"deposit:{user_id}:{cycle_key}",),
        )
        row = cur.fetchone()

    if row is not None:
        return row[0]

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0)::BIGINT FROM ledger_entries "
            "WHERE account_id = (SELECT id FROM accounts "
            "WHERE user_id = %s AND kind = 'wallet')",
            (user_id,),
        )
        return cur.fetchone()[0]


def run_split(user_id: int, cycle_key: str, deposit_amount: int) -> dict:
    """Split one salary for one cycle. Idempotent: a second call for the
    same (user, cycle) is refused by the database's unique key and returns
    {'status': 'already_split'} without touching a single balance."""
    with get_connection() as conn, conn.cursor() as cur:
        try:
            cur.execute(
                "INSERT INTO split_runs (user_id, cycle_key, deposit_amount) "
                "VALUES (%s, %s, %s) RETURNING id",
                (user_id, cycle_key, deposit_amount),
            )
            run_id = cur.fetchone()[0]
        except psycopg.errors.UniqueViolation:
            return {"run_id": None, "status": "already_split", "allocations": [], "leftover": None}

    wallet_id = account_id_by_kind(user_id, "wallet")
    in_transit_id = account_id_by_kind(user_id, "in_transit")

    rules_by_id = _load_active_rules(user_id)
    engine_rules = [meta["engine_rule"] for meta in rules_by_id.values()]
    result = calculate_split(deposit_amount, engine_rules)

    any_failed = False
    allocations_out = []

    for allocation in result["allocations"]:
        meta = rules_by_id[allocation["rule_id"]]

        if allocation["status"] == "skipped":
            allocation_id = _insert_allocation(
                run_id, meta, amount=0, status="skipped", reason="not enough balance"
            )
            allocations_out.append({"rule_id": allocation["rule_id"], "status": "skipped", "amount": 0})
            continue

        allocation_id = _insert_allocation(run_id, meta, amount=allocation["amount"], status="completed")

        if meta["kind"] == "pot":
            # Internal: one movement, cannot fail, no payment provider.
            post_transaction(
                user_id=user_id,
                kind="pot_transfer",
                idempotency_key=f"run:{run_id}:alloc:{allocation_id}:pot",
                entries=[(wallet_id, -allocation["amount"]), (meta["account_id"], allocation["amount"])],
                run_id=run_id,
                allocation_id=allocation_id,
                description=f"Split to pot {meta['label']}",
            )
        else:
            # External, in three steps. EACH movement commits in its own
            # transaction; the provider call happens with NOTHING open.
            post_transaction(
                user_id=user_id,
                kind="reserve",
                idempotency_key=f"run:{run_id}:alloc:{allocation_id}:reserve",
                entries=[(wallet_id, -allocation["amount"]), (in_transit_id, allocation["amount"])],
                run_id=run_id,
                allocation_id=allocation_id,
                description=f"Reserve for {meta['label']}",
            )

            outcome = send_transfer(meta["label"], allocation["amount"])

            if outcome == "success":
                post_transaction(
                    user_id=user_id,
                    kind="settle",
                    idempotency_key=f"run:{run_id}:alloc:{allocation_id}:settle",
                    entries=[(in_transit_id, -allocation["amount"]), (meta["account_id"], allocation["amount"])],
                    run_id=run_id,
                    allocation_id=allocation_id,
                    description=f"Settled transfer to {meta['label']}",
                )
            else:
                # Immediate refund, no retries in v1 (Design Decisions E2).
                post_transaction(
                    user_id=user_id,
                    kind="refund",
                    idempotency_key=f"run:{run_id}:alloc:{allocation_id}:refund",
                    entries=[(in_transit_id, -allocation["amount"]), (wallet_id, allocation["amount"])],
                    run_id=run_id,
                    allocation_id=allocation_id,
                    description=f"Refund after failed transfer to {meta['label']}",
                )
                _mark_allocation(allocation_id, "failed", "transfer failed")
                any_failed = True

        allocations_out.append(
            {"rule_id": allocation["rule_id"], "status": "completed", "amount": allocation["amount"]}
        )

    run_status = "completed_with_failures" if any_failed else "completed"
    leftover = result["leftover"]

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE split_runs "
            "SET leftover_amount = %s, status = %s, finished_at = now() "
            "WHERE id = %s",
            (leftover, run_status, run_id),
        )

    return {"run_id": run_id, "status": run_status, "allocations": allocations_out, "leftover": leftover}


def _load_active_rules(user_id: int) -> dict[int, dict]:
    """Active rules in priority order, joined with everything the movement
    needs (destination kind, the destination's LEDGER account id, label)."""
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.id, r.type, r.value, r.priority, d.kind, a.id, d.label, d.id "
            "FROM split_rules r "
            "JOIN destinations d ON d.id = r.destination_id "
            "JOIN accounts a ON a.id = d.account_id "
            "WHERE r.user_id = %s AND r.active "
            "ORDER BY r.priority",
            (user_id,),
        )
        rows = cur.fetchall()

    rules: dict[int, dict] = {}
    for row in rows:
        rule_id, rule_type, value, priority, dest_kind, account_id, label, destination_id = row
        rules[rule_id] = {
            "engine_rule": {"rule_id": rule_id, "type": rule_type, "value": value, "priority": priority},
            "kind": dest_kind,
            "account_id": account_id,
            "label": label,
            "destination_id": destination_id,
        }
    return rules


def _insert_allocation(run_id: int, meta: dict, amount: int, status: str, reason: str | None = None) -> int:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO split_run_allocations (run_id, rule_id, destination_id, amount, status, reason) "
            "VALUES (%s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            (run_id, meta["engine_rule"]["rule_id"], meta["destination_id"], amount, status, reason),
        )
        return cur.fetchone()[0]


def _mark_allocation(allocation_id: int, status: str, reason: str) -> None:
    # split_run_allocations is a RECORD of the run, not the ledger: updating
    # the outcome here is correct (only ledger rows are append-only).
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE split_run_allocations SET status = %s, reason = %s WHERE id = %s",
            (status, reason, allocation_id),
        )
