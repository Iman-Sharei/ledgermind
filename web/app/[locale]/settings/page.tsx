"use client";

import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { usePathname, useRouter } from "next/navigation";

import { AccountSecurity } from "@/components/settings/AccountSecurity";
import { AssistantPrefs, InsightAlerts } from "@/components/settings/AssistantPrefs";
import { BiometricDevices } from "@/components/settings/BiometricDevices";
import { PersonalExport } from "@/components/settings/PersonalExport";
import { PlusSection } from "@/components/settings/PlusSection";
import { PushDevices } from "@/components/settings/PushDevices";
import { Icon, IconName } from "@/components/ui/Icon";
import { toast } from "@/components/ui/Toast";
import { api, isSignedIn, logout, saveJson } from "@/lib/api";
import { applyTheme } from "@/lib/theme";
import { CURRENCIES, chip, dangerBtn, errorText, input, primaryBtn } from "@/lib/format";

type Settings = {
  theme: string;
  lock_enabled: boolean;
  pin_set: boolean;
  remind_daily_transactions: boolean;
  remind_notes: boolean;
  remind_installments: boolean;
  remind_cheques: boolean;
  notify_email: boolean;
  cloud_backup_enabled: boolean;
  insight_alerts: InsightAlerts;
};
type Me = { display_name: string; display_currency: string; locale: string; email: string; timezone: string };
type Account = { id: number; name: string; currency: string };
type CloudList = { storage: "local" | "remote"; encrypted: boolean; results: { name: string; size: number; created_at: string; encrypted: boolean }[] };
type ImportRow = {
  row: number;
  type: "expense" | "income";
  amount: string;
  occurred_on: string;
  title: string;
  category_id: number | null;
  category_source: "csv" | "agent" | "user" | null;
  confidence: number | null;
  duplicate: boolean;
};
type ImportResult = { created: number; skipped_duplicates: number; errors: { row: number; code: string; message: string }[]; rows: ImportRow[] };
type Category = { id: number; name: string; kind: string; children?: { id: number; name: string }[] };

const LOCALES = ["en", "hy", "ru"] as const;
const CSV_FILE_MAX_BYTES = 5 * 1024 * 1024; // the server enforces its own (smaller) IMPORT_MAX_BYTES
const REMINDERS = ["remind_daily_transactions", "remind_notes", "remind_installments", "remind_cheques", "notify_email"] as const;

type SectionId = "profile" | "theme" | "notifications" | "assistant" | "security" | "backups" | "importCsv" | "plus" | "danger";
const SECTIONS: { id: SectionId; icon: IconName }[] = [
  { id: "profile", icon: "users" },
  { id: "theme", icon: "sparkles" },
  { id: "notifications", icon: "bell" },
  { id: "assistant", icon: "bolt" },
  { id: "security", icon: "lock" },
  { id: "backups", icon: "archive" },
  { id: "importCsv", icon: "download" },
  { id: "plus", icon: "gem" },
  { id: "danger", icon: "trash" },
];

