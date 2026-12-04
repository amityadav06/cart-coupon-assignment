import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import CopyButton from "../components/CopyButton";
import { useToast } from "../hooks/useToast";
import type { Coupon, CouponProgress, Report } from "../types";
import { errorMessage, money } from "../utils/format";

type Data = { report: Report; coupons: Coupon[]; progress: CouponProgress };

export default function AdminPage() {
  const toast = useToast();
  const navigate = useNavigate();
  const [data, setData] = useState<Data | null>(null);
  const [generating, setGenerating] = useState(false);

  const load = () =>
    Promise.all([api.report(), api.coupons(), api.couponProgress()])
      .then(([report, coupons, progress]) => setData({ report, coupons, progress }))
      .catch((e) => toast(errorMessage(e), "error"));

  useEffect(() => {
    load();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function generate() {
    setGenerating(true);
    try {
      const coupon = await api.generateCoupon();
      toast(`Coupon ${coupon.code} generated (${coupon.discount_percent}% off)`, "success");
      await load();
    } catch (e) {
      toast(errorMessage(e), "error");
    } finally {
      setGenerating(false);
    }
  }

  if (!data) return <div className="card skeleton tall" />;
  const { report, coupons, progress } = data;
  const maxRevenue = Math.max(1, ...report.quantity_sold_by_product.map((p) => p.revenue_cents));
  const stats: [string, string][] = [
    ["Orders", String(report.total_orders)],
    ["Gross revenue", money(report.gross_revenue_cents)],
    ["Discounts", money(report.total_discounts_cents)],
    ["Net revenue", money(report.net_revenue_cents)],
  ];

  return (
    <div className="admin">
      <div className="section-head">
        <h1>Dashboard</h1>
        <button className="btn btn-sm" onClick={load}>
          ↻ Refresh
        </button>
      </div>

      <div className="stats">
        {stats.map(([label, value]) => (
          <div className="card stat" key={label}>
            <span className="muted small">{label}</span>
            <strong>{value}</strong>
          </div>
        ))}
      </div>

      <div className="admin-grid">
        <section className="card">
          <h2>Coupon rewards</h2>
          <MilestoneProgress progress={progress} />
          <button
            className="btn btn-primary btn-block"
            disabled={generating || progress.claimable_milestone === null}
            onClick={generate}
          >
            {generating ? <span className="spinner" /> : "Generate coupon"}
          </button>

          <div className="coupon-list">
            {coupons.length === 0 && <p className="muted small">No coupons generated yet.</p>}
            {coupons.map((c) => (
              <div key={c.id} className={`coupon ${c.status === "REDEEMED" ? "coupon-used" : ""}`}>
                <div>
                  <code className="coupon-code">{c.code}</code>
                  <div className="muted small">
                    Milestone #{c.milestone} · {c.discount_percent}% off
                  </div>
                </div>
                <div className="coupon-actions">
                  {c.status === "AVAILABLE" ? (
                    <>
                      <CopyButton text={c.code} />
                      <button className="btn btn-sm btn-dark" onClick={() => navigate("/", { state: { coupon: c.code } })}>
                        Use in shop
                      </button>
                    </>
                  ) : (
                    <span className="pill pill-muted">Redeemed</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="card">
          <h2>Sales by product</h2>
          {report.quantity_sold_by_product.length === 0 && <p className="muted small">No sales yet.</p>}
          {report.quantity_sold_by_product.map((p) => (
            <div key={p.product_id} className="bar-row">
              <div className="bar-label">
                <span>
                  {p.product_name} <span className="muted small">× {p.quantity_sold}</span>
                </span>
                <span>{money(p.revenue_cents)}</span>
              </div>
              <div className="bar">
                <div style={{ width: `${(p.revenue_cents / maxRevenue) * 100}%` }} />
              </div>
            </div>
          ))}
          <p className="muted small reconcile">
            {report.coupons.generated} coupons generated · {report.coupons.available} available ·{" "}
            {report.coupons.redeemed} redeemed
          </p>
        </section>
      </div>
    </div>
  );
}

function MilestoneProgress({ progress }: { progress: CouponProgress }) {
  const { every_n_orders: n, successful_orders: orders, claimable_milestone: claimable } = progress;
  const done = n - progress.orders_until_next_milestone;

  return (
    <div className="milestone">
      <p className="small">
        Every <strong>{n}</strong> orders unlock a <strong>{progress.discount_percent}%</strong> coupon.{" "}
        <span className="muted">{orders} orders so far.</span>
      </p>
      <div className="bar">
        <div style={{ width: `${claimable ? 100 : (done / n) * 100}%` }} />
      </div>
      <p className={`small ${claimable ? "ready" : "muted"}`}>
        {claimable
          ? `Milestone #${claimable} reached. A coupon is ready to generate.`
          : `${progress.orders_until_next_milestone} more order${progress.orders_until_next_milestone === 1 ? "" : "s"} until the next coupon.`}
      </p>
    </div>
  );
}
