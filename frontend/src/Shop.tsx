import { useEffect, useRef, useState } from "react";
import { api, money, type Cart, type CartItem, type Order, type Product } from "./api";

const CART_STORAGE_KEY = "cartId";

export default function Shop() {
  const [products, setProducts] = useState<Product[]>([]);
  const [cart, setCart] = useState<Cart | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [coupon, setCoupon] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Reused when retrying the same checkout, so a resend can never charge twice.
  const checkoutKey = useRef<string | null>(null);

  const loadProducts = () => api.products().then(setProducts);

  useEffect(() => {
    loadProducts().catch((e: Error) => setError(e.message));
    const saved = localStorage.getItem(CART_STORAGE_KEY);
    if (!saved) return;
    api
      .getCart(saved)
      .then((c) => (c.status === "OPEN" ? setCart(c) : localStorage.removeItem(CART_STORAGE_KEY)))
      .catch(() => localStorage.removeItem(CART_STORAGE_KEY));
  }, []);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      if (cart) api.getCart(cart.id).then(setCart).catch(() => {}); // show current prices/stock
    } finally {
      setBusy(false);
    }
  }

  // A changed cart is a different request, so it needs a fresh idempotency key.
  function changeCart(next: Cart) {
    checkoutKey.current = null;
    setCart(next);
  }

  const add = (productId: string) =>
    run(async () => {
      let cartId = cart?.id;
      if (!cartId) {
        cartId = (await api.createCart()).id;
        localStorage.setItem(CART_STORAGE_KEY, cartId);
      }
      changeCart(await api.addItem(cartId, productId, 1));
    });

  const setQuantity = (item: CartItem, quantity: number) =>
    run(async () => {
      const id = cart!.id;
      changeCart(
        quantity < 1
          ? await api.removeItem(id, item.product_id)
          : await api.updateItem(id, item.product_id, quantity),
      );
    });

  const placeOrder = () =>
    run(async () => {
      checkoutKey.current ??= crypto.randomUUID();
      const code = coupon.trim();
      // Without a coupon we know the exact total, so ask the server to refuse any surprise.
      const body = code ? { coupon_code: code } : { expected_total_cents: cart!.subtotal_cents };
      const placed = await api.checkout(cart!.id, checkoutKey.current, body);
      checkoutKey.current = null;
      localStorage.removeItem(CART_STORAGE_KEY);
      setCart(null);
      setCoupon("");
      setOrder(placed);
      await loadProducts();
    });

  if (order) {
    return (
      <section className="panel narrow">
        <h2>Order #{order.order_number} placed</h2>
        {order.items.map((item) => (
          <div className="row" key={item.product_id}>
            <span>
              {item.product_name} × {item.quantity}
            </span>
            <span>{money(item.line_total_cents)}</span>
          </div>
        ))}
        <div className="row muted">
          <span>Subtotal</span>
          <span>{money(order.subtotal_cents)}</span>
        </div>
        {order.coupon_code && (
          <div className="row muted">
            <span>
              Coupon {order.coupon_code} ({order.coupon_percent_applied}%)
            </span>
            <span>−{money(order.discount_cents)}</span>
          </div>
        )}
        <div className="row total">
          <span>Total</span>
          <span>{money(order.total_cents)}</span>
        </div>
        <button onClick={() => setOrder(null)}>Continue shopping</button>
      </section>
    );
  }

  return (
    <div className="layout">
      <section className="panel">
        <h2>Products</h2>
        {products.map((p) => (
          <div className="row" key={p.id}>
            <span>
              {p.name}
              <small className="muted">{p.stock_quantity} in stock</small>
            </span>
            <span className="actions">
              {money(p.unit_price_cents)}
              <button disabled={busy || p.stock_quantity === 0} onClick={() => add(p.id)}>
                Add
              </button>
            </span>
          </div>
        ))}
      </section>

      <aside className="panel">
        <h2>Cart</h2>
        {!cart?.items.length && <p className="muted">Your cart is empty.</p>}
        {cart?.items.map((item) => (
          <div className="row" key={item.product_id}>
            <span>
              {item.product_name}
              {item.price_changed && <small className="badge">price changed</small>}
            </span>
            <span className="actions">
              <button className="icon" disabled={busy} onClick={() => setQuantity(item, item.quantity - 1)}>
                −
              </button>
              {item.quantity}
              <button className="icon" disabled={busy} onClick={() => setQuantity(item, item.quantity + 1)}>
                +
              </button>
              <span className="amount">{money(item.line_total_cents)}</span>
            </span>
          </div>
        ))}
        {!!cart?.items.length && (
          <>
            <div className="row total">
              <span>Subtotal</span>
              <span>{money(cart.subtotal_cents)}</span>
            </div>
            <input placeholder="Coupon code" value={coupon} onChange={(e) => setCoupon(e.target.value)} />
            <button className="primary" disabled={busy} onClick={placeOrder}>
              {busy ? "Working…" : "Checkout"}
            </button>
          </>
        )}
        {error && <p className="error">{error}</p>}
      </aside>
    </div>
  );
}
