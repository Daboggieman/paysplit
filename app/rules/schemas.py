"""Request/response schemas for split rules and the preview endpoint."""

from apiflask import Schema
from apiflask.fields import Boolean, Integer, List, Nested, String
from apiflask.validators import Length, OneOf, Range


class RuleIn(Schema):
    type = String(required=True, validate=[OneOf(["percent", "fixed"])])
    # Basis points for percent (1..10000), kobo for fixed (>= 1). The
    # database CHECKs backstop both; the Range keeps bad values out early.
    value = Integer(required=True, validate=[Range(min=1)])
    priority = Integer(required=True, validate=[Range(min=1)])
    destination_id = Integer(required=True)


class RuleOut(Schema):
    id = Integer()
    type = String()
    value = Integer()
    priority = Integer()
    destination_id = Integer()
    destination_label = String()
    active = Boolean()


class PreviewIn(Schema):
    # The salary to split, in kobo — a dry run, nothing moves.
    salary = Integer(required=True, validate=[Range(min=1)])


class AllocationOut(Schema):
    rule_id = Integer()
    destination_id = Integer()
    destination_label = String()
    amount = Integer()
    status = String()


class PreviewOut(Schema):
    allocations = List(Nested(AllocationOut))
    leftover = Integer()
