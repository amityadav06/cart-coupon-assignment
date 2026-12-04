from pydantic import BaseModel


class Product(BaseModel):
    id: str
    name: str
    unit_price_cents: int
    stock_quantity: int
