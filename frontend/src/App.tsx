import { BrowserRouter, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ToastProvider from "./components/ToastProvider";
import AdminPage from "./pages/AdminPage";
import ShopPage from "./pages/ShopPage";

export default function App() {
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<ShopPage />} />
            <Route path="admin" element={<AdminPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
