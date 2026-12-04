import type { Product } from "../types";
import { hueFor, money } from "../utils/format";

const LOW_STOCK = 5;

type Props = { product: Product; disabled: boolean; onAdd: () => void };

export default function ProductCard({ product, disabled, onAdd }: Props) {
  const { name, unit_price_cents: price, stock_quantity: stock } = product;
  const hue = hueFor(product.id);

  return (
    <article className="product">
      <div className="product-tile" style={{ background: `hsl(${hue} 70% 94%)`, color: `hsl(${hue} 45% 35%)` }}>
        {name.charAt(0)}
      </div>
      <div className="product-body">
        <h3>{name}</h3>
        {stock === 0 ? (
          <span className="pill pill-muted">Out of stock</span>
        ) : stock <= LOW_STOCK ? (
          <span className="pill pill-warn">Only {stock} left</span>
        ) : (
          <span className="muted small">{stock} in stock</span>
        )}
      </div>
      <div className="product-foot">
        <strong>{money(price)}</strong>
        <button className="btn btn-dark btn-sm" disabled={disabled || stock === 0} onClick={onAdd}>
          + Add
        </button>
      </div>
    </article>
  );
}
