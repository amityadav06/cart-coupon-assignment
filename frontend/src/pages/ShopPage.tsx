import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../api";
import CartPanel from "../components/CartPanel";
import OrderReceipt from "../components/OrderReceipt";
import ProductCard from "../components/ProductCard";
import { useCart } from "../hooks/useCart";
import { useToast } from "../hooks/useToast";
import type { Order, Product } from "../types";
import { errorMessage } from "../utils/format";

export default function ShopPage() {
  const toast = useToast();
  const location = useLocation();
  const navigate = useNavigate();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  // "Use in shop" on the admin page passes a coupon code through router state.
  const [coupon, setCoupon] = useState<string>((location.state as { coupon?: string } | null)?.coupon ?? "");

  const loadProducts = () =>
    api
      .products()
      .then(setProducts)
      .catch((e) => toast(errorMessage(e), "error"));

  const { cart, busy, add, setQuantity, checkout } = useCart((placed) => {
    setOrder(placed);
    setCoupon("");
    loadProducts();
    toast(`Order #${placed.order_number} placed`, "success");
  });

  useEffect(() => {
    loadProducts();
    if (coupon) {
      toast(`Coupon ${coupon} ready to use at checkout`, "info");
      navigate(".", { replace: true, state: null }); // don't re-apply on refresh
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (order) {
    return <OrderReceipt order={order} onContinue={() => setOrder(null)} />;
  }

  return (
    <div className="shop">
      <section>
        <div className="section-head">
          <h1>Products</h1>
          <span className="muted small">Prices and stock are checked again at checkout.</span>
        </div>
        <div className="grid">
          {products === null
            ? Array.from({ length: 6 }, (_, i) => <div key={i} className="product skeleton" />)
            : products.map((p) => (
                <ProductCard key={p.id} product={p} disabled={busy} onAdd={() => add(p.id, p.name)} />
              ))}
        </div>
      </section>
      <CartPanel
        cart={cart}
        busy={busy}
        coupon={coupon}
        onCouponChange={setCoupon}
        onQuantityChange={setQuantity}
        onCheckout={() => checkout(coupon)}
      />
    </div>
  );
}
