"use client";

import { useEffect, useState } from "react";

import { Icon } from "@/components/ui/Icon";

const EVENT = "ledgermind:toast";
type Tone = "ok" | "error";
type Item = { id: number; text: string; tone: Tone };

/** Show a short message in the corner (saved, done, failed). Works from any client component. */
export function toast(text: string, tone: Tone = "ok") {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent<Omit<Item, "id">>(EVENT, { detail: { text, tone } }));
}

let seq = 0;

/** Mounted once in the app frame; stacks toasts bottom-right and drops each after a few seconds. */
export function Toaster() {
  const [items, setItems] = useState<Item[]>([]);

  useEffect(() => {
    const onToast = (e: Event) => {
      const { text, tone } = (e as CustomEvent<Omit<Item, "id">>).detail;
      const id = ++seq;
      setItems((xs) => [...xs.slice(-2), { id, text, tone }]);
      window.setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === "error" ? 5000 : 2800);
    };
    window.addEventListener(EVENT, onToast);
    return () => window.removeEventListener(EVENT, onToast);
  }, []);

  return (
    <div className="pointer-events-none fixed bottom-6 right-6 z-50 flex flex-col items-end gap-2" role="status" aria-live="polite">
      {items.map((x) => (
        <div
          key={x.id}
          className="pointer-events-auto flex animate-toast-in items-center gap-3 rounded-xl bg-navy px-4 py-3 text-sm font-medium text-white shadow-lift ring-1 ring-white/10"
        >
          <span className={`flex h-6 w-6 items-center justify-center rounded-full ${x.tone === "ok" ? "bg-income/90" : "bg-expense/90"}`}>
            <Icon name={x.tone === "ok" ? "check" : "x"} className="h-3.5 w-3.5" strokeWidth={2.6} />
          </span>
          {x.text}
        </div>
      ))}
    </div>
  );
}
