from dataclasses import dataclass


@dataclass(frozen=True)
class IdempotencyRecord:
    request_hash: str
    order_id: str