function Section({ id, title, icon, danger = false, children }: { id: SectionId; title: string; icon: IconName; danger?: boolean; children: ReactNode }) {
  return (
    <section id={id} className={`card-pad scroll-mt-24 space-y-4 ${danger ? "border-expense/25" : ""}`}>
      <h2 className="flex items-center gap-3 font-display text-base font-bold">
        <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${danger ? "bg-expense/10 text-expense" : "bg-apricot-soft text-apricot"}`}>
          <Icon name={icon} className="h-[18px] w-[18px]" />
        </span>
        {title}
      </h2>
      {children}
    </section>
  );
}

export default function SettingsPage() {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [cloud, setCloud] = useState<CloudList | null>(null);
  const [error, setError] = useState("");

  const loadCloud = useCallback(() => {
    api<CloudList>("/settings/backups/").then(setCloud).catch(() => setCloud(null));
  }, []);

  useEffect(() => {
    if (!isSignedIn()) {
      window.location.href = `/${locale}/login`;
      return;
    }
    api<Settings>("/settings/").then(setSettings).catch((e) => setError(errorText(e, tc("failed"))));
    api<Me>("/accounts/me/").then(setMe).catch(() => undefined);
    api<Account[]>("/ledger/accounts/").then(setAccounts).catch(() => undefined);
    loadCloud();
  }, [locale, tc, loadCloud]);

  /** Run an action; show its message on success, the API's message on failure. */
  async function run<T>(fn: () => Promise<T>, done?: string): Promise<T | undefined> {
    setError("");
    try {
      const result = await fn();
      if (done) toast(done);
      return result;
    } catch (e) {
      setError(errorText(e, tc("failed")));
      return undefined;
    }
  }

  const patchSettings = (body: Partial<Settings>) =>
    run(async () => setSettings(await api<Settings>("/settings/", { method: "PATCH", body: JSON.stringify(body) })), tc("saved"));

  async function switchLocale(next: string) {
    await run(() => api("/accounts/me/", { method: "PATCH", body: JSON.stringify({ locale: next }) }));
    router.push(`/${next}${pathname.replace(/^\/(en|hy|ru)/, "") || ""}`);
  }

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[220px_minmax(0,1fr)]">
      <nav className="sticky top-24 hidden space-y-0.5 lg:block">
        <p className="eyebrow mb-3 px-3">{t("title")}</p>
        {SECTIONS.map((sec) => (
          <a
            key={sec.id}
            href={`#${sec.id}`}
            className={`flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition hover:bg-raised hover:text-slate ${
              sec.id === "danger" ? "text-expense/80" : "text-muted"
            }`}
          >
            <Icon name={sec.icon} className="h-4 w-4" />
            {t(sec.id)}
          </a>
        ))}
      </nav>
      <div className="max-w-3xl space-y-6">
      {error && (
        <div className="sticky top-24 z-10">
          <p className="notice-error animate-pop shadow-card">{error}</p>
        </div>
      )}

      <Section id="profile" icon="users" title={t("profile")}>
        {me && <ProfileForm me={me} onSave={(body) => run(async () => setMe(await api<Me>("/accounts/me/", { method: "PATCH", body: JSON.stringify(body) })), tc("saved"))} />}
        <div className="seg">
          {LOCALES.map((l) => (
            <button key={l} type="button" aria-pressed={locale === l} onClick={() => switchLocale(l)} className="uppercase">
              {l}
            </button>
          ))}
        </div>
      </Section>

      <Section id="theme" icon="sparkles" title={t("theme")}>
        <div className="seg">
          {(["light", "dark", "system"] as const).map((th) => (
            <button
              key={th}
              type="button"
              aria-pressed={settings?.theme === th}
              onClick={async () => {
                await patchSettings({ theme: th });
                applyTheme(th);
              }}
            >
              {t(`themes.${th}`)}
            </button>
          ))}
        </div>
      </Section>

      <Section id="notifications" icon="bell" title={t("notifications")}>
        {settings &&
          REMINDERS.map((key) => (
            <label key={key} className="flex cursor-pointer items-center justify-between gap-3 rounded-xl px-1 py-1.5 text-sm">
              {t(`prefs.${key}`)}
              <input type="checkbox" className="toggle" checked={settings[key]} onChange={(e) => patchSettings({ [key]: e.target.checked })} />
            </label>
          ))}
        <p className="text-xs text-muted">{t("notifyHint")}</p>
        <PushDevices />
      </Section>

      <Section id="assistant" icon="bolt" title={t("assistant")}>
        {settings && <AssistantPrefs level={settings.insight_alerts} onLevel={(insight_alerts) => patchSettings({ insight_alerts })} />}
      </Section>

      <Section id="security" icon="lock" title={t("security")}>
        {settings && (
          <PinForm
            pinSet={settings.pin_set}
            onSet={(pin, current_pin) =>
              run(async () => {
                await api("/settings/pin/", { method: "POST", body: JSON.stringify({ pin, current_pin }) });
                setSettings(await api<Settings>("/settings/"));
              }, t("pinSaved"))
            }
            onRemove={(current_pin) =>
              run(async () => {
                await api("/settings/pin/", { method: "DELETE", body: JSON.stringify({ current_pin }) });
                setSettings(await api<Settings>("/settings/"));
              }, t("pinRemoved"))
            }
          />
        )}
        {settings?.pin_set && (
          <label className="flex items-center justify-between gap-3 text-sm">
            {t("lockOn")}
            <input type="checkbox" className="toggle" checked={settings.lock_enabled} onChange={(e) => patchSettings({ lock_enabled: e.target.checked })} />
          </label>
        )}
        {settings && <BiometricDevices pinSet={settings.pin_set} />}
        <AccountSecurity />
      </Section>

      <Section id="backups" icon="archive" title={t("backups")}>
        <button
          type="button"
          className={`${chip} w-full py-2`}
          onClick={() =>
            run(async () => saveJson(await api<unknown>("/settings/backup/"), `ledgermind-backup-${new Date().toISOString().slice(0, 10)}.json`))
          }
        >
          {t("download")}
        </button>
        <RestoreFileForm
          onRestore={(backup, password, replace) =>
            run(async () => {
              const res = await api<{ restored: Record<string, number> }>("/settings/backup/restore/", {
                method: "POST",
                body: JSON.stringify({ backup, password, replace }),
              });
              return res;
            }, t("restoreDone"))
          }
        />
        <div className="space-y-2 border-t border-line pt-3">
          <h3 className="text-sm font-semibold">{t("cloud")}</h3>
          {settings && (
            <label className="flex items-center justify-between gap-3 text-sm">
              {t("cloudOn")}
              <input type="checkbox" className="toggle" checked={settings.cloud_backup_enabled} onChange={(e) => patchSettings({ cloud_backup_enabled: e.target.checked })} />
            </label>
          )}
          {cloud && (
            <p className="text-xs text-muted">
              {t(cloud.storage === "local" ? "storageLocal" : "storageRemote")}
              {cloud.encrypted ? ` · ${t("encrypted")}` : ""}
            </p>
          )}
          <button type="button" className={`${chip} w-full py-2`} onClick={() => run(() => api("/settings/backups/", { method: "POST" }), tc("done")).then(loadCloud)}>
            {t("backupNow")}
          </button>
          {cloud?.results.length === 0 && <p className="text-xs text-muted">{t("noBackups")}</p>}
          <ul className="space-y-1 text-xs">
            {cloud?.results.map((b) => (
              <CloudRow
                key={b.name}
                backup={b}
                onRestore={(password) =>
                  run(() => api("/settings/backups/restore/", { method: "POST", body: JSON.stringify({ name: b.name, password }) }), t("restoreDone"))
                }
              />
            ))}
          </ul>
        </div>
        <PersonalExport />
      </Section>

      <Section id="importCsv" icon="download" title={t("importCsv")}>
        <ImportForm accounts={accounts} onError={setError} onMessage={(m) => toast(m)} />
      </Section>

      <Section id="plus" icon="gem" title={t("plus")}>
        <PlusSection />
      </Section>

      <Section id="danger" icon="trash" danger title={t("danger")}>
        <PasswordAction
          label={t("wipe")}
          hint={t("wipeHint")}
          onConfirm={(password) => run(() => api("/settings/wipe/", { method: "POST", body: JSON.stringify({ password }) }), t("wiped"))}
        />
        <PasswordAction
          label={t("deleteAccount")}
          hint={t("deleteHint")}
          onConfirm={async (password) => {
            setError("");
            try {
              await api("/accounts/me/", { method: "DELETE", body: JSON.stringify({ password }) }); // 204: no body
              await logout();
              window.location.href = `/${locale}/register`;
            } catch (e) {
              setError(errorText(e, tc("failed")));
            }
          }}
        />
      </Section>

      <button
        type="button"
        onClick={async () => {
          await logout();
          window.location.href = `/${locale}/login`;
        }}
        className="btn-danger w-full py-3"
      >
        <Icon name="logout" className="h-4 w-4" />
        {t("logout")}
      </button>
      </div>
    </div>
  );
}

