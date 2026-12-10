"""Tests for the split engine — the most important tests in the repo.

The engine is a pure function: salary and rules in, allocations and leftover out.
No database, no Flask, no I/O. If these tests pass, the money maths are trusted;
everything else in PaySplit is built on top of them.

Every test that moves money asserts THE INVARIANT:
    sum(funded amounts) + leftover == salary
"""

import random

from app.engine.split import calculate_split


def make_rule(rule_id, type, value, priority):
    return {"rule_id": rule_id, "type": type, "value": value, "priority": priority}


# --- the spec's worked example ---------------------------------------------


def test_worked_example_from_spec():
    # 600,000 naira = 60,000,000 kobo.
    # Rules: 10% to A, 100,000 to mother, 50,000 to brother, 200,000 to savings.
    salary = 60_000_000
    rules = [
        make_rule(1, "percent", 1000, 1),
        make_rule(2, "fixed", 10_000_000, 2),
        make_rule(3, "fixed", 5_000_000, 3),
        make_rule(4, "fixed", 20_000_000, 4),
    ]

    result = calculate_split(salary, rules)

    amounts = {a["rule_id"]: a["amount"] for a in result["allocations"]}
    assert amounts == {1: 6_000_000, 2: 10_000_000, 3: 5_000_000, 4: 20_000_000}
    assert all(a["status"] == "funded" for a in result["allocations"])
    assert result["leftover"] == 19_000_000


# --- each rule type on its own ---------------------------------------------


def test_percent_only():
    result = calculate_split(60_000_000, [make_rule(1, "percent", 1000, 1)])

    assert result["allocations"] == [
        {"rule_id": 1, "amount": 6_000_000, "status": "funded"}
    ]
    assert result["leftover"] == 54_000_000


def test_fixed_only():
    result = calculate_split(60_000_000, [make_rule(1, "fixed", 10_000_000, 1)])

    assert result["allocations"][0]["amount"] == 10_000_000
    assert result["allocations"][0]["status"] == "funded"
    assert result["leftover"] == 50_000_000


def test_zero_rules_leaves_everything_in_wallet():
    result = calculate_split(60_000_000, [])

    assert result["allocations"] == []
    assert result["leftover"] == 60_000_000


# --- the decisions that must never quietly change ---------------------------


def test_percent_rounds_down_and_remainder_stays_in_wallet():
    # 10% of 9,999,999 kobo is 999,999.9 -> floor to 999,999.
    # The lost 0.9 kobo is part of the leftover, never "given back" to a rule.
    result = calculate_split(9_999_999, [make_rule(1, "percent", 1000, 1)])

    assert result["allocations"][0]["amount"] == 999_999
    assert result["leftover"] == 9_000_000
    assert 999_999 + result["leftover"] == 9_999_999


def test_percent_is_calculated_on_full_salary_not_what_remains():
    # Decision C3: a percent rule is always off the FULL salary.
    # If it were off "what's left", the 50% rule here would get 10,000,000
    # (50% of the 20,000,000 remaining) and be funded. It must be skipped.
    salary = 40_000_000
    rules = [
        make_rule(1, "fixed", 30_000_000, 1),
        make_rule(2, "percent", 5000, 2),
    ]

    result = calculate_split(salary, rules)

    assert result["allocations"][0] == {
        "rule_id": 1, "amount": 30_000_000, "status": "funded"
    }
    assert result["allocations"][1] == {
        "rule_id": 2, "amount": 0, "status": "skipped"
    }
    assert result["leftover"] == 10_000_000


def test_salary_too_small_skips_later_rules_funds_earlier():
    # Priority order wins: 70,000 naira covers mother (50,000), cannot cover
    # brother (100,000), and the 10% percent rule (7,000) still fits after.
    salary = 7_000_000
    rules = [
        make_rule(1, "fixed", 5_000_000, 1),
        make_rule(2, "fixed", 10_000_000, 2),
        make_rule(3, "percent", 1000, 3),
    ]

    result = calculate_split(salary, rules)

    statuses = {a["rule_id"]: a["status"] for a in result["allocations"]}
    assert statuses == {1: "funded", 2: "skipped", 3: "funded"}
    assert result["leftover"] == 1_300_000


def test_skipped_rule_records_amount_zero():
    result = calculate_split(1_000_000, [make_rule(1, "fixed", 5_000_000, 1)])

    assert result["allocations"] == [
        {"rule_id": 1, "amount": 0, "status": "skipped"}
    ]


def test_percent_100_takes_everything_and_skips_the_rest():
    salary = 25_000_000
    rules = [
        make_rule(1, "percent", 10_000, 1),
        make_rule(2, "fixed", 1_000_000, 2),
    ]

    result = calculate_split(salary, rules)

    assert result["allocations"][0] == {
        "rule_id": 1, "amount": 25_000_000, "status": "funded"
    }
    assert result["allocations"][1]["status"] == "skipped"
    assert result["leftover"] == 0


def test_zero_salary_skips_everything():
    rules = [make_rule(1, "percent", 1000, 1), make_rule(2, "fixed", 100, 2)]

    result = calculate_split(0, rules)

    assert all(a["status"] == "skipped" for a in result["allocations"])
    assert result["leftover"] == 0


def test_priority_order_is_respected_not_input_order():
    # The engine must sort by priority, not trust the order it was handed.
    salary = 6_000_000
    rules = [
        make_rule(2, "fixed", 4_000_000, 2),
        make_rule(1, "fixed", 4_000_000, 1),
    ]

    result = calculate_split(salary, rules)

    by_id = {a["rule_id"]: a["status"] for a in result["allocations"]}
    assert by_id == {1: "funded", 2: "skipped"}


# --- the invariant, hammered ------------------------------------------------


def test_invariant_holds_across_random_inputs():
    # Decision C7's payoff: with random salaries and random rule sets,
    # the books must ALWAYS balance: funded + leftover == salary.
    # Seeded, so a failure is reproducible.
    rng = random.Random(20261208)

    for _ in range(300):
        salary = rng.randint(0, 100_000_000)
        rules = []
        for rule_id in range(rng.randint(0, 6)):
            rule_type = rng.choice(["percent", "fixed"])
            if rule_type == "percent":
                value = rng.randint(1, 10_000)
            else:
                value = rng.randint(1, 200_000_000)
            rules.append(
                make_rule(rule_id, rule_type, value, rule_id + 1)
            )

        result = calculate_split(salary, rules)

        funded_total = sum(
            a["amount"] for a in result["allocations"] if a["status"] == "funded"
        )
        assert funded_total + result["leftover"] == salary
        assert result["leftover"] >= 0
        for allocation in result["allocations"]:
            assert allocation["status"] in ("funded", "skipped")
            if allocation["status"] == "skipped":
                assert allocation["amount"] == 0
