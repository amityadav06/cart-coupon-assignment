import type { Order } from "../types";
import { money } from "../utils/format";

export default function OrderReceipt({ order, onContinue }: { order: Order; onContinue: () => void }) {
  return (
    <section className="card receipt">
      <div className="check">✓</div>
      <h2 className="receipt-title">Order #{order.order_number} confirmed</h2>
      <p className="muted small">Thanks! Here is your receipt.</p>

      <ul className="lines">
        {order.items.map((item) => (
          <li key={item.product_id} className="line">
            <span>
              {item.product_name} <span className="muted">× {item.quantity}</span>
            </span>
            <span>{money(item.line_total_cents)}</span>
          </li>
        ))}
      </ul>

      <div className="summary muted">
        <span>Subtotal</span>
        <span>{money(order.subtotal_cents)}</span>
      </div>
      {order.coupon_code && (
        <div className="summary discount">
          <span>
            Coupon <code>{order.coupon_code}</code> ({order.coupon_percent_applied}% off)
          </span>
          <span>−{money(order.discount_cents)}</span>
        </div>
      )}
      <div className="summary total">
        <span>Total paid</span>
        <strong>{money(order.total_cents)}</strong>
      </div>
      <button className="btn btn-primary btn-block" onClick={onContinue}>
        Continue shopping
      </button>
    </section>
  );
}
