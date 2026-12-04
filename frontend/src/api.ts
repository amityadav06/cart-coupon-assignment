// Types mirror backend/app/schemas.py. Money is always integer cents.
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

export type Order = {
  id: string;
  order_number: number;
  items: { product_id: string; product_name: string; unit_price_cents: number; quantity: number; line_total_cents: number }[];
  subtotal_cents: number;
  discount_cents: number;
  total_cents: number;
  coupon_code: string | null;
  coupon_percent_applied: number | null;
};

export type Coupon = {
  id: string;
  code: string;
  milestone: number;
  discount_percent: number;
  status: "AVAILABLE" | "REDEEMED";
  redeemed_order_id: string | null;
};

export type Report = {
  total_orders: number;
  quantity_sold_by_product: { product_id: string; product_name: string; quantity_sold: number; revenue_cents: number }[];
  gross_revenue_cents: number;
  total_discounts_cents: number;
  net_revenue_cents: number;
  coupons: { generated: number; available: number; redeemed: number };
};

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown, headers?: Record<string, string>): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const error = data?.error;
    throw new ApiError(response.status, error?.code ?? "NETWORK_ERROR", error?.message ?? response.statusText);
  }
  return data as T;
}

export const api = {
  products: () => request<Product[]>("GET", "/products"),
  createCart: () => request<Cart>("POST", "/carts"),
  getCart: (id: string) => request<Cart>("GET", `/carts/${id}`),
  addItem: (id: string, productId: string, quantity: number) =>
    request<Cart>("POST", `/carts/${id}/items`, { product_id: productId, quantity }),
  updateItem: (id: string, productId: string, quantity: number) =>
    request<Cart>("PATCH", `/carts/${id}/items/${productId}`, { quantity }),
  removeItem: (id: string, productId: string) => request<Cart>("DELETE", `/carts/${id}/items/${productId}`),
  checkout: (id: string, key: string, body: { coupon_code?: string; expected_total_cents?: number }) =>
    request<Order>("POST", `/carts/${id}/checkout`, body, { "Idempotency-Key": key }),
  coupons: () => request<Coupon[]>("GET", "/admin/coupons"),
  generateCoupon: () => request<Coupon>("POST", "/admin/coupons/generate"),
  report: () => request<Report>("GET", "/admin/report"),
};

export const money = (cents: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
