"use client";

import { FormEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { useTranslations } from "next-intl";

import { api, isSignedIn } from "@/lib/api";
import { Icon } from "@/components/ui/Icon";
import { errorText, input, primaryBtn } from "@/lib/format";
import { applyTheme } from "@/lib/theme";
import { biometricAvailable, getAssertion, RequestOptionsJSON } from "@/lib/webauthn";

const UNLOCKED_AT = "ledgermind_unlocked_at";
const IDLE_MS = 5 * 60 * 1000;

function readUnlockedAt(): number {
  try {
    return Number(sessionStorage.getItem(UNLOCKED_AT) || 0);
  } catch {
    return 0;
  }
}

function touch() {
  try {
    sessionStorage.setItem(UNLOCKED_AT, String(Date.now()));
  } catch {
    /* storage unavailable: the lock simply asks again next time */
  }
}

/**
 * App lock (Poolaki «قفل»): when the user turned the PIN lock on, ask for it on open and after
 * 5 idle minutes. The PIN is checked by the API (with lockout after repeated failures); a registered
 * fingerprint / face authenticator (WebAuthn) can open it instead. This is a privacy screen for a shared
 * device; the API itself is protected by the session tokens.
 */
export function LockGate({ children }: { children: ReactNode }) {
  const t = useTranslations("lock");
  const tb = useTranslations("biometric");
  const [state, setState] = useState<"checking" | "locked" | "open">("checking");
  const [biometric, setBiometric] = useState(false);
  const [pin, setPin] = useState("");
  const [error, setError] = useState("");
  const lockOn = useRef(false);

  useEffect(() => {
    if (!isSignedIn()) {
      setState("open");
      return;
    }
    api<{ lock_enabled: boolean; pin_set: boolean; theme: string }>("/settings/")
      .then((s) => {
        applyTheme(s.theme); // the account's theme wins over this browser's cached copy
        lockOn.current = s.lock_enabled && s.pin_set;
        setState(lockOn.current && Date.now() - readUnlockedAt() > IDLE_MS ? "locked" : "open");
      })
      .catch(() => setState("open"));
  }, []);

  // Offer fingerprint / face only when this account has a registered authenticator and the device has one.
  useEffect(() => {
    if (state !== "locked") return;
    Promise.all([api<unknown[]>("/settings/biometric/").catch(() => []), biometricAvailable()]).then(([devices, ok]) =>
      setBiometric(ok && devices.length > 0),
    );
  }, [state]);

  async function unlockBiometric() {
    setError("");
    try {
      const options = await api<RequestOptionsJSON>("/settings/biometric/unlock/options/", { method: "POST" });
      const assertion = await getAssertion(options);
      await api("/settings/biometric/unlock/", { method: "POST", body: JSON.stringify(assertion) });
      touch();
      setState("open");
    } catch (err) {
      // closing the system prompt is not a failure worth showing; anything else falls back to the PIN
      if (!(err instanceof DOMException && err.name === "NotAllowedError")) setError(tb("failed"));
    }
  }

  const onActivity = useCallback(() => {
    if (state === "open") touch();
  }, [state]);

  useEffect(() => {
    if (state !== "open") return;
    touch();
    window.addEventListener("pointerdown", onActivity);
    window.addEventListener("keydown", onActivity);
    const timer = window.setInterval(() => {
      if (lockOn.current && Date.now() - readUnlockedAt() > IDLE_MS) setState("locked");
    }, 30_000);
    return () => {
      window.removeEventListener("pointerdown", onActivity);
      window.removeEventListener("keydown", onActivity);
      window.clearInterval(timer);
    };
  }, [state, onActivity]);

  async function unlock(e: FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/settings/pin/verify/", { method: "POST", body: JSON.stringify({ pin }) });
      touch();
      setPin("");
      setState("open");
    } catch (err) {
      setError(errorText(err, t("wrong")));
    }
  }

  if (state === "checking") return null;
  if (state === "open") return <>{children}</>;
  return (
    <form onSubmit={unlock} className="card mx-auto mt-16 max-w-sm space-y-4 p-8 text-center shadow-lift">
      <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-navy text-apricot">
        <Icon name="lock" className="h-6 w-6" />
      </span>
      <h1 className="font-display text-xl font-bold">{t("title")}</h1>
      <p className="text-sm text-muted">{t("hint")}</p>
      {biometric && (
        <button type="button" className="btn-secondary w-full" onClick={unlockBiometric}>
          {tb("unlock")}
        </button>
      )}
      <input
        className={`${input} text-center text-lg tracking-[0.5em]`}
        type="password"
        inputMode="numeric"
        autoFocus
        maxLength={8}
        aria-label={t("pin")}
        value={pin}
        onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))}
      />
      {error && <p className="text-sm text-expense">{error}</p>}
      <button type="submit" className={primaryBtn} disabled={pin.length < 4}>
        {t("unlock")}
      </button>
    </form>
  );
}
