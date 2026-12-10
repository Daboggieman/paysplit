"""History routes: thin."""

from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.history import schemas
from app.history.service import ledger_history, runs_history

history_bp = APIBlueprint("history", __name__, url_prefix="/api/v1")


@history_bp.get("/ledger")
@history_bp.output(schemas.LedgerTransactionOut(many=True))
@jwt_required()
def get_ledger():
    from flask import request

    result = ledger_history(
        int(get_jwt_identity()),
        page=request.args.get("page", 1, type=int),
        page_size=request.args.get("page_size", 20, type=int),
    )
    return result["transactions"]


@history_bp.get("/runs")
@history_bp.output(schemas.RunOut(many=True))
@jwt_required()
def get_runs():
    from flask import request

    result = runs_history(
        int(get_jwt_identity()),
        page=request.args.get("page", 1, type=int),
        page_size=request.args.get("page_size", 20, type=int),
    )
    return result["runs"]
