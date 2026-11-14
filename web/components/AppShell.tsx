"use client";

import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

const tabs = [
  { key: "home", href: "" },
  { key: "assets", href: "/assets" },
  { key: "reports", href: "/reports" },
  { key: "budget", href: "/budget" },
  { key: "dues", href: "/dues" },
] as const;

export function AppShell({ children }: { children: ReactNode }) {
  const t = useTranslations("nav");
  const tRoot = useTranslations();
  const locale = useLocale();
  const pathname = usePathname();
  const base = `/${locale}`;

  const isAuth = pathname.includes("/login") || pathname.includes("/register");

  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col">
      {!isAuth && (
        <header className="bg-gradient-to-b from-[#dce7f2] to-surface px-4 pb-3 pt-6">
          <div className="flex items-center justify-between">
            <div className="font-display text-lg font-bold tracking-tight">{tRoot("appName")}</div>
            <div className="flex items-center gap-3 text-sm">
              <Link href={`${base}/categories`} className="text-muted hover:text-apricot">
                Cats
              </Link>
              <Link href={`${base}/settings`} className="text-muted hover:text-apricot">
                ⚙
              </Link>
            </div>
          </div>
        </header>
      )}
      <main className="flex-1 px-4 pb-28 pt-2">{children}</main>
      {!isAuth && (
        <>
          <Link
            href={`${base}/transactions/new`}
            className="fixed bottom-20 left-4 z-20 flex h-14 w-14 items-center justify-center rounded-full bg-apricot text-2xl text-white shadow-lg shadow-slate/20"
            aria-label="New transaction"
          >
            +
          </Link>
          <nav className="fixed bottom-0 left-0 right-0 border-t border-slate/10 bg-white/95 backdrop-blur">
            <div className="mx-auto flex max-w-md justify-between px-2 py-2">
              {tabs.map((tab) => {
                const href = `${base}${tab.href}`;
                const active =
                  tab.href === ""
                    ? pathname === base || pathname === `${base}/`
                    : pathname.startsWith(href);
                return (
                  <Link
                    key={tab.key}
                    href={href}
                    className={`flex flex-1 flex-col items-center gap-0.5 px-1 py-1 text-[11px] font-medium ${
                      active ? "text-apricot" : "text-muted"
                    }`}
                  >
                    <span className="text-base leading-none">
                      {tab.key === "home" && "⌂"}
                      {tab.key === "assets" && "◎"}
                      {tab.key === "reports" && "▦"}
                      {tab.key === "budget" && "◇"}
                      {tab.key === "dues" && "☰"}
                    </span>
                    {t(tab.key)}
                  </Link>
                );
              })}
            </div>
          </nav>
        </>
      )}
    </div>
  );
}
