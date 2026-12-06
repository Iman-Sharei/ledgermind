<pre align="center">
@@@      @@@@@@@  @@@@@\    /@@@@\  @@@@@@@  @@@@@\   @@\   /@@  @@@@@@@  @@\    @@  @@@@@\
@@@      @@@      @@@  \@  @@/      @@@      @@@  \@  @@@\ /@@@    @@@    @@@\   @@  @@@  \@
@@@      @@@      @@@   @  @@       @@@      @@@  /@  @@@@@@@@@    @@@    @@ \@\ @@  @@@   @
@@@      @@@@@    @@@   @  @@  @@@  @@@@@    @@@@@/   @@ \@/ @@    @@@    @@  \@\@@  @@@   @
@@@      @@@      @@@   @  @@    @  @@@      @@@ \@\  @@     @@    @@@    @@   \@@@  @@@   @
@@@      @@@      @@@  /@  @@\   @  @@@      @@@  \@  @@     @@    @@@    @@    \@@  @@@  /@
@@@@@@@  @@@@@@@  @@@@@/    \@@@@/  @@@@@@@  @@@   \  @@     @@  @@@@@@@  @@     \@  @@@@@/

        PERSONAL ACCOUNTING · AI-ASSISTED INSIGHTS
           AMD · EUR · USD · GBP · RUB LEDGERS
             THE AGENT PROPOSES · YOU CONFIRM
</pre>

<p align="center">
  <img src="assets/ledgermind-banner.svg" alt="LedgerMind: personal accounting with an AI agent that never writes without your confirmation" width="100%">
</p>

<h1 align="center">📒 LedgerMind</h1>

<p align="center">
  <strong>LedgerMind</strong> = a <em>ledger</em> you own + a <em>mind</em> that advises.<br>
  <strong>Multi-currency personal accounting</strong> for Armenia &amp; Europe with an <strong>AI agent that proposes, and you confirm</strong>.<br>
  Nothing the agent suggests is written until you say yes.
</p>

<p align="center">
  <a href="https://github.com/Iman-Sharei/ledgermind/actions/workflows/ci.yml"><img src="https://github.com/Iman-Sharei/ledgermind/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
  <img src="https://img.shields.io/badge/Django-6-0C4B33?logo=django&logoColor=white" alt="Django 6">
  <img src="https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white" alt="Next.js 15">
  <img src="https://img.shields.io/badge/UI-EN%20%C2%B7%20HY%20%C2%B7%20RU-E36A2E" alt="UI languages: English, Armenian, Russian">
  <img src="https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/agent%20eval-100%25%20gate-0D7A4F" alt="Agent eval gate">
  <a href="https://github.com/Iman-Sharei/ledgermind/stargazers"><img src="https://img.shields.io/github/stars/Iman-Sharei/ledgermind?style=social" alt="Stars"></a>
</p>

<p align="center">
  <a href="#-why">Why</a> ·
  <a href="#-how-it-works-in-3-steps">How it works</a> ·
  <a href="#-screenshots">Screenshots</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-the-agent">Agent</a> ·
  <a href="#-security">Security</a> ·
  <a href="#-operations">Operations</a> ·
  <a href="#-integrations">Integrations</a>
</p>

