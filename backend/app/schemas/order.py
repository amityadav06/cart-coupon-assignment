from pydantic import BaseModel, ConfigDict, Field, StrictInt


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon_code: str | None = Field(default=None, min_length=1, max_length=64)
    # If set and different from the computed total, checkout fails with PRICE_CHANGED.
    expected_total_cents: StrictInt | None = Field(default=None, ge=0)


class OrderItem(BaseModel):
    product_id: str
    product_name: str
    unit_price_cents: int
    quantity: int
    line_total_cents: int


class Order(BaseModel):
    id: str
    order_number: int
    cart_id: str
    items: list[OrderItem]
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    coupon_code: str | None
    coupon_percent_applied: int | None
    created_at: str
