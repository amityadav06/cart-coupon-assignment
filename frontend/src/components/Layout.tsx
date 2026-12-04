import { NavLink, Outlet } from "react-router-dom";

export default function Layout() {
  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <span className="brand-mark">◆</span> Store
        </div>
        <nav className="tabs">
          <NavLink to="/" end className="tab">
            Shop
          </NavLink>
          <NavLink to="/admin" className="tab">
            Admin
          </NavLink>
        </nav>
      </header>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
