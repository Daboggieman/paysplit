"""Simulation endpoints (Spec §4): fake salary arrival and a manual split.

DEVELOPMENT-ONLY (Design Decisions H1): each route is gated by
SIMULATION_ENABLED — the gate is read from app config at request time, so
tests can flip it. When the gate is closed the endpoints answer 404: in
production they don't just refuse, they don't appear to exist at all.
"""

from apiflask import APIBlueprint
from flask import current_app
from flask_jwt_extended import get_jwt_identity, jwt_required

from apiflask.fields import Integer
from apiflask.validators import Range
from apiflask import Schema

from app.db import get_connection
from app.errors import PaySplitError
from app.ledger.service import account_id_by_kind, post_transaction
from app.runs.service import current_cycle_key, run_split

simulate_bp = APIBlueprint("simulate", __name__, url_prefix="/api/v1/simulate")


class DepositIn(Schema):
    # The simulated salary, in kobo.
    amount = Integer(required=True, validate=[Range(min=1)])


class RunSplitIn(Schema):
    # Optional: the salary to split. Defaults to the wallet's current
    # balance (the simulated salary that arrived).
    deposit_amount = Integer(required=False, validate=[Range(min=1)])


def _ensure_gate_open():
    if not current_app.config.get("SIMULATION_ENABLED", False):
        # 404, not 403: in production these endpoints must not even exist.
        raise PaySplitError(404, "NOT_FOUND", "Resource not found.")


@simulate_bp.post("/deposit")
@simulate_bp.input(DepositIn)
@jwt_required()
def deposit(json_data):
    _ensure_gate_open()
    user_id = int(get_jwt_identity())
    amount = json_data["amount"]

    # One deposit per pay cycle: the same key posted twice is a no-op, so
    # a client retry can never mint money twice (idempotency, Spec §7).
    result = post_transaction(
        user_id=user_id,
        kind="deposit",
        idempotency_key=f"deposit:{user_id}:{current_cycle_key()}",
        entries=[
            (account_id_by_kind(user_id, "salary_source"), -amount),
            (account_id_by_kind(user_id, "wallet"), amount),
        ],
        description="Simulated salary deposit",
    )

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0)::BIGINT FROM ledger_entries "
            "WHERE account_id = (SELECT id FROM accounts "
            "WHERE user_id = %s AND kind = 'wallet')",
            (user_id,),
        )
        wallet_balance = cur.fetchone()[0]

    return {
        "credited": not result["already_posted"],
        "wallet_balance": wallet_balance,
    }


@simulate_bp.post("/run-split")
@simulate_bp.input(RunSplitIn)
@jwt_required()
def trigger_split(json_data):
    _ensure_gate_open()
    user_id = int(get_jwt_identity())

    wallet_balance = _wallet_balance(user_id)
    deposit_amount = json_data.get("deposit_amount")
    if deposit_amount is None:
        deposit_amount = wallet_balance
    if deposit_amount <= 0:
        # Empty wallet: a clean 422, not a database CHECK violation (500).
        raise PaySplitError(
            422,
            "NOTHING_TO_SPLIT",
            "No money in the wallet and no deposit_amount given — deposit a salary first.",
        )
    if deposit_amount > wallet_balance:
        raise PaySplitError(
            422,
            "DEPOSIT_EXCEEDS_WALLET",
            "The amount to split cannot exceed the wallet balance "
            "(the engine never allocates money that isn't there).",
        )

    return run_split(user_id, current_cycle_key(), deposit_amount)


def _wallet_balance(user_id: int) -> int:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COALESCE(SUM(amount), 0)::BIGINT FROM ledger_entries "
            "WHERE account_id = (SELECT id FROM accounts "
            "WHERE user_id = %s AND kind = 'wallet')",
            (user_id,),
        )
        return cur.fetchone()[0]
