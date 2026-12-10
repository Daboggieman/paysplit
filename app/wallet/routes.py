"""Wallet routes: thin."""

from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.wallet.service import wallet_overview

wallet_bp = APIBlueprint("wallet", __name__, url_prefix="/api/v1/wallet")


@wallet_bp.get("")
@jwt_required()
def get_wallet():
    return wallet_overview(int(get_jwt_identity()))