> 🐙 Repo: [`Iman-Sharei/ledgermind`](https://github.com/Iman-Sharei/ledgermind) · Web: **Next.js 15** (English · Armenian · Russian) · API: **Django 6 + DRF** · Data: **PostgreSQL 16 + pgvector**

---

## ✨ Why

<img align="right" width="300" src="assets/ledgermind-mascot.png" alt="LedgerMind fox mascot, asleep on a ledger with its big tail toward you">

Most money apps are either a form with a chart on top, or a chatbot that improvises with your finances. Neither is something you can trust with your whole financial life.

- 🧾 "Just a ledger" → you type everything, and it never helps you decide
- 🤖 "A chatbot on my data" → it invents numbers, and it can change things you never approved
- 🌍 "My money is in AMD, EUR and RUB" → most apps assume one currency

**LedgerMind keeps a strict ledger, adds an agent that can read freely, and lets it write only through a confirmation gate.**

<br clear="all">

---

## 🚀 How it works, in 3 steps

1. **Record**: type "coffee 1500 AMD yesterday" (or add a transaction, import a CSV, schedule an installment)
2. **Review**: the agent drafts a transaction, a budget limit, a category or a payment as a *suggestion*; the verdict on "can I afford it?" is computed from your own numbers
3. **Confirm**: apply one action, apply them all, edit them first, or dismiss. Every confirmed change can be undone once

Your ledger stays the source of truth. The agent never edits it on its own.

---

## 📸 Screenshots

<p align="center">
  <img src="assets/screenshots/home-agent.png" alt="Home: balances per currency, an insight with confirmable actions, and a typed message turned into a draft expense" width="100%">
  <br><sub><b>Home</b>: type “coffee 1500 AMD yesterday” and the agent drafts the transaction. Nothing is recorded until you press <i>Record</i>.</sub>
</p>

<table>
  <tr>
    <td width="50%"><img src="assets/screenshots/insights.png" alt="Insights with confirmable actions"><br><sub><b>Insights</b>: proactive, each with actions you confirm, or dismiss</sub></td>
    <td width="50%"><img src="assets/screenshots/budget.png" alt="Budgets per category with pace forecast"><br><sub><b>Budget</b>: monthly limits, pace forecast, “suggest budgets”</sub></td>
  </tr>
  <tr>
    <td colspan="2"><img src="assets/screenshots/reports.png" alt="Reports: net, income, expense, daily chart and category breakdown"><br><sub><b>Reports</b>: per-currency totals, daily spend, category breakdown, PDF / Excel export</sub></td>
  </tr>
</table>

> The screenshots use a throwaway demo account on local sample data. The web app also ships in Armenian and Russian (EN · HY · RU switch, bottom left).

---

## 📥 Quick start

Local API and web:

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-local.txt
export DJANGO_ENV=local
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 8000
```

```bash
cd web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000/api npm run dev
```

Open http://localhost:3000 and create an account on the sign-up page. API docs (Swagger) are at http://localhost:8000/api/docs/.

Everything in one command (Postgres, Redis, Celery, nginx), see [Docker](#-docker) below. With no API keys at all the agent still works (rules + lexical embeddings).

| Layer | Tech |
|-------|------|
| API | Django 6 + DRF (`APIView` + service layer) |
| Web (the only client) | Next.js 15 + next-intl: English, Armenian, Russian |
| Data | Postgres 16 (+ pgvector) · Redis · Celery |
| Edge | nginx |
| Agent | routed graph (LangGraph style) · OpenAI-compatible LLM optional · LangSmith tracing optional |

---

## 🧩 What it does

| Area | In the web app |
|---|---|
| 💱 **Accounts & transactions** | cards, cash and savings per currency (AMD · EUR · USD · GBP · RUB); expenses, income and transfers; cross-currency transfers use the amount received, your rate or a stored FX rate; search across transactions and notes |
| 🗂️ **Categories** | your own category → subcategory tree, with agent suggestions for a title |
| 🧮 **Budget** | monthly limits per category, progress and a pace forecast, “suggest budgets” from your spending |
| 📊 **Reports** | per-currency net / income / expense, daily chart, category breakdown, month or date range; **PDF** statement and **Excel** export |
| 📅 **Due** | installments, cheques, parties (who owes whom), notes and reminders |
| 💎 **Assets** | what you own, per currency |
| 🤖 **Assistant** | records what you type, answers questions about your money, advises on affordability / loans / installments, raises proactive insights; every write waits for your confirmation |
| 🔔 **Reminders** | in-app, plus e-mail, webhook and browser (Web Push) when configured |
| ⚙️ **Settings** | CSV import (dry-run preview, auto-categorise, per-row overrides), personal-data export, biometric unlock (WebAuthn), push devices, assistant preferences, optional Plus subscription |
| 🎨 **UI** | light and dark theme, language switch (EN · HY · RU) |

### 🌐 Languages

| Where | Languages |
|---|---|
| Web UI | English, Armenian, Russian |
| What you type to the assistant | English, Armenian, Russian, and Persian |
| API error `message` (`code` never changes) | English, Armenian, Russian, Persian, picked from your profile or `Accept-Language` |

The web UI has no Persian translation yet; Persian is understood only on the API side.

---

## 🧠 The agent
Works offline (rules + lexical embeddings); set `OPENAI_API_KEY` (optionally `OPENAI_BASE_URL`, `OPENAI_MODEL`) for the LLM tool loop.

| Endpoint | Purpose |
|---|---|
| `GET /api/agent/strip/` | Home card: top insight or cached advice |
| `POST /api/agent/ask/` | Ask LedgerMind: records what you describe, advises, plans budgets or answers (`message`, optional `year`/`month`/`currency` screen context) |
| `POST /api/agent/capture/` | Typed text → draft transaction ("coffee 1500 AMD yesterday"; no SMS) |
| `POST /api/agent/advise/` | Affordability / loan / installment advice (`amount`, `currency`, `term_months`, `thread_id`) |
| `GET /api/agent/insights/` | Proactive insights with confirmable actions |
| `POST /api/agent/categorize/` | Category suggestions for a title |
| `POST /api/agent/budget-plan/` | Proposed monthly limits |
| `GET /api/agent/budget-rules/` | How your budget rules work, in your language (read-only) |
| `GET /api/agent/suggestions/` | Pending and past suggestions |
| `POST /api/agent/suggestions/{id}/confirm/` | Apply selected actions atomically (`action_indexes`, `overrides`) |
| `POST /api/agent/suggestions/{id}/feedback/` | Accept / dismiss (dismiss snoozes an insight) |
| `POST /api/agent/suggestions/{id}/undo/` | Undo a confirmed suggestion (once, within `AGENT_UNDO_WINDOW_HOURS`) |

Nothing the agent proposes is written until the user confirms it (including the transactions it drafts); there is no SMS ingestion. Set `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` to trace agent runs. Daily token / cost caps
(`AGENT_DAILY_*_CAP*`) and a circuit breaker fall back to the rules; `make eval` runs the offline eval (100 % gate).

**Design in one paragraph:** one routed graph (record · budget · advise · ask), not a free-form ReAct loop. The router is deterministic and multilingual (English, Armenian, Russian, Persian), so behaviour is the same with or without an LLM. Parsers, the affordability verdict, the budget planner and the insight detectors are all deterministic; the LLM adds language, gap filling and open questions.

| Invariant | What it means |
|---|---|
| 🧱 **Only the action registry writes** | each action has a payload serializer, an ownership check and calls the normal domain service, so balance guards, currency match and locking still apply |
| 🔢 **Numbers never come from the LLM** | affordability is computed from per-currency averages, 30-day obligations and the debt-to-income ratio; the LLM may explain it, never override it |
| ✋ **Human in the loop** | the run ends with a pending suggestion; you confirm per action, edit, or dismiss; suggestions expire |
| 🧾 **Staged writes** | the model gets read-only tools plus one `propose_action` tool that validates against the registry; nothing is applied in the graph |
| 🧼 **Untrusted text stays data** | user messages, notes and RAG chunks are sanitised and wrapped in `<data>` tags; output is PII-stripped (phones, e-mails, card numbers) before it is stored |
| ⏱️ **Budgets & fallback** | timeouts, retries, max tool steps, wall-clock deadline, daily token / cost caps and a circuit breaker; any failure falls back to the rules engine |
| 💱 **Never mixes currencies** | profiles, reports, insights and summaries are per currency |
| 📏 **Evaluated** | a versioned eval set of real messages in four languages gates `make ci` at 100 % offline; `agent_eval --llm --runs 3` scores a live model |

---

## 🔐 Security

- **Sessions:** short-lived access token in memory; refresh token in an `HttpOnly; Secure; SameSite=Strict` cookie,
  trusted only with a double-submit `X-CSRF-Token` header and an allowed `Origin`. Refresh tokens rotate, and reusing an
  old one revokes the session. The JSON body does not carry the refresh token (`AUTH_REFRESH_IN_BODY=true` brings it
  back for clients without cookies). The web app and the API must share a site (same origin or `AUTH_COOKIE_DOMAIN`).
- **Password guessing:** per-IP throttles plus a progressive lock per typed address that never reveals whether an
  account exists.
- **Second factor & e-mail:** TOTP two-step sign-in (required for admin staff) and e-mail verification are implemented
  in the API; the web app does not have screens for them yet.
- **Keys & headers:** JWT keys rotate without signing anyone out (`JWT_SIGNING_KEYS` + `JWT_ACTIVE_KID`); CSP,
  `Permissions-Policy` and `Cache-Control: no-store` on API answers; containers run as a non-root user.
- **Admin** lives at `ADMIN_URL_PATH` (default `lm-admin/`); set `TRUSTED_PROXY_COUNT` to the number of proxies.
- **Errors** keep a stable `code`; `message` is localised (see [Languages](#-languages)).

Agent-specific safeguards (staged writes, ownership checks, prompt-injection hygiene, PII stripping, cost caps) are listed above.

---

## ⚙️ Operations

| What | How |
|---|---|
| Health | `/api/health/live/` (process), `/api/health/ready/` (database, cache, broker) |
| Metrics | `/api/metrics/` with `Authorization: Bearer $METRICS_TOKEN` (internal network only; nginx hides it) |
| Database backup now | `docker compose exec api python manage.py db_backup` (`--list`, `--prune N`) |
| Prove a backup restores | `docker compose exec api python manage.py db_restore_drill` (scratch database, row counts compared) |
| Web Push key pair | `docker compose exec api python manage.py webpush_keys` |
| Integrations | `docker compose exec api python manage.py check_integrations --ping` |
| Load test (never prod) | `make loadtest HOST=http://localhost:8080 USERS=30 DURATION=3m` (exits 1 when a p95 target is missed) |

Celery runs three queues (`default`, `agent`, `maintenance`); tasks are at-least-once and safe to repeat. Old
audit and agent rows are deleted daily after their retention window (`*_RETENTION_DAYS`).

---

## 🔌 Integrations

Everything that needs a paid service is already wired and switches on from env values only
(`envs/backend.env.example` → `envs/backend.env`, loaded by docker-compose):

| Feature | Without config | Set |
|---|---|---|
| Agent LLM | rules + lexical embeddings | `OPENAI_API_KEY` (`OPENAI_BASE_URL` for gateways) |
| Reminder e-mail / push | in-app reminders | `NOTIFY_EMAIL_ENABLED` + `EMAIL_*`, `NOTIFY_WEBHOOK_URL` + `NOTIFY_WEBHOOK_SECRET` |
| Cloud backups | local folder | `BACKUP_STORAGE_BACKEND` / `BACKUP_STORAGE_OPTIONS` (S3-compatible) + `BACKUP_ENCRYPTION_KEY` |
| FX rates | admin-entered rates | `FX_RATES_URL` (+ `FX_RATES_JSON_PATH`) |
| Password reset e-mail | request accepted, nothing sent | `NOTIFY_EMAIL_ENABLED` + `EMAIL_*`, `FRONTEND_URL` |
| Biometric unlock (WebAuthn) | works on localhost | `WEBAUTHN_RP_ID`, `WEBAUTHN_ORIGINS` |
| Subscriptions (Plus) | every feature free | `BILLING_ENABLED`, `BILLING_PROVIDER` (generic / stripe), `BILLING_WEBHOOK_SECRET`, `BILLING_CHECKOUT_URL`, `PLUS_FEATURES` |
| Plus self-service | no portal / cancel buttons | `BILLING_PORTAL_URL`, `BILLING_API_KEY` (Stripe, in-app "cancel at period end"), `BILLING_GRACE_DAYS` |
| Browser notifications (Web Push) | in-app / e-mail / webhook reminders | `WEBPUSH_VAPID_PRIVATE_KEY` (`manage.py webpush_keys`), `WEBPUSH_VAPID_SUBJECT` |
| Error tracking | errors in logs only | `SENTRY_DSN` (any Sentry-compatible service) |
| Metrics (Prometheus) | `/api/metrics/` is 404 | `METRICS_ENABLED`, `METRICS_TOKEN` |
| Failed-job alerts | logs / Sentry only | `OPS_ALERT_WEBHOOK_URL` |
| Whole-database backups | none scheduled | `DB_BACKUP_ENABLED`, `DB_BACKUP_KEEP` (+ the cloud backup storage and key above) |
| Required e-mail verification | e-mails go to the address on file | `EMAIL_VERIFICATION_REQUIRED` (needs e-mail delivery) |

```bash
docker compose --env-file envs/backend.env up -d --build
docker compose exec api python manage.py check_integrations --ping
```

Every variable, with its default and a comment, is in
`envs/backend.env.example`; `check_integrations` exits 1 on a misconfiguration (use it as a deploy gate).

---

## 🐳 Docker

```bash
cp envs/backend.env.example envs/backend.env   # then set DJANGO_SECRET_KEY (50+ random characters):
python -c "import secrets; print(secrets.token_urlsafe(64))"
docker compose --env-file envs/backend.env up -d --build
# app via nginx: http://localhost:8080  (HTTP_PORT=8090 in the env file picks another host port)
```

The backend refuses to start in prod without a strong `DJANGO_SECRET_KEY`; there is no default.

The containers run as an unprivileged user (UID 10001). **Upgrading from an older image:** volumes created by the
root-run image (the backups volume) are owned by root; the API stops and prints the fix, which is:

```bash
docker compose run --rm --user 0 --entrypoint chown api -R 10001:10001 /app/var/backups
```

---

## 🧪 Tests

```bash
make test      # backend: pytest, SQLite in-memory, no network / no API key needed
make test-pg   # the same suite on PostgreSQL 16 + pgvector in a throwaway container (incl. backup + restore drill)
make ci        # ruff + pip-audit + tests + offline agent eval + migrations check
```

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the same checks on every push and pull request,
plus a secret scan (gitleaks), the suite on PostgreSQL 16 + pgvector with a restore drill, and a Docker image build.

---

## 🗂️ Repository layout

```text
backend/          Django 6 API
  apps/           accounts · authn · ledger · budget · dues · assets · reports · imports
                  agent_ui (assistant graph, action registry, evals) · billing · settings_app · utils
  config/         settings per environment (local · test · stage · prod)
  loadtest/       Locust scenarios for `make loadtest`
web/              Next.js 15 app (the only client), messages in web/messages/{en,hy,ru}.json
docker/ envs/     images, nginx and the documented env example
.github/          CI workflow
```

---

## 🔗 Links

- 🐙 [GitHub: Iman-Sharei/ledgermind](https://github.com/Iman-Sharei/ledgermind)
- 🐛 [Issues](https://github.com/Iman-Sharei/ledgermind/issues)
- ⚖️ [Apache-2.0 license](LICENSE)

---

## ⚖️ License

[Apache-2.0](LICENSE)
