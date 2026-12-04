from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.models import CartStatus, CouponStatus

# Requests: StrictInt rejects "2", 2.5 and booleans; unknown fields are rejected.


class AddItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(min_length=1)
    quantity: StrictInt = Field(gt=0)


class UpdateItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: StrictInt = Field(gt=0)  # 0 is invalid, use DELETE


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon_code: str | None = Field(default=None, min_length=1, max_length=64)
    # If set and different from the computed total, checkout fails with PRICE_CHANGED.
    expected_total_cents: StrictInt | None = Field(default=None, ge=0)


# Responses


class Product(BaseModel):
    id: str
    name: str
    unit_price_cents: int
    stock_quantity: int


class CartItem(BaseModel):
    product_id: str
    product_name: str
    quantity: int
    unit_price_cents: int  # current price
    unit_price_at_add_cents: int
    price_changed: bool
    line_total_cents: int


class Cart(BaseModel):
    id: str
    status: CartStatus
    items: list[CartItem]
    subtotal_cents: int  # indicative, checkout re-prices
    created_at: str
    updated_at: str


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


class Coupon(BaseModel):
    id: str
    code: str
    milestone: int
    discount_percent: int
    status: CouponStatus
    created_at: str
    redeemed_at: str | None
    redeemed_order_id: str | None


class CouponProgress(BaseModel):
    successful_orders: int
    every_n_orders: int
    discount_percent: int  # applied to the next generated coupon
    claimable_milestone: int | None  # a coupon can be generated now for this milestone
    orders_until_next_milestone: int


class ProductSales(BaseModel):
    product_id: str
    product_name: str
    quantity_sold: int
    revenue_cents: int


class CouponCounts(BaseModel):
    generated: int
    available: int
    redeemed: int


# gross - discounts = net, and every figure is a sum over the stored orders.
class Report(BaseModel):
    total_orders: int
    quantity_sold_by_product: list[ProductSales]
    gross_revenue_cents: int
    total_discounts_cents: int
    net_revenue_cents: int
    coupons: CouponCounts


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, object] = Field(default_factory=dict)
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


def error_responses(*statuses: int) -> dict[int | str, dict[str, object]]:
    # Documents the error body in OpenAPI for the given statuses.
    return {status: {"model": ErrorResponse} for status in statuses}
