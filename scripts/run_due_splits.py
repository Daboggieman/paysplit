"""Cron entry point: run due splits (Spec §5, build step 8).

Runs on a schedule (Render cron job): finds every user whose pay day has
arrived this month and whose CURRENT cycle hasn't been split yet, and
splits their wallet balance for them.

The selection query (settling the open item in Design Decisions §G):

    due = (today's day-of-month >= pay_day)  AND  no split_runs row
          exists for (user, current cycle key)

Why this shape:
* pay_day is capped at 28 by the database (001), so "pay day reached this
  month" is always true from pay_day until month end — no short-month
  wrap-around logic exists to get wrong.
* The (user, cycle_key) existence check uses NOT EXISTS, but the REAL guard
  is the unique key on split_runs: even if this script runs twice at the
  same moment, the second insert dies on the unique constraint (E3) and
  run_split returns already_split. The database is the guard, not this query.

The script REUSES app code (Repo-Structure rule 8): run_split() is the one
implementation; nothing is copied here.
"""

from app.db import get_connection
from app.ledger.service import account_id_by_kind
from app.runs.service import current_cycle_key, run_split


def find_due_users(cycle_key: str) -> list[int]:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT u.id FROM users u "
            "WHERE EXTRACT(DAY FROM now()) >= u.pay_day "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM split_runs r "
            "  WHERE r.user_id = u.id AND r.cycle_key = %s"
            ") "
            "ORDER BY u.id",
            (cycle_key,),
        )
        return [row[0] for row in cur.fetchall()]


def _wallet_balance(user_id: int) -> int:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0)::BIGINT FROM ledger_entries "
            "WHERE account_id = %s",
            (account_id_by_kind(user_id, "wallet"),),
        )
        return cur.fetchone()[0]


def main() -> int:
    cycle_key = current_cycle_key()
    due_users = find_due_users(cycle_key)

    if not due_users:
        print(f"{cycle_key}: no users due")
        return 0

    print(f"{cycle_key}: {len(due_users)} user(s) due")
    exit_code = 0
    for user_id in due_users:
        # The simulated salary = whatever sits in the wallet (arrived via
        # the deposit endpoint). Nothing in the wallet -> everything skipped.
        deposit_amount = _wallet_balance(user_id)
        if deposit_amount <= 0:
            print(f"  user {user_id}: wallet empty, nothing to split")
            continue

        result = run_split(user_id, cycle_key, deposit_amount)
        print(
            f"  user {user_id}: run {result['run_id']} -> {result['status']}, "
            f"leftover {result['leftover']}"
        )
        if result["status"] == "completed_with_failures":
            exit_code = 1  # visible to the cron logs; never retried (E2)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
