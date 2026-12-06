"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { usePathname, useRouter } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useState } from "react";

import { LockGate } from "@/components/LockGate";
import { BrandMark, Icon, IconName } from "@/components/ui/Icon";
import { Toaster } from "@/components/ui/Toast";
import { api, isSignedIn, logout } from "@/lib/api";
import { SEARCH_EVENT } from "@/lib/format";
import { THEME_EVENT, applyTheme, isDark } from "@/lib/theme";

type NavKey = "home" | "transactions" | "insights" | "reports" | "accounts" | "assets" | "budget" | "dues" | "categories" | "settings";
type NavItem = { key: NavKey; href: string; icon: IconName };

const GROUPS: { key: "groupOverview" | "groupMoney" | "groupManage"; items: NavItem[] }[] = [
  {
    key: "groupOverview",
    items: [
      { key: "home", href: "", icon: "home" },
      { key: "transactions", href: "/transactions", icon: "list" },
      { key: "insights", href: "/insights", icon: "sparkles" },
      { key: "reports", href: "/reports", icon: "chart" },
    ],
  },
  {
    key: "groupMoney",
    items: [
      { key: "accounts", href: "/accounts", icon: "card" },
      { key: "assets", href: "/assets", icon: "gem" },
      { key: "budget", href: "/budget", icon: "target" },
      { key: "dues", href: "/dues", icon: "calendar" },
    ],
  },
  {
    key: "groupManage",
    items: [
      { key: "categories", href: "/categories", icon: "tag" },
      { key: "settings", href: "/settings", icon: "sliders" },
    ],
  },
];
const LOCALES = ["en", "hy", "ru"] as const;
const AUTH_PATHS = ["/login", "/register", "/forgot-password", "/reset-password"];

type Me = { display_name: string; email: string };

/** Desktop frame: a fixed sidebar, a top bar with search and reminders, and a wide content column. */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const isAuth = AUTH_PATHS.some((p) => pathname.includes(p));
  return isAuth ? <AuthFrame>{children}</AuthFrame> : <AppFrame>{children}</AppFrame>;
}

function useLocaleSwitch() {
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  return (next: string) => {
    if (next === locale) return;
    if (isSignedIn()) api("/accounts/me/", { method: "PATCH", body: JSON.stringify({ locale: next }) }).catch(() => undefined);
    router.push(`/${next}${pathname.replace(/^\/(en|hy|ru)/, "")}${window.location.search}`);
  };
}

