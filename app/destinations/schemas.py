"""Request/response schemas for destinations.

Account numbers are masked to their LAST FOUR digits in every response
(Design Decisions H5) — the full number exists only in the database.
"""

from apiflask import Schema
from apiflask.fields import Boolean, Integer, String
from apiflask.validators import Length, OneOf, Regexp


class DestinationIn(Schema):
    label = String(required=True, validate=[Length(min=1, max=120)])
    kind = String(required=True, validate=[OneOf(["pot", "external"])])
    # Simulated bank details — required when kind is 'external', forbidden
    # when 'pot' (the service + the database CHECK both enforce this pair).
    bank_name = String(validate=[Length(min=1, max=120)])
    account_number = String(validate=[Regexp(r"^\d{10}$")])  # simulated: 10 digits
    account_name = String(validate=[Length(min=1, max=120)])


class DestinationOut(Schema):
    id = Integer()
    label = String()
    kind = String()
    masked_account_number = String()
    active = Boolean()
