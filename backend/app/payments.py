from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PaymentResult:
    succeeded: bool
    reference: str | None = None
    failure_reason: str | None = None


class PaymentGateway(Protocol):
    def charge(
        self, *, order_id: str, amount_cents: int, idempotency_key: str
    ) -> PaymentResult: ...


# Always approves. Tests inject a declining gateway to prove rollback (I5).
class FakePaymentGateway:
    def charge(self, *, order_id: str, amount_cents: int, idempotency_key: str) -> PaymentResult:
        return PaymentResult(succeeded=True, reference=f"fake_{order_id}")
