import { createContext, useContext } from "react";

export type ToastKind = "success" | "error" | "info";
export type ShowToast = (message: string, kind?: ToastKind) => void;

export const ToastContext = createContext<ShowToast>(() => {});

export const useToast = () => useContext(ToastContext);
