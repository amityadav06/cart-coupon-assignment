"""Test doubles."""

import threading
from dataclasses import dataclass, field

from app.payments.gateway import PaymentResult


@dataclass
class RecordingPaymentGateway:
    """Records every charge attempt; can be told to decline or to crash.

    Thread-safe so concurrency tests can count charges exactly.
    """

    decline: bool = False
    crash: bool = False
    charges: list[int] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def charge(self, *, order_id: str, amount_cents: int, idempotency_key: str) -> PaymentResult:
        """Record the attempt, then approve, decline or raise as configured."""
        with self._lock:
            self.charges.append(amount_cents)
        if self.crash:
            raise RuntimeError("payment provider exploded")
        if self.decline:
            return PaymentResult(succeeded=False, failure_reason="card_declined")
        return PaymentResult(succeeded=True, reference=f"test_{order_id}")
