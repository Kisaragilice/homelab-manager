import { useEffect, useState } from "react";
import { dismissToast, subscribeToasts, type ToastItem } from "../lib/toast";

const STYLES: Record<ToastItem["kind"], string> = {
  ok: "border-emerald-500/30 bg-[#10201a] text-emerald-200",
  error: "border-red-500/30 bg-[#201313] text-red-200",
  info: "border-sky-500/30 bg-[#111a23] text-sky-200",
};

export function Toaster() {
  const [items, setItems] = useState<ToastItem[]>([]);

  useEffect(() => subscribeToasts(setItems), []);

  if (!items.length) return null;

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-20 z-50 flex flex-col items-center gap-2 px-4 sm:bottom-6 sm:left-auto sm:right-6 sm:items-end">
      {items.map((item) => (
        <button
          key={item.id}
          onClick={() => dismissToast(item.id)}
          className={`pointer-events-auto w-full max-w-sm rounded-lg border px-4 py-3 text-left text-sm shadow-lg shadow-black/40 ${STYLES[item.kind]}`}
        >
          {item.message}
        </button>
      ))}
    </div>
  );
}
