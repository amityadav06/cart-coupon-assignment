import type { Order } from "../types";
import { money } from "../utils/format";

type Props = { order: Order; onContinue: () => void };

// The receipt "prints" upward out of the paid button's slot; timings live in the CSS.
export default function OrderReceipt({ order, onContinue }: Props) {
  const placedAt = new Date(order.created_at).toLocaleString();

  return (
    <section className="paid">
      <div className="paper-window">
        <article className="paper" aria-label={`Receipt for order ${order.order_number}`}>
          <div className="paper-brand">◆ STORE</div>
          <div className="paper-meta">
            <span>Order #{order.order_number}</span>
            <span>{placedAt}</span>
          </div>
          <hr />
          {order.items.map((item) => (
            <div key={item.product_id} className="paper-row">
              <span>
                {item.product_name}
                <small>
                  {item.quantity} × {money(item.unit_price_cents)}
                </small>
              </span>
              <span>{money(item.line_total_cents)}</span>
            </div>
          ))}
          <hr />
          <div className="paper-row">
            <span>Subtotal</span>
            <span>{money(order.subtotal_cents)}</span>
          </div>
          {order.coupon_code && (
            <div className="paper-row">
              <span>
                Coupon {order.coupon_code} ({order.coupon_percent_applied}%)
              </span>
              <span>−{money(order.discount_cents)}</span>
            </div>
          )}
          <div className="paper-row paper-total">
            <span>TOTAL</span>
            <span>{money(order.total_cents)}</span>
          </div>
          <hr />
          <div className="barcode" />
          <div className="paper-foot">{order.id.slice(0, 8).toUpperCase()} · Thank you!</div>
        </article>
      </div>

      <div className="pay-pill">
        <span className="pay-label">Paying {money(order.total_cents)}</span>
        <span className="paid-label">✓ Paid {money(order.total_cents)}</span>
      </div>

      <button className="btn paid-continue" onClick={onContinue}>
        Continue shopping
      </button>
    </section>
  );
}
