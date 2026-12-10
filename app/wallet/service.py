"""Wallet overview: the user's spendable balance and their pots.

The wallet is just the account of kind 'wallet' — its balance is derived
from the ledger, never stored.
"""

from app.ledger.service import balances_for_user


def wallet_overview(user_id: int) -> dict:
    accounts = balances_for_user(user_id)

    wallet = next((a for a in accounts if a["kind"] == "wallet"), None)
    pots = [a for a in accounts if a["kind"] == "pot"]

    return {
        "wallet_balance": wallet["balance"] if wallet else 0,
        "pots": [{"id": p["id"], "label": p["label"], "balance": p["balance"]} for p in pots],
        "total_in_pots": sum(p["balance"] for p in pots),
    }