function ProfileForm({ me, onSave }: { me: Me; onSave: (body: Partial<Me>) => void }) {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const [name, setName] = useState(me.display_name);
  const [currency, setCurrency] = useState(me.display_currency);
  const [zone, setZone] = useState(me.timezone ?? "");
  const zones = Intl.supportedValuesOf("timeZone");
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSave({ display_name: name, display_currency: currency, timezone: zone });
      }}
    >
      <p className="text-xs text-muted">{me.email}</p>
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_160px]">
      <label className="block">
        <span className="label">{t("displayName")}</span>
        <input className={input} placeholder={t("displayName")} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="block">
        <span className="label">{t("displayCurrency")}</span>
        <select className={input} value={currency} onChange={(e) => setCurrency(e.target.value)}>
          {CURRENCIES.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      <label className="block sm:col-span-2">
        <span className="label">{t("timezone")}</span>
        <select className={input} value={zone} onChange={(e) => setZone(e.target.value)}>
          <option value="">{t("timezoneDefault")}</option>
          {(zones.includes(zone) || !zone ? zones : [zone, ...zones]).map((z) => (
            <option key={z} value={z}>
              {z.replace(/_/g, " ")}
            </option>
          ))}
        </select>
        <span className="mt-1 block text-xs text-muted">{t("timezoneHint")}</span>
      </label>
      </div>
      <button type="submit" className="btn-dark py-2">
        {tc("save")}
      </button>
    </form>
  );
}

