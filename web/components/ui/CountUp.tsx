"use client";

import { useEffect, useRef, useState } from "react";
import { useLocale } from "next-intl";

import { money } from "@/lib/format";

const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** An amount that counts from its previous value (0 on first show) to the new one. */
export function CountUp({ value, duration = 800 }: { value: string | number | null | undefined; duration?: number }) {
  const locale = useLocale();
  const target = Number(value ?? 0);
  const from = useRef(0);
  const [shown, setShown] = useState(reduced() ? target : 0);

  useEffect(() => {
    if (!Number.isFinite(target) || reduced()) {
      setShown(target);
      from.current = target;
      return;
    }
    const start = performance.now();
    const origin = from.current;
    let frame = 0;
    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setShown(origin + (target - origin) * eased);
      if (p < 1) frame = requestAnimationFrame(tick);
      else from.current = target;
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);

  // Cents only once the count has landed, so the digits do not flicker on the way.
  return <>{money(shown === target ? target : Math.round(shown), locale)}</>;
}
