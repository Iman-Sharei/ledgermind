"use client";

import { FormEvent, useState } from "react";
import { useTranslations } from "next-intl";

import { toast } from "@/components/ui/Toast";
import { api, saveJson } from "@/lib/api";
import { chip, errorText, input } from "@/lib/format";

/** Everything held about me as one JSON file (right of access); the password is asked again. */
export function PersonalExport() {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await api<unknown>("/settings/export/", { method: "POST", body: JSON.stringify({ password }) });
      saveJson(data, `ledgermind-personal-data-${new Date().toISOString().slice(0, 10)}.json`);
      setOpen(false);
      toast(t("exportDone"));
    } catch (err) {
      setError(errorText(err, tc("failed")));
    } finally {
      setPassword("");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2 border-t border-line pt-3">
      <h3 className="text-sm font-semibold">{t("personalData")}</h3>
      <p className="text-xs text-muted">{t("personalDataHint")}</p>
      {open ? (
        <form onSubmit={submit} className="animate-pop space-y-2">
          <input
            className={input}
            type="password"
            placeholder={tc("password")}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            autoFocus
          />
          <div className="flex gap-2">
            <button type="submit" className={`${chip} flex-1 py-2`} disabled={!password || busy}>
              {t("personalDataDownload")}
            </button>
            <button type="button" className="btn-secondary py-2" onClick={() => setOpen(false)}>
              {tc("cancel")}
            </button>
          </div>
        </form>
      ) : (
        <button type="button" className={`${chip} w-full py-2`} onClick={() => setOpen(true)}>
          {t("personalDataDownload")}
        </button>
      )}
      {error && <p className="text-xs text-expense">{error}</p>}
    </div>
  );
}
