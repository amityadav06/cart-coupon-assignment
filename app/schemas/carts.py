"""Cart request and response models."""

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.domain.enums import CartStatus


class AddCartItemRequest(BaseModel):
    """Body of POST /carts/{id}/items.

    StrictInt rejects "2", 2.0, 1.5 and booleans: a quantity must be a JSON integer.
    The upper limit (MAX_QTY_PER_LINE) is configuration, so the service enforces it.
    Unknown fields are rejected so client typos fail loudly instead of being ignored.
    """

    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(min_length=1)
    quantity: StrictInt = Field(gt=0)


class UpdateCartItemRequest(BaseModel):
    """Body of PATCH /carts/{id}/items/{product_id}. Quantity 0 is invalid: use DELETE."""

    model_config = ConfigDict(extra="forbid")

    quantity: StrictInt = Field(gt=0)


class CartItemResponse(BaseModel):
    """A cart line at the current price, flagged if the price changed since it was added."""

    model_config = ConfigDict(from_attributes=True)

    product_id: str
    product_name: str
    quantity: int
    unit_price_cents: int
    unit_price_at_add_cents: int
    price_changed: bool
    line_total_cents: int


class CartResponse(BaseModel):
    """A cart. `subtotal_cents` is indicative; checkout re-prices authoritatively."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    status: CartStatus
    items: list[CartItemResponse]
    subtotal_cents: int
    created_at: str
    updated_at: str
