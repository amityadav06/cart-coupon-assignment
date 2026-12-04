// Mirrors backend/app/schemas.py. Money is always integer cents.
export type Product = { id: string; name: string; unit_price_cents: number; stock_quantity: number };

export type CartItem = {
  product_id: string;
  product_name: string;
  quantity: number;
  unit_price_cents: number;
  unit_price_at_add_cents: number;
  price_changed: boolean;
  line_total_cents: number;
};

export type Cart = { id: string; status: "OPEN" | "CHECKED_OUT"; items: CartItem[]; subtotal_cents: number };

export type OrderItem = {
  product_id: string;
  product_name: string;
  unit_price_cents: number;
  quantity: number;
  line_total_cents: number;
};

export type Order = {
  id: string;
  order_number: number;
  items: OrderItem[];
  subtotal_cents: number;
  discount_cents: number;
  total_cents: number;
  coupon_code: string | null;
  coupon_percent_applied: number | null;
  created_at: string;
};

export type Coupon = {
  id: string;
  code: string;
  milestone: number;
  discount_percent: number;
  status: "AVAILABLE" | "REDEEMED";
  redeemed_order_id: string | null;
};

export type CouponProgress = {
  successful_orders: number;
  every_n_orders: number;
  discount_percent: number;
  claimable_milestone: number | null;
  orders_until_next_milestone: number;
};

export type Report = {
  total_orders: number;
  quantity_sold_by_product: { product_id: string; product_name: string; quantity_sold: number; revenue_cents: number }[];
  gross_revenue_cents: number;
  total_discounts_cents: number;
  net_revenue_cents: number;
  coupons: { generated: number; available: number; redeemed: number };
};

export type CheckoutBody = { coupon_code?: string; expected_total_cents?: number };
