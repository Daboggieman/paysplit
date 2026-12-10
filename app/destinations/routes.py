"""Destination routes: thin — validate, call the service, return JSON."""

from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.destinations import schemas
from app.destinations.service import create_destination, list_destinations

destinations_bp = APIBlueprint("destinations", __name__, url_prefix="/api/v1/destinations")


@destinations_bp.get("")
@destinations_bp.output(schemas.DestinationOut(many=True))
@jwt_required()
def list_all():
    return list_destinations(int(get_jwt_identity()))


@destinations_bp.post("")
@destinations_bp.input(schemas.DestinationIn)
@destinations_bp.output(schemas.DestinationOut, status_code=201)
@jwt_required()
def create(json_data):
    return create_destination(
        user_id=int(get_jwt_identity()),
        label=json_data["label"],
        kind=json_data["kind"],
        bank_name=json_data.get("bank_name"),
        account_number=json_data.get("account_number"),
        account_name=json_data.get("account_name"),
    )
