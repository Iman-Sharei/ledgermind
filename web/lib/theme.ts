/**
 * Light / dark / system theme. The account setting (`/settings/` theme) is the source of truth; a copy in
 * localStorage lets the next page load paint in the right theme before any request (THEME_BOOT).
 */
export type ThemePref = "light" | "dark" | "system";

const KEY = "ledgermind_theme";
export const THEME_EVENT = "ledgermind:theme";

const prefersDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;
const isPref = (v: unknown): v is ThemePref => v === "light" || v === "dark" || v === "system";

/** Inline <head> script: sets data-theme before first paint, so a dark user never sees a light flash. */
export const THEME_BOOT = `(function(){try{var p=localStorage.getItem("${KEY}");var d=p==="dark"||(p==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light"}catch(e){}})()`;

let followSystem: ((e: MediaQueryListEvent) => void) | null = null;

/** Apply a preference now (and keep following the OS while it is "system"). */
export function applyTheme(pref: unknown) {
  const p: ThemePref = isPref(pref) ? pref : "light";
  try {
    localStorage.setItem(KEY, p);
  } catch {
    /* storage unavailable: the theme still applies for this page */
  }
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  if (followSystem) media.removeEventListener("change", followSystem);
  followSystem = null;
  const set = (dark: boolean) => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    window.dispatchEvent(new Event(THEME_EVENT));
  };
  if (p === "system") {
    followSystem = (e) => set(e.matches);
    media.addEventListener("change", followSystem);
  }
  set(p === "dark" || (p === "system" && prefersDark()));
}

export const isDark = () => typeof document !== "undefined" && document.documentElement.dataset.theme === "dark";
