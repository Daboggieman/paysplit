"""Auth routes: thin — validate, call the service, return JSON (Repo-Structure
rule 3). No SQL and no business logic here.
"""

from apiflask import APIBlueprint

from flask_jwt_extended import create_access_token, get_jwt_identity, jwt_required

from app.auth import schemas
from app.auth.service import authenticate, create_user, get_user
from app.errors import PaySplitError

auth_bp = APIBlueprint("auth", __name__, url_prefix="/api/v1/auth")


@auth_bp.post("/signup")
@auth_bp.input(schemas.SignupIn)
@auth_bp.output(schemas.SignupOut, status_code=201)
def signup(json_data):
    result = create_user(json_data["email"], json_data["password"], json_data["pay_day"])
    return {
        "user": result["user"],
        "accounts": result["accounts"],
    }


@auth_bp.post("/login")
@auth_bp.input(schemas.LoginIn)
@auth_bp.output(schemas.LoginOut)
def login(json_data):
    user = authenticate(json_data["email"], json_data["password"])
    # Identity is the STRING of the user id (JWT standard: strings).
    token = create_access_token(identity=str(user["id"]))
    return {"access_token": token, "user": user}


@auth_bp.get("/me")
@auth_bp.output(schemas.UserOut)
@jwt_required()
def me():
    # get_jwt_identity() is the authenticated user id — never a client-supplied one.
    user = get_user(int(get_jwt_identity()))
    if user is None:
        raise PaySplitError(404, "NOT_FOUND", "User not found.")
    return user
