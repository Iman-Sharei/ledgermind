"use client";

import { useTranslations } from "next-intl";

export function AgentStrip() {
  const t = useTranslations("home");
  return (
    <div className="mb-3 rounded-2xl border border-agent/20 bg-[#e8eef5] px-3 py-2.5 text-sm text-agent">
      {t("agentSoon")}
    </div>
  );
}
