import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Cart, CartItem, Order } from "../types";
import { errorMessage } from "../utils/format";
import { useToast } from "./useToast";

const CART_STORAGE_KEY = "cartId";

export function useCart(onOrderPlaced: (order: Order) => void) {
  const toast = useToast();
  const [cart, setCart] = useState<Cart | null>(null);
  const [busy, setBusy] = useState(false);
  // Reused when retrying the same checkout, so a resend can never charge twice.
  const checkoutKey = useRef<string | null>(null);

  useEffect(() => {
    const saved = localStorage.getItem(CART_STORAGE_KEY);
    if (!saved) return;
    api
      .getCart(saved)
      .then((c) => (c.status === "OPEN" ? setCart(c) : localStorage.removeItem(CART_STORAGE_KEY)))
      .catch(() => localStorage.removeItem(CART_STORAGE_KEY));
  }, []);

  // A changed cart is a different request, so it needs a fresh idempotency key.
  function changeCart(next: Cart) {
    checkoutKey.current = null;
    setCart(next);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      toast(errorMessage(error), "error");
      if (cart) api.getCart(cart.id).then(setCart).catch(() => {}); // show current prices and stock
    } finally {
      setBusy(false);
    }
  }

  const add = (productId: string, productName: string) =>
    run(async () => {
      let cartId = cart?.id;
      if (!cartId) {
        cartId = (await api.createCart()).id;
        localStorage.setItem(CART_STORAGE_KEY, cartId);
      }
      changeCart(await api.addItem(cartId, productId, 1));
      toast(`${productName} added to cart`, "success");
    });

  const setQuantity = (item: CartItem, quantity: number) =>
    run(async () => {
      const cartId = cart!.id;
      changeCart(
        quantity < 1
          ? await api.removeItem(cartId, item.product_id)
          : await api.updateItem(cartId, item.product_id, quantity),
      );
    });

  const checkout = (couponCode: string) =>
    run(async () => {
      checkoutKey.current ??= crypto.randomUUID();
      // Without a coupon the exact total is known, so the server refuses any surprise change.
      const body = couponCode ? { coupon_code: couponCode } : { expected_total_cents: cart!.subtotal_cents };
      const order = await api.checkout(cart!.id, checkoutKey.current, body);
      checkoutKey.current = null;
      localStorage.removeItem(CART_STORAGE_KEY);
      setCart(null);
      onOrderPlaced(order);
    });

  return { cart, busy, add, setQuantity, checkout };
}
