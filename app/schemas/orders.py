"""Checkout request and order response models."""

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class CheckoutRequest(BaseModel):
    """Optional body of POST /carts/{id}/checkout.

    `expected_total_cents`: if given and different from the computed total, checkout
    fails with 409 PRICE_CHANGED and changes nothing.
    """

    model_config = ConfigDict(extra="forbid")

    expected_total_cents: StrictInt | None = Field(default=None, ge=0)


class OrderItemResponse(BaseModel):
    """One charged line, exactly as it was at checkout."""

    model_config = ConfigDict(from_attributes=True)

    product_id: str
    product_name: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


class OrderResponse(BaseModel):
    """A placed order. Always satisfies total = subtotal - discount."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    order_number: int
    cart_id: str
    items: list[OrderItemResponse]
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    coupon_code: str | None
    coupon_percent_applied: int | None
    created_at: str
