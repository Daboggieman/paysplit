"""The simulated payment provider — the ONLY place a real provider would
ever plug in (Design Decisions B1 / Spec §6).

One function, one job: pretend to move money to an external destination.
It "touches the outside" (randomness) — that is the ONE impurity allowed
in this module, and it is how the refund path gets tested for free.

When a REAL provider replaces this, the rule recorded in Design Decisions
E7 applies: a timeout is an UNKNOWN outcome, never a failure. Verify by the
same stable reference before any retry — never blindly resend, or a
slow-but-successful transfer gets paid twice.
"""

import os
import random


def _fail_rate() -> float:
    """How often transfers fail (0 to 1), from the environment.
    PAYMENTS_FAIL_RATE=0.3 -> 30% of transfers fail. Default 0: never fail."""
    try:
        return float(os.getenv("PAYMENTS_FAIL_RATE", "0"))
    except ValueError:
        return 0.0


def send_transfer(destination_label: str, amount_kobo: int, fail_rate: float | None = None) -> str:
    """Simulate one external transfer.

    Returns "success" or "failure" — never raises for a declined transfer;
    failure is a NORMAL, handled outcome (refund path), not an exception.
    """
    if amount_kobo <= 0:
        raise ValueError("a transfer of nothing is not a transfer")

    rate = _fail_rate() if fail_rate is None else fail_rate
    if random.random() < rate:
        return "failure"
    return "success"
