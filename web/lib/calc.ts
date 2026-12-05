/**
 * What the user typed in an amount field: a number or simple arithmetic (`1200+350`, `3×450`,
 * `(80+20)/4`). A tiny recursive-descent parser over + − × ÷ and brackets — never `eval`.
 * A comma before exactly three digits groups thousands ("1,500"); any other comma is the decimal mark ("12,5").
 * Returns the value rounded to cents as a plain string, or null when the text is not a valid sum.
 */
export function evalAmount(text: string): string | null {
  const s = text
    .replace(/\s/g, "")
    .replace(/,(?=\d{3}(\D|$))/g, "")
    .replace(/,/g, ".")
    .replace(/[×xX]/g, "*")
    .replace(/÷/g, "/")
    .replace(/−/g, "-");
  if (!s) return null;
  let i = 0;

  function factor(): number {
    if (s[i] === "(") {
      i++;
      const v = sum();
      if (s[i++] !== ")") throw new Error("bracket");
      return v;
    }
    if (s[i] === "-") {
      i++;
      return -factor();
    }
    const m = /^(\d+\.?\d*|\.\d+)/.exec(s.slice(i));
    if (!m) throw new Error("number");
    i += m[0].length;
    return Number(m[0]);
  }

  function product(): number {
    let v = factor();
    while (s[i] === "*" || s[i] === "/") {
      const op = s[i++];
      const r = factor();
      if (op === "/" && r === 0) throw new Error("zero");
      v = op === "*" ? v * r : v / r;
    }
    return v;
  }

  function sum(): number {
    let v = product();
    while (s[i] === "+" || s[i] === "-") {
      const op = s[i++];
      const r = product();
      v = op === "+" ? v + r : v - r;
    }
    return v;
  }

  try {
    const v = sum();
    if (i !== s.length || !Number.isFinite(v)) return null;
    return String(Math.round((v + Number.EPSILON) * 100) / 100);
  } catch {
    return null;
  }
}

/** True when the text holds arithmetic (worth showing a "= result" preview), not just a number. */
export const isSum = (text: string) => /[+*/×÷()xX]|.[-−]/.test(text.trim());
