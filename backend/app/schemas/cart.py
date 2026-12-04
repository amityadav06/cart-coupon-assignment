from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.models.cart import CartStatus


# StrictInt rejects "2", 2.5 and booleans; unknown fields are rejected.
class AddItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(min_length=1)
    quantity: StrictInt = Field(gt=0)


class UpdateItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: StrictInt = Field(gt=0)  # 0 is invalid, use DELETE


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
