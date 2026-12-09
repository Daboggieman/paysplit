"""Request/response schemas for auth — they generate the OpenAPI docs too."""

from apiflask import Schema
from apiflask.fields import Integer, List, Nested, String
from apiflask.validators import Email, Length, OneOf, Range


class SignupIn(Schema):
    email = String(required=True, validate=[Email(), Length(max=320)])
    # Minimum length only — complexity rules are parked; the HASH is what
    # protects the password at rest.
    password = String(required=True, validate=[Length(min=8, max=128)])
    pay_day = Integer(required=True, validate=[Range(min=1, max=28)])


class LoginIn(Schema):
    email = String(required=True, validate=[Email()])
    password = String(required=True, validate=[Length(min=1, max=128)])


class AccountOut(Schema):
    id = Integer()
    kind = String(validate=[OneOf(["wallet", "pot", "external", "salary_source", "in_transit"])])
    label = String()


class UserOut(Schema):
    id = Integer()
    email = String()
    pay_day = Integer()
    # NEVER password_hash in any response (Spec §8 acceptance list).


class SignupOut(Schema):
    user = Nested(UserOut)
    accounts = List(Nested(AccountOut))


class LoginOut(Schema):
    access_token = String()
    user = Nested(UserOut)