function LocaleSwitch({ dark = false }: { dark?: boolean }) {
  const locale = useLocale();
  const switchTo = useLocaleSwitch();
  return (
    <div className={`inline-flex rounded-lg p-0.5 ${dark ? "bg-white/5" : "border border-line bg-raised"}`}>
      {LOCALES.map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => switchTo(l)}
          aria-pressed={locale === l}
          className={`rounded-md px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide transition ${
            locale === l ? (dark ? "bg-white/15 text-white" : "bg-slate text-raised") : dark ? "text-white/50 hover:text-white" : "text-muted hover:text-slate"
          }`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

/** Light ↔ dark in one click; signed in, the choice is saved to the account so other devices follow. */
function ThemeToggle({ dark: onDark = false }: { dark?: boolean }) {
  const t = useTranslations("nav");
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const sync = () => setDark(isDark());
    sync();
    window.addEventListener(THEME_EVENT, sync);
    return () => window.removeEventListener(THEME_EVENT, sync);
  }, []);
  function toggle() {
    const next = dark ? "light" : "dark";
    applyTheme(next);
    if (isSignedIn()) api("/settings/", { method: "PATCH", body: JSON.stringify({ theme: next }) }).catch(() => undefined);
  }
  const label = t(dark ? "lightMode" : "darkMode");
  return (
    <button
      type="button"
      onClick={toggle}
      title={label}
      aria-label={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition ${
        onDark ? "bg-white/5 text-white/60 hover:bg-white/10 hover:text-white" : "border border-line bg-raised text-muted hover:text-slate"
      }`}
    >
      <Icon name={dark ? "sun" : "moon"} className="h-4 w-4" />
    </button>
  );
}

function AppFrame({ children }: { children: ReactNode }) {
  const t = useTranslations("nav");
  const tRoot = useTranslations();
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const base = `/${locale}`;
  const [me, setMe] = useState<Me | null>(null);
  const [due, setDue] = useState(0);
  const [q, setQ] = useState("");

  useEffect(() => {
    if (!isSignedIn()) return;
    api<Me>("/accounts/me/").then(setMe).catch(() => undefined);
  }, []);

  // Reminders due within a day: refreshed on every navigation, so marking one done updates the bell.
  useEffect(() => {
    if (!isSignedIn()) return;
    api<{ due_at: string }[]>("/dues/reminders/?is_done=false")
      .then((rows) => setDue(rows.filter((r) => new Date(r.due_at).getTime() <= Date.now() + 86_400_000).length))
      .catch(() => undefined);
  }, [pathname]);

  const rest = pathname.replace(/^\/(en|hy|ru)/, "") || "/";
  const isActive = (href: string) => (href === "" ? rest === "/" : rest === href || rest.startsWith(`${href}/`));
  const group = GROUPS.find((g) => g.items.some((i) => isActive(i.href)));
  const current = group?.items.find((i) => isActive(i.href));
  // Breadcrumb only: every page carries its own heading.
  const crumbs = [
    group ? t(group.key) : tRoot("appName"),
    current ? t(current.key) : "",
    rest === "/transactions/new" ? t("newTransaction") : rest === "/accounts/new" ? tRoot("accounts.add") : "",
  ].filter(Boolean);

  function search(e: FormEvent) {
    e.preventDefault();
    const text = q.trim();
    router.push(`${base}/transactions${text ? `?q=${encodeURIComponent(text)}` : ""}`);
    if (text) window.dispatchEvent(new CustomEvent(SEARCH_EVENT, { detail: text }));
  }

  async function signOut() {
    await logout();
    window.location.href = `${base}/login`;
  }

  const initial = (me?.display_name || me?.email || "·").trim().charAt(0).toUpperCase();

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-[76px] shrink-0 flex-col bg-navy text-white dark:border-r dark:border-white/[0.06] xl:w-[264px]">
        <div className="pointer-events-none absolute inset-x-0 top-0 h-64 bg-[radial-gradient(120%_80%_at_0%_0%,rgba(227,106,46,0.22),transparent_60%)]" />
        <Link href={base} className="relative flex items-center gap-3 px-5 pb-6 pt-6">
          <BrandMark className="h-9 w-9 shrink-0" />
          <span className="hidden font-display text-[17px] font-bold tracking-tight xl:block">{tRoot("appName")}</span>
        </Link>

        <div className="relative px-4">
          <Link
            href={`${base}/transactions/new`}
            title={t("newTransaction")}
            className="flex items-center justify-center gap-2 rounded-xl bg-apricot px-3 py-2.5 text-sm font-semibold text-white shadow-glow transition hover:bg-apricot-deep"
          >
            <Icon name="plus" className="h-4 w-4" strokeWidth={2.4} />
            <span className="hidden xl:inline">{t("newTransaction")}</span>
          </Link>
        </div>

        <nav className="relative mt-5 flex-1 space-y-5 overflow-y-auto px-3 pb-4 [color-scheme:dark] [scrollbar-width:thin]">
          {GROUPS.map((group) => (
            <div key={group.key}>
              <p className="mb-2 hidden px-3 text-[10.5px] font-semibold uppercase tracking-[0.12em] text-white/35 xl:block">{t(group.key)}</p>
              <ul className="space-y-0.5">
                {group.items.map((item) => {
                  const active = isActive(item.href);
                  return (
                    <li key={item.key}>
                      <Link
                        href={`${base}${item.href}`}
                        title={t(item.key)}
                        aria-current={active ? "page" : undefined}
                        className={`group relative flex items-center justify-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition xl:justify-start ${
                          active ? "bg-white/[0.08] text-white" : "text-white/60 hover:bg-white/[0.04] hover:text-white"
                        }`}
                      >
                        {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full bg-apricot" />}
                        <Icon name={item.icon} className={`h-[19px] w-[19px] shrink-0 ${active ? "text-apricot" : ""}`} />
                        <span className="hidden xl:inline">{t(item.key)}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="relative space-y-3 border-t border-white/[0.06] p-4">
          <div className="flex flex-col items-center gap-2 xl:flex-row xl:justify-between">
            <div className="hidden xl:block">
              <LocaleSwitch dark />
            </div>
            <ThemeToggle dark />
          </div>
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#2B4C73] to-[#1B324F] font-display text-sm font-bold text-white ring-1 ring-white/10">
              {initial}
            </div>
            <div className="hidden min-w-0 flex-1 xl:block">
              <div className="truncate text-sm font-semibold">{me?.display_name || "—"}</div>
              <div className="truncate text-xs text-white/45">{me?.email}</div>
            </div>
            <button type="button" onClick={signOut} title={t("logout")} aria-label={t("logout")} className="hidden rounded-lg p-2 text-white/50 transition hover:bg-white/5 hover:text-white xl:block">
              <Icon name="logout" className="h-[18px] w-[18px]" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 border-b border-line bg-surface/85 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-content items-center gap-6 px-8">
            <nav aria-label="breadcrumb" className="flex min-w-0 flex-1 items-center gap-2 text-sm">
              {current && <Icon name={current.icon} className="h-4 w-4 shrink-0 text-muted" />}
              {crumbs.map((c, i) => (
                <span key={c} className="flex min-w-0 items-center gap-2">
                  {i > 0 && <Icon name="right" className="h-3.5 w-3.5 shrink-0 text-muted/60" />}
                  <span className={`truncate ${i === crumbs.length - 1 ? "font-semibold text-slate" : "text-muted"}`}>{c}</span>
                </span>
              ))}
            </nav>
            <form onSubmit={search} className="relative hidden w-[340px] md:block">
              <Icon name="search" className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              <input
                className="field rounded-full bg-raised py-2 pl-10"
                placeholder={t("search")}
                value={q}
                onChange={(e) => setQ(e.target.value)}
                aria-label={t("search")}
              />
            </form>
            <Link href={`${base}/dues?tab=reminders`} className="icon-btn relative border border-line bg-raised" title={t("reminders")} aria-label={t("reminders")}>
              <Icon name="bell" className="h-[18px] w-[18px]" />
              {due > 0 && (
                <span className="absolute -right-1 -top-1 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-apricot px-1 text-[10px] font-bold text-white ring-2 ring-surface">
                  {due}
                </span>
              )}
            </Link>
          </div>
        </header>
        <main className="mx-auto w-full max-w-content flex-1 px-8 pb-16 pt-8">
          <LockGate>
            <div key={rest} className="animate-fade-up">
              {children}
            </div>
          </LockGate>
        </main>
        <Toaster />
      </div>
    </div>
  );
}

/** Signed-out pages: brand panel on the left, the form on the right. */
function AuthFrame({ children }: { children: ReactNode }) {
  const t = useTranslations("auth");
  const tRoot = useTranslations();
  const features: { icon: IconName; key: "feature1" | "feature2" | "feature3" }[] = [
    { icon: "globe", key: "feature1" },
    { icon: "sparkles", key: "feature2" },
    { icon: "shield", key: "feature3" },
  ];
  return (
    <div className="grid min-h-screen lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      <aside className="relative hidden overflow-hidden bg-navy p-12 text-white lg:flex lg:flex-col">
        <div className="pointer-events-none absolute -left-32 -top-32 h-[28rem] w-[28rem] rounded-full bg-apricot/25 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-40 right-[-6rem] h-[30rem] w-[30rem] rounded-full bg-[#2A5F8F]/40 blur-3xl" />
        <div className="relative flex items-center gap-3">
          <BrandMark className="h-10 w-10" />
          <span className="font-display text-xl font-bold tracking-tight">{tRoot("appName")}</span>
        </div>
        <div className="relative my-auto max-w-lg py-12">
          <h2 className="font-display text-[40px] font-bold leading-[1.1] tracking-tight">{t("tagline")}</h2>
          <p className="mt-4 text-base text-white/65">{t("taglineSub")}</p>
          <ul className="mt-10 space-y-4">
            {features.map((f) => (
              <li key={f.key} className="flex items-center gap-4">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-white/[0.07] text-apricot ring-1 ring-white/10">
                  <Icon name={f.icon} className="h-5 w-5" />
                </span>
                <span className="text-sm text-white/80">{t(f.key)}</span>
              </li>
            ))}
          </ul>
          <div className="mt-12 rounded-2xl border border-white/10 bg-white/[0.06] p-5 backdrop-blur">
            <p className="text-[11px] font-semibold uppercase tracking-[0.1em] text-white/45">{tRoot("home.balance")}</p>
            <p className="amount mt-1 font-display text-3xl font-bold">1,284,500 <span className="text-base font-semibold text-white/50">AMD</span></p>
            <div className="mt-4 flex gap-2 text-xs">
              {["EUR 2,140", "USD 860", "RUB 41,000"].map((c) => (
                <span key={c} className="amount rounded-lg bg-white/[0.08] px-2.5 py-1 text-white/75">
                  {c}
                </span>
              ))}
            </div>
          </div>
        </div>
        <p className="relative text-xs text-white/35">© {new Date().getFullYear()} {tRoot("appName")}</p>
      </aside>
      <main className="relative flex flex-col bg-raised">
        <div className="flex items-center justify-between p-6 lg:justify-end">
          <div className="flex items-center gap-2 lg:hidden">
            <BrandMark className="h-8 w-8" />
            <span className="font-display font-bold">{tRoot("appName")}</span>
          </div>
          <div className="flex items-center gap-2">
            <LocaleSwitch />
            <ThemeToggle />
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center px-6 pb-16">
          <div className="w-full max-w-[420px]">{children}</div>
        </div>
      </main>
    </div>
  );
}
