"""History: read-only views over the append-only record. Paginated, and
ALWAYS scoped to the requesting user (Repo-Structure rule 9).
"""

from app.db import get_connection

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


def _page_args(page: int, page_size: int) -> tuple[int, int]:
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    page = max(1, page)
    return page, (page - 1) * page_size


def ledger_history(user_id: int, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> dict:
    page, offset = _page_args(page, page_size)

    with get_connection() as conn, conn.cursor() as cur:
        # Paginate TRANSACTIONS (never the flattened entry rows — a two-sided
        # movement must never be split across pages), then fetch their entries.
        cur.execute(
            "SELECT t.id, t.kind, t.description, t.created_at "
            "FROM ledger_transactions t "
            "WHERE t.user_id = %s "
            "ORDER BY t.created_at DESC, t.id DESC "
            "LIMIT %s OFFSET %s",
            (user_id, page_size, offset),
        )
        tx_rows = cur.fetchall()

        cur.execute(
            "SELECT COUNT(*) FROM ledger_transactions WHERE user_id = %s",
            (user_id,),
        )
        total_transactions = cur.fetchone()[0]

        tx_ids = [row[0] for row in tx_rows]
        entries_by_tx: dict[int, list[dict]] = {tx_id: [] for tx_id in tx_ids}
        if tx_ids:
            # Entries belong to the user's own accounts; the tx_ids already
            # came from a user-scoped query (Repo-Structure rule 9).
            cur.execute(
                "SELECT e.transaction_id, a.label, a.kind, e.amount "
                "FROM ledger_entries e "
                "JOIN accounts a ON a.id = e.account_id "
                "WHERE e.transaction_id = ANY(%s) "
                "ORDER BY e.id",
                (tx_ids,),
            )
            for tx_id, label, account_kind, amount in cur.fetchall():
                entries_by_tx[tx_id].append(
                    {"account_label": label, "account_kind": account_kind, "amount": amount}
                )

    transactions = [
        {
            "id": tx_id,
            "kind": kind,
            "description": description,
            "created_at": created_at.isoformat() if created_at else None,
            "entries": entries_by_tx[tx_id],
        }
        for tx_id, kind, description, created_at in tx_rows
    ]

    return {
        "transactions": transactions,
        "page": page,
        "page_size": page_size,
        "total_transactions": total_transactions,
    }


def runs_history(user_id: int, page: int = 1, page_size: int = DEFAULT_PAGE_SIZE) -> dict:
    page, offset = _page_args(page, page_size)

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT r.id, r.cycle_key, r.deposit_amount, r.leftover_amount, "
            "       r.status, r.created_at, r.finished_at "
            "FROM split_runs r "
            "WHERE r.user_id = %s "
            "ORDER BY r.created_at DESC, r.id DESC "
            "LIMIT %s OFFSET %s",
            (user_id, page_size, offset),
        )
        run_rows = cur.fetchall()

        cur.execute(
            "SELECT COUNT(*) FROM split_runs WHERE user_id = %s", (user_id,)
        )
        total_runs = cur.fetchone()[0]

        # All allocations for this page of runs, in ONE query.
        run_ids = [row[0] for row in run_rows]
        allocations_by_run: dict[int, list[dict]] = {run_id: [] for run_id in run_ids}
        if run_ids:
            cur.execute(
                "SELECT al.run_id, d.label, al.amount, al.status, al.reason "
                "FROM split_run_allocations al "
                "JOIN destinations d ON d.id = al.destination_id "
                "WHERE al.run_id = ANY(%s) "
                "ORDER BY al.id",
                (run_ids,),
            )
            for run_id, label, amount, status, reason in cur.fetchall():
                allocations_by_run[run_id].append(
                    {"destination_label": label, "amount": amount, "status": status, "reason": reason}
                )

    runs = [
        {
            "id": row[0],
            "cycle_key": row[1],
            "deposit_amount": row[2],
            "leftover_amount": row[3],
            "status": row[4],
            "created_at": row[5].isoformat() if row[5] else None,
            "finished_at": row[6].isoformat() if row[6] else None,
            "allocations": allocations_by_run[row[0]],
        }
        for row in run_rows
    ]

    return {
        "runs": runs,
        "page": page,
        "page_size": page_size,
        "total_runs": total_runs,
    }
