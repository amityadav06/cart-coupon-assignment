from pydantic import BaseModel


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
