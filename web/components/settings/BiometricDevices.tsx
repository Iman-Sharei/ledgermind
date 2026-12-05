"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { api } from "@/lib/api";
import { chip, errorText, input } from "@/lib/format";
import { biometricAvailable, createCredential, CreationOptionsJSON, deviceName } from "@/lib/webauthn";

type Device = { id: number; name: string; created_at: string; last_used_at: string | null };

/** Fingerprint / Face ID / Windows Hello as an alternative to typing the PIN on the lock screen. */
export function BiometricDevices({ pinSet }: { pinSet: boolean }) {
  const t = useTranslations("biometric");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [devices, setDevices] = useState<Device[]>([]);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<Device[]>("/settings/biometric/").then(setDevices).catch(() => setDevices([]));
  }, []);

  useEffect(() => {
    load();
    biometricAvailable().then(setAvailable);
    setName(deviceName());
  }, [load]);

  async function add() {
    setBusy(true);
    setMsg("");
    setError("");
    try {
      const options = await api<CreationOptionsJSON>("/settings/biometric/register/options/", { method: "POST" });
      const credential = await createCredential(options);
      await api("/settings/biometric/register/", { method: "POST", body: JSON.stringify({ ...credential, name }) });
      setMsg(t("added"));
      load();
    } catch (e) {
      // the user closing the system prompt is not an error worth a red line
      if (!(e instanceof DOMException && e.name === "NotAllowedError")) setError(errorText(e, tc("failed")));
    } finally {
      setBusy(false);
    }
  }

  async function remove(device: Device) {
    setError("");
    try {
      await api(`/settings/biometric/${device.id}/`, { method: "DELETE" });
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    }
  }

  const when = (iso: string) => new Date(iso).toLocaleDateString(locale, { dateStyle: "medium" });

  return (
    <div className="space-y-2 border-t border-line pt-3">
      <h3 className="text-sm font-semibold">{t("title")}</h3>
      <p className="text-xs text-muted">{t("hint")}</p>
      <ul className="space-y-1 text-sm">
        {devices.map((d) => (
          <li key={d.id} className="flex items-center justify-between gap-2 rounded-xl bg-surface px-3 py-2">
            <span>
              {d.name || "—"}
              <span className="block text-xs text-muted">
                {t("addedOn", { when: when(d.created_at) })}
                {d.last_used_at ? ` · ${t("usedOn", { when: when(d.last_used_at) })}` : ""}
              </span>
            </span>
            <button type="button" className={chip} onClick={() => remove(d)}>
              {tc("delete")}
            </button>
          </li>
        ))}
      </ul>
      {!pinSet ? (
        <p className="text-xs text-muted">{t("needPin")}</p>
      ) : available === false ? (
        <p className="text-xs text-muted">{t("unavailable")}</p>
      ) : (
        <div className="flex gap-2">
          <input className={input} value={name} onChange={(e) => setName(e.target.value)} maxLength={80} aria-label={t("deviceName")} />
          <button type="button" className={`${chip} whitespace-nowrap`} disabled={busy || available === null} onClick={add}>
            {busy ? "…" : t("add")}
          </button>
        </div>
      )}
      {msg && <p className="text-xs text-income">{msg}</p>}
      {error && <p className="text-xs text-expense">{error}</p>}
    </div>
  );
}
