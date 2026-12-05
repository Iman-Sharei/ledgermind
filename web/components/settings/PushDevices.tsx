"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";

import { toast } from "@/components/ui/Toast";
import { api } from "@/lib/api";
import { chip, errorText, shortDate } from "@/lib/format";

type Device = { id: number; service: string; user_agent: string; created_at: string; last_success_at: string | null };
type State = { enabled: boolean; public_key: string | null; subscriptions: Device[] };

const supported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** The VAPID public key arrives base64url-encoded; pushManager.subscribe wants the raw bytes. */
function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4);
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
}

/** Browser notifications (Web Push) for reminders: switch for this browser, the subscribed devices, a test send. */
export function PushDevices() {
  const t = useTranslations("push");
  const tc = useTranslations("common");
  const locale = useLocale();
  const [state, setState] = useState<State | null>(null);
  const [mine, setMine] = useState<PushSubscription | null>(null); // this browser's subscription, if any
  const [canPush, setCanPush] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<State>("/settings/push/").then(setState).catch(() => setState(null));
  }, []);

  useEffect(() => {
    load();
    if (!supported()) return setCanPush(false);
    navigator.serviceWorker
      .getRegistration("/")
      .then((reg) => reg?.pushManager.getSubscription())
      .then((sub) => setMine(sub ?? null))
      .catch(() => undefined);
  }, [load]);

  async function step(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
      load();
    } catch (e) {
      setError(errorText(e, tc("failed")));
    } finally {
      setBusy(false);
    }
  }

  const enable = () =>
    step(async () => {
      if ((await Notification.requestPermission()) !== "granted") throw new Error(t("blocked"));
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const sub =
        (await reg.pushManager.getSubscription()) ??
        (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(state?.public_key ?? "") }));
      await api("/settings/push/subscribe/", { method: "POST", body: JSON.stringify(sub.toJSON()) });
      setMine(sub);
      toast(t("turnedOn"));
    });

  const disable = () =>
    step(async () => {
      if (!mine) return;
      // The server copy may already be gone (expired endpoint): stop the browser side either way.
      await api("/settings/push/unsubscribe/", { method: "POST", body: JSON.stringify({ endpoint: mine.endpoint }) }).catch(() => undefined);
      await mine.unsubscribe();
      setMine(null);
      toast(t("turnedOff"));
    });

  const test = () =>
    step(async () => {
      const res = await api<{ sent: number; gone: number; failed: number }>("/settings/push/test/", { method: "POST" });
      toast(t("testSent", { count: res.sent }), res.sent > 0 ? "ok" : "error");
    });

  // The server has no VAPID key: no switch at all.
  if (!state?.enabled) return null;

  return (
    <div className="space-y-3 border-t border-line pt-3">
      <div className="flex items-center justify-between gap-3 text-sm">
        <div>
          <p className="font-semibold">{t("title")}</p>
          <p className="text-xs text-muted">{canPush ? t("hint") : t("unsupported")}</p>
        </div>
        {canPush && (
          <input
            type="checkbox"
            className="toggle"
            checked={Boolean(mine)}
            disabled={busy}
            onChange={(e) => (e.target.checked ? enable() : disable())}
            aria-label={t("title")}
          />
        )}
      </div>
      {state.subscriptions.length > 0 && (
        <>
          <ul className="stagger space-y-1 text-xs">
            {state.subscriptions.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-3 rounded-lg bg-surface px-3 py-2">
                <span className="min-w-0 truncate" title={d.user_agent}>
                  {d.user_agent || d.service}
                </span>
                <span className="shrink-0 text-muted">
                  {d.last_success_at ? t("lastSent", { date: shortDate(d.last_success_at, locale) }) : t("since", { date: shortDate(d.created_at, locale) })}
                </span>
              </li>
            ))}
          </ul>
          <button type="button" className={`${chip} w-full py-2`} disabled={busy} onClick={test}>
            {t("test")}
          </button>
        </>
      )}
      {error && <p className="text-xs text-expense">{error}</p>}
    </div>
  );
}
