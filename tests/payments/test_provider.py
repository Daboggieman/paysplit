"""Simulated provider tests: success by default, configurable failure,
and the zero-transfer guard. Deterministic — no seed flakiness.
"""

import pytest

from app.payments.provider import send_transfer


def test_success_by_default():
    assert send_transfer("Mother", 10_000_000, fail_rate=0.0) == "success"


def test_total_failure_rate_always_fails():
    assert send_transfer("Mother", 10_000_000, fail_rate=1.0) == "failure"


def test_never_raises_on_failure():
    # Failure is a normal outcome (the refund path), not an exception.
    for _ in range(50):
        result = send_transfer("Mother", 10_000_000, fail_rate=0.5)
        assert result in ("success", "failure")


def test_zero_amount_transfer_is_a_bug_not_an_outcome():
    with pytest.raises(ValueError):
        send_transfer("Mother", 0, fail_rate=0.0)
