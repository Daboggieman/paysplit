"""Rules routes: thin — validate, call the service, return JSON."""

from apiflask import APIBlueprint
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.errors import PaySplitError
from app.rules import schemas
from app.rules.service import create_rule, deactivate_rule, list_rules, preview

rules_bp = APIBlueprint("rules", __name__, url_prefix="/api/v1/rules")


@rules_bp.get("")
@rules_bp.output(schemas.RuleOut(many=True))
@jwt_required()
def list_all():
    return list_rules(int(get_jwt_identity()))


@rules_bp.post("")
@rules_bp.input(schemas.RuleIn)
@rules_bp.output(schemas.RuleOut, status_code=201)
@jwt_required()
def create(json_data):
    return create_rule(
        user_id=int(get_jwt_identity()),
        rule_type=json_data["type"],
        value=json_data["value"],
        priority=json_data["priority"],
        destination_id=json_data["destination_id"],
    )


@rules_bp.delete("/<int:rule_id>")
@rules_bp.output({}, status_code=204)
@jwt_required()
def deactivate(rule_id: int):
    deactivate_rule(int(get_jwt_identity()), rule_id)
    return ""


@rules_bp.post("/preview")
@rules_bp.input(schemas.PreviewIn)
@rules_bp.output(schemas.PreviewOut)
@jwt_required()
def preview_split(json_data):
    return preview(int(get_jwt_identity()), json_data["salary"])
