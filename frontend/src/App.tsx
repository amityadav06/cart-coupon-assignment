import { useState } from "react";
import Admin from "./Admin";
import Shop from "./Shop";

export default function App() {
  const [page, setPage] = useState<"shop" | "admin">("shop");
  return (
    <div className="app">
      <header>
        <h1>Store</h1>
        <nav>
          <button className={page === "shop" ? "link active" : "link"} onClick={() => setPage("shop")}>
            Shop
          </button>
          <button className={page === "admin" ? "link active" : "link"} onClick={() => setPage("admin")}>
            Admin
          </button>
        </nav>
      </header>
      {page === "shop" ? <Shop /> : <Admin />}
    </div>
  );
}