function PinForm({ pinSet, onSet, onRemove }: { pinSet: boolean; onSet: (pin: string, current: string) => void; onRemove: (current: string) => void }) {
  const t = useTranslations("settings");
  const [pin, setPin] = useState("");
  const [current, setCurrent] = useState("");
  const digits = (v: string) => v.replace(/\D/g, "").slice(0, 8);
  function submit(e: FormEvent) {
    e.preventDefault();
    onSet(pin, current);
    setPin("");
    setCurrent("");
  }
  return (
    <form onSubmit={submit} className="space-y-2">
      <p className="text-xs text-muted">{pinSet ? t("pinIsSet") : t("pinNotSet")}</p>
      {pinSet && (
        <input className={input} type="password" inputMode="numeric" placeholder={t("currentPin")} value={current} onChange={(e) => setCurrent(digits(e.target.value))} />
      )}
      <input className={input} type="password" inputMode="numeric" placeholder={t("newPin")} value={pin} onChange={(e) => setPin(digits(e.target.value))} />
      <div className="flex gap-2">
        <button type="submit" className={chip} disabled={pin.length < 4}>
          {t("savePin")}
        </button>
        {pinSet && (
          <button
            type="button"
            className={chip}
            disabled={current.length < 4}
            onClick={() => {
              onRemove(current);
              setCurrent("");
            }}
          >
            {t("removePin")}
          </button>
        )}
      </div>
    </form>
  );
}

function RestoreFileForm({ onRestore }: { onRestore: (backup: unknown, password: string, replace: boolean) => void }) {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState("");
  const [replace, setReplace] = useState(false);
  const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!file) return;
    try {
      onRestore(JSON.parse(await file.text()), password, replace);
      setPassword("");
    } catch {
      setError(t("badFile"));
    }
  }
  return (
    <form onSubmit={submit} className="space-y-2 border-t border-line pt-3">
      <h3 className="text-sm font-semibold">{t("restoreFile")}</h3>
      <input type="file" accept="application/json,.json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-xs" />
      <label className="flex items-center gap-2 text-xs text-expense">
        <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
        {t("replaceAll")}
      </label>
      <input className={input} type="password" placeholder={tc("password")} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
      {error && <p className="text-xs text-expense">{error}</p>}
      <button type="submit" className={chip} disabled={!file || !password}>
        {t("restore")}
      </button>
    </form>
  );
}

