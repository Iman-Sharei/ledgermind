"use client";

import { Icon } from "@/components/ui/Icon";
import { PALETTE } from "@/lib/format";

const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();

/** Palette colours plus the native picker for any other; "" means no colour of its own. */
export function Swatches({ value, onChange, label }: { value: string; onChange: (hex: string) => void; label: string }) {
  const custom = /^#[0-9a-f]{6}$/i.test(value) && !PALETTE.some((c) => same(c, value));
  const ring = "ring-2 ring-slate ring-offset-2 ring-offset-raised";
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-2">
      {PALETTE.map((c) => (
        <button
          key={c}
          type="button"
          aria-label={c}
          aria-pressed={same(c, value)}
          onClick={() => onChange(same(c, value) ? "" : c)}
          className={`h-7 w-7 rounded-full transition hover:scale-110 ${same(c, value) ? ring : ""}`}
          style={{ backgroundColor: c }}
        />
      ))}
      <label
        title={label}
        className={`relative flex h-7 w-7 cursor-pointer items-center justify-center rounded-full border border-dashed border-muted/60 text-muted transition hover:scale-110 ${custom ? ring : ""}`}
        style={custom ? { backgroundColor: value, borderStyle: "solid" } : undefined}
      >
        {custom ? null : <Icon name="plus" className="h-3.5 w-3.5" />}
        <input
          type="color"
          className="absolute inset-0 cursor-pointer opacity-0"
          value={custom ? value : "#e36a2e"}
          onChange={(e) => onChange(e.target.value)}
          aria-label={label}
        />
      </label>
    </div>
  );
}
