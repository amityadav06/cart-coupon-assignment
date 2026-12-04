"""Product response models."""

from pydantic import BaseModel, ConfigDict


class ProductResponse(BaseModel):
    """A product with current price (integer cents) and stock."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    unit_price_cents: int
    stock_quantity: int
