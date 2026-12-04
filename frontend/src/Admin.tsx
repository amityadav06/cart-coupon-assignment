import { useEffect, useState } from "react";
import { api, money, type Coupon, type Report } from "./api";

export default function Admin() {
  const [report, setReport] = useState<Report | null>(null);
  const [coupons, setCoupons] = useState<Coupon[]>([]);
  const [message, setMessage] = useState("");

  const load = () =>
    Promise.all([api.report(), api.coupons()]).then(([r, c]) => {
      setReport(r);
      setCoupons(c);
    });

  useEffect(() => {
    load().catch((e: Error) => setMessage(e.message));
  }, []);

  async function generate() {
    try {
      const coupon = await api.generateCoupon();
      setMessage(`Generated ${coupon.code} (${coupon.discount_percent}% off, milestone ${coupon.milestone})`);
      await load();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  }

  if (!report) return <p className="muted">{message || "Loading…"}</p>;

  const stats: [string, string][] = [
    ["Orders", String(report.total_orders)],
    ["Gross revenue", money(report.gross_revenue_cents)],
    ["Discounts", money(report.total_discounts_cents)],
    ["Net revenue", money(report.net_revenue_cents)],
  ];

  return (
    <>
      <div className="stats">
        {stats.map(([label, value]) => (
          <div className="panel stat" key={label}>
            <small className="muted">{label}</small>
            <strong>{value}</strong>
          </div>
        ))}
      </div>

      <div className="layout">
        <section className="panel">
          <h2>Sales by product</h2>
          {!report.quantity_sold_by_product.length && <p className="muted">No sales yet.</p>}
          {report.quantity_sold_by_product.map((p) => (
            <div className="row" key={p.product_id}>
              <span>
                {p.product_name} <small className="muted">× {p.quantity_sold}</small>
              </span>
              <span>{money(p.revenue_cents)}</span>
            </div>
          ))}
        </section>

        <aside className="panel">
          <h2>Coupons</h2>
          <p className="muted">
            {report.coupons.generated} generated · {report.coupons.available} available ·{" "}
            {report.coupons.redeemed} redeemed
          </p>
          {coupons.map((c) => (
            <div className="row" key={c.id}>
              <span>
                <code>{c.code}</code> <small className="muted">#{c.milestone} · {c.discount_percent}%</small>
              </span>
              <small className={c.status === "AVAILABLE" ? "badge ok" : "badge"}>{c.status.toLowerCase()}</small>
            </div>
          ))}
          <button className="primary" onClick={generate}>
            Generate coupon
          </button>
          {message && <p className="muted">{message}</p>}
        </aside>
      </div>
    </>
  );
}
