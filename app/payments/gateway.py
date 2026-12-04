"""Payment gateway abstraction. No real payments or network calls in this project."""

from dataclasses import dataclass
from typing import Protocol

from app.domain.clock import new_id


@dataclass(frozen=True)
class PaymentResult:
    """Outcome of a charge. A decline is a normal result, not an exception."""

    succeeded: bool
    reference: str | None = None
    failure_reason: str | None = None


class PaymentGateway(Protocol):
    """Charges a customer. Implementations must be safe to call with the same
    `idempotency_key` twice (real providers accept such a key and de-duplicate)."""

    def charge(self, *, order_id: str, amount_cents: int, idempotency_key: str) -> PaymentResult:
        """Charge `amount_cents` for `order_id`."""
        ...


class FakePaymentGateway:
    """Always approves. Tests inject a failing gateway to prove rollback (I5)."""

    def charge(self, *, order_id: str, amount_cents: int, idempotency_key: str) -> PaymentResult:
        """Approve the charge and return a fake reference."""
        return PaymentResult(succeeded=True, reference=f"fake_{new_id()}")
