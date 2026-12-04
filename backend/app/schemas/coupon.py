from pydantic import BaseModel

from app.models.coupon import CouponStatus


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
