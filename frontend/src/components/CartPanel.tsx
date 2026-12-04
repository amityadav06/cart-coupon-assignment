import type { Cart, CartItem } from "../types";
import { money } from "../utils/format";

type Props = {
  cart: Cart | null;
  busy: boolean;
  coupon: string;
  onCouponChange: (code: string) => void;
  onQuantityChange: (item: CartItem, quantity: number) => void;
  onCheckout: () => void;
};

export default function CartPanel({ cart, busy, coupon, onCouponChange, onQuantityChange, onCheckout }: Props) {
  const items = cart?.items ?? [];
  const count = items.reduce((sum, item) => sum + item.quantity, 0);

  return (
    <aside className="card cart">
      <div className="card-head">
        <h2>Your cart</h2>
        {count > 0 && <span className="count">{count}</span>}
      </div>

      {items.length === 0 ? (
        <div className="empty">
          <div className="empty-icon">🛒</div>
          <p>Your cart is empty</p>
          <span className="muted small">Add a product to get started.</span>
        </div>
      ) : (
        <>
          <ul className="lines">
            {items.map((item) => (
              <li key={item.product_id} className="line">
                <div>
                  <div className="line-name">{item.product_name}</div>
                  <span className="muted small">{money(item.unit_price_cents)} each</span>
                  {item.price_changed && (
                    <span className="pill pill-warn" title={`Was ${money(item.unit_price_at_add_cents)}`}>
                      Price updated
                    </span>
                  )}
                </div>
                <div className="line-right">
                  <div className="stepper">
                    <button disabled={busy} onClick={() => onQuantityChange(item, item.quantity - 1)} aria-label="Decrease">
                      {item.quantity === 1 ? "🗑" : "−"}
                    </button>
                    <span>{item.quantity}</span>
                    <button disabled={busy} onClick={() => onQuantityChange(item, item.quantity + 1)} aria-label="Increase">
                      +
                    </button>
                  </div>
                  <strong>{money(item.line_total_cents)}</strong>
                </div>
              </li>
            ))}
          </ul>

          <label className="field">
            <span className="small muted">Coupon code</span>
            <div className="input-wrap">
              <input value={coupon} placeholder="e.g. Ab3dEf9h" onChange={(e) => onCouponChange(e.target.value.trim())} />
              {coupon && (
                <button className="input-clear" onClick={() => onCouponChange("")} aria-label="Clear coupon">
                  ×
                </button>
              )}
            </div>
            {coupon && <span className="small hint">Discount is applied when you check out.</span>}
          </label>

          <div className="summary">
            <span>Subtotal</span>
            <strong>{money(cart!.subtotal_cents)}</strong>
          </div>
          <button className="btn btn-primary btn-block" disabled={busy} onClick={onCheckout}>
            {busy ? <span className="spinner" /> : `Checkout · ${money(cart!.subtotal_cents)}`}
          </button>
        </>
      )}
    </aside>
  );
}
