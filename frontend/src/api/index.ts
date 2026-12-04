import type { Cart, CheckoutBody, Coupon, CouponProgress, Order, Product, Report } from "../types";
import { request } from "./client";

export { ApiError } from "./client";

export const api = {
  products: () => request<Product[]>("GET", "/products"),

  createCart: () => request<Cart>("POST", "/carts"),
  getCart: (cartId: string) => request<Cart>("GET", `/carts/${cartId}`),
  addItem: (cartId: string, productId: string, quantity: number) =>
    request<Cart>("POST", `/carts/${cartId}/items`, { product_id: productId, quantity }),
  updateItem: (cartId: string, productId: string, quantity: number) =>
    request<Cart>("PATCH", `/carts/${cartId}/items/${productId}`, { quantity }),
  removeItem: (cartId: string, productId: string) => request<Cart>("DELETE", `/carts/${cartId}/items/${productId}`),
  checkout: (cartId: string, idempotencyKey: string, body: CheckoutBody) =>
    request<Order>("POST", `/carts/${cartId}/checkout`, body, { "Idempotency-Key": idempotencyKey }),

  coupons: () => request<Coupon[]>("GET", "/admin/coupons"),
  couponProgress: () => request<CouponProgress>("GET", "/admin/coupons/progress"),
  generateCoupon: () => request<Coupon>("POST", "/admin/coupons/generate"),
  report: () => request<Report>("GET", "/admin/report"),
};