function CloudRow({ backup, onRestore }: { backup: CloudList["results"][number]; onRestore: (password: string) => void }) {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  return (
    <li className="rounded-xl bg-surface px-3 py-2">
      <div className="flex items-center justify-between">
        <span>
          {new Date(backup.created_at).toLocaleString()} · {Math.ceil(backup.size / 1024)} KB{backup.encrypted ? " · 🔒" : ""}
        </span>
        <button type="button" className={chip} onClick={() => setOpen(!open)}>
          {t("restore")}
        </button>
      </div>
      {open && (
        <form
          className="mt-2 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (window.confirm(t("restoreConfirm"))) onRestore(password);
            setPassword("");
          }}
        >
          <input className={input} type="password" placeholder={tc("password")} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <button type="submit" className={chip} disabled={!password}>
            {tc("save")}
          </button>
        </form>
      )}
    </li>
  );
}

function PasswordAction({ label, hint, onConfirm }: { label: string; hint: string; onConfirm: (password: string) => void }) {
  const tc = useTranslations("common");
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  return (
    <div className="space-y-2">
      <button type="button" className={`${dangerBtn} w-full`} onClick={() => setOpen(!open)}>
        {label}
      </button>
      {open && (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (window.confirm(hint)) onConfirm(password);
            setPassword("");
          }}
        >
          <p className="text-xs text-muted">{hint}</p>
          <input className={input} type="password" placeholder={tc("password")} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <button type="submit" className={dangerBtn} disabled={!password}>
            {label}
          </button>
        </form>
      )}
    </div>
  );
}

