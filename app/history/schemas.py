"""Schemas for the history endpoints (GET /ledger, GET /runs)."""

from apiflask import Schema
from apiflask.fields import Integer, List, Nested, String


class LedgerEntryOut(Schema):
    account_label = String()
    account_kind = String()
    amount = Integer()  # signed kobo: negative out, positive in


class LedgerTransactionOut(Schema):
    id = Integer()
    kind = String()
    description = String()
    created_at = String()
    entries = List(Nested(LedgerEntryOut))


class RunAllocationOut(Schema):
    destination_label = String()
    amount = Integer()
    status = String()
    reason = String()


class RunOut(Schema):
    id = Integer()
    cycle_key = String()
    deposit_amount = Integer()
    leftover_amount = Integer()
    status = String()
    created_at = String()
    finished_at = String()
    allocations = List(Nested(RunAllocationOut))