function ImportForm({ accounts, onError, onMessage }: { accounts: Account[]; onError: (m: string) => void; onMessage: (m: string) => void }) {
  const t = useTranslations("settings");
  const tc = useTranslations("common");
  const [accountId, setAccountId] = useState<number | "">("");
  const [csvText, setCsvText] = useState("");
  const [preview, setPreview] = useState<ImportResult | null>(null);
  const [choices, setChoices] = useState<Record<number, string>>({});
  const [categories, setCategories] = useState<Category[]>([]);
  const [busy, setBusy] = useState(false);
  const selected = accountId || accounts[0]?.id || "";

  useEffect(() => {
    api<Category[]>("/ledger/categories/").then(setCategories).catch(() => undefined);
  }, []);

  async function send(extra: Record<string, unknown>) {
    onError("");
    onMessage("");
    setBusy(true);
    try {
      return await api<ImportResult>("/imports/csv/", { method: "POST", body: JSON.stringify({ account_id: selected, csv_text: csvText, ...extra }) });
    } catch (err) {
      onError(errorText(err, tc("failed")));
      return null;
    } finally {
      setBusy(false);
    }
  }

  function reportErrors(result: ImportResult, skipRows: ImportRow[] = []) {
    // Rows still in the preview (e.g. an unknown category in the file) are fixed there, not reported as failures.
    const failed = result.errors.filter((er) => !skipRows.some((r) => r.row === er.row));
    if (failed.length) {
      const details = failed.slice(0, 3).map((er) => `#${er.row}: ${er.message}`).join("; ");
      onError(t("rowsFailed", { count: failed.length, details }));
    }
  }

  // Step 1: dry run. Every row comes back with its category (from the file or the agent's suggestion); nothing is saved.
  async function runPreview(e: FormEvent) {
    e.preventDefault();
    const result = await send({ dry_run: true, auto_categorize: true });
    if (!result) return;
    setPreview(result);
    setChoices(Object.fromEntries(result.rows.map((r) => [r.row, r.category_id ? String(r.category_id) : ""])));
    reportErrors(result, result.rows);
  }

  // Step 2: the real import, with the category the user confirmed for each row.
  async function confirmImport() {
    if (!preview) return;
    const overrides = Object.fromEntries(preview.rows.filter((r) => !r.duplicate).map((r) => [r.row, choices[r.row] ? Number(choices[r.row]) : null]));
    const result = await send({ category_overrides: overrides });
    if (!result) return;
    const skipped = result.skipped_duplicates ? ` · ${t("duplicates", { count: result.skipped_duplicates })}` : "";
    onMessage(`${t("imported", { count: result.created })}${skipped}`);
    reportErrors(result);
    setPreview(null);
    if (!result.errors.length) setCsvText("");
  }

  return (
    <div className="space-y-2">
      <form onSubmit={runPreview} className="space-y-2">
        <select
          className={input}
          value={selected}
          onChange={(e) => {
            setAccountId(Number(e.target.value));
            setPreview(null);
          }}
          aria-label={tc("account")}
        >
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.currency})
            </option>
          ))}
        </select>
        <label className="block text-xs text-muted">
          {t("csvFile")}
          <input
            type="file"
            accept=".csv,text/csv"
            className="mt-1 block w-full text-xs"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              e.target.value = ""; // picking the same file again re-reads it
              if (!file) return;
              if (file.size > CSV_FILE_MAX_BYTES) return onError(t("csvTooLarge"));
              try {
                // fatal: a non-UTF-8 file is refused instead of silently mangling Persian/Armenian text
                setCsvText(new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()));
                setPreview(null);
                onError("");
              } catch {
                onError(t("csvEncoding"));
              }
            }}
          />
        </label>
        <textarea
          className={`${input} font-mono text-xs`}
          rows={5}
          placeholder={"date,amount,type,title,note,category\n2026-01-15,1200,expense,Coffee,,Café"}
          value={csvText}
          onChange={(e) => {
            setCsvText(e.target.value);
            setPreview(null); // line numbers in the preview belong to this exact text
          }}
        />
        {!preview && (
          <button type="submit" className={primaryBtn} disabled={busy || !csvText.trim() || !selected}>
            {busy ? "…" : t("preview")}
          </button>
        )}
      </form>
      {preview && (
        <div className="space-y-2">
          <p className="text-xs text-muted">{t("previewHint")}</p>
          <ul className="space-y-2">
            {preview.rows.map((r) => {
              const choice = choices[r.row] ?? "";
              const kept = choice !== "" && choice === String(r.category_id);
              return (
                <li key={r.row} className={`rounded-xl border border-line px-4 py-3 text-sm ${r.duplicate ? "opacity-50" : ""}`}>
                  <div className="flex justify-between gap-2">
                    <span>
                      #{r.row} · {r.title || "—"} <span className="text-xs text-muted">{r.occurred_on}</span>
                    </span>
                    <span className={`amount whitespace-nowrap ${r.type === "expense" ? "text-expense" : "text-income"}`}>
                      {r.type === "expense" ? "−" : "+"}
                      {r.amount}
                    </span>
                  </div>
                  {r.duplicate ? (
                    <p className="mt-1 text-xs text-muted">{t("duplicateRow")}</p>
                  ) : (
                    <div className="mt-1 flex items-center gap-2">
                      <select className={input} value={choice} onChange={(e) => setChoices({ ...choices, [r.row]: e.target.value })} aria-label={tc("category")}>
                        <option value="">{tc("noCategory")}</option>
                        {categories
                          .filter((c) => c.kind === r.type)
                          .map((c) => [
                            <option key={c.id} value={c.id}>
                              {c.name}
                            </option>,
                            ...(c.children ?? []).map((ch) => (
                              <option key={ch.id} value={ch.id}>
                                {`  — ${ch.name}`}
                              </option>
                            )),
                          ])}
                      </select>
                      {kept && r.category_source === "agent" ? (
                        <span className="whitespace-nowrap text-[11px] text-agent">{t("suggested", { percent: Math.round((r.confidence ?? 0) * 100) })}</span>
                      ) : kept && r.category_source === "csv" ? (
                        <span className="whitespace-nowrap text-[11px] text-muted">{t("fromFile")}</span>
                      ) : null}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="flex gap-2">
            <button type="button" className={primaryBtn} disabled={busy || preview.created === 0} onClick={confirmImport}>
              {busy ? "…" : t("importRows", { count: preview.created })}
            </button>
            <button type="button" className={chip} onClick={() => setPreview(null)}>
              {tc("cancel")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
