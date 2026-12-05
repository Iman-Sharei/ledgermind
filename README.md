# LedgerMind

Personal accounting with **AI-assisted** insights — smart ledgers for Armenia & Europe (AMD · EUR · USD · RUB).

## Stack

| Layer | Tech |
|-------|------|
| API | Django 6 + DRF (APIView + services) |
| Web (the only client) | Next.js 15 + next-intl (en / hy / ru) |
| Data | Postgres 16 + Redis + Celery |
| Edge | nginx |

## Quick start (local API)

```bash
cd backend
# use a venv with deps from requirements-local.txt
export DJANGO_ENV=local
python manage.py migrate
python manage.py runserver 8000
```

```bash
cd web
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000/api npm run dev
```

## Production integrations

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

See `docs/adr/0003-integration-pipelines.md`. Every variable, with its default and a comment, is in
`envs/backend.env.example`; `check_integrations` exits 1 on a misconfiguration (use it as a deploy gate).

## Docker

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

## Security

- Sign-in: per-address progressive lock + per-IP throttles; optional two-step sign-in (TOTP, required for admin
  staff); e-mail verification; refresh token in an HttpOnly cookie with a double-submit `X-CSRF-Token` header.
  `AUTH_REFRESH_IN_BODY=true` keeps the old body token until the web client uses the cookie.
- JWT keys rotate without signing anyone out: `JWT_SIGNING_KEYS` (`{"kid": "secret"}`) + `JWT_ACTIVE_KID`.
- Admin lives at `ADMIN_URL_PATH` (default `lm-admin/`); set `TRUSTED_PROXY_COUNT` to the number of proxies.
- Errors keep a stable `code`; `message` is in the user's language (fa / hy / ru, else English).

See `docs/adr/0004-security-hardening.md`.

## Operations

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
audit and agent rows are deleted daily after their retention window (`*_RETENTION_DAYS`). See
`docs/adr/0005-agent-operations.md` and `docs/adr/0006-operations.md`.

## Currencies

AMD · EUR · USD · GBP · RUB (per account). Cross-currency transfers use the amount received, the user's rate or a
recent stored FX rate; reports, budgets and assets are per currency.

## Tests

```bash
make test      # backend: pytest, SQLite in-memory, no network / no API key needed
make test-pg   # the same suite on PostgreSQL 16 + pgvector in a throwaway container (incl. backup + restore drill)
make ci        # lint + dependency audit + tests + offline agent eval, as in .github/workflows/ci.yml
```

## Agent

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
| `POST /api/agent/suggestions/{id}/confirm/` | Apply selected actions atomically (`action_indexes`, `overrides`) |
| `POST /api/agent/suggestions/{id}/feedback/` | Accept / dismiss (dismiss snoozes an insight) |
| `POST /api/agent/suggestions/{id}/undo/` | Undo a confirmed suggestion (once, within `AGENT_UNDO_WINDOW_HOURS`) |

Nothing the agent proposes is written until the user confirms it (including the transactions it drafts); there is no SMS ingestion. Set `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` to trace agent runs. Daily token / cost caps
(`AGENT_DAILY_*_CAP*`) and a circuit breaker fall back to the rules; `make eval` runs the offline eval (100 % gate). See `docs/adr/0002-agent-architecture.md`.

## folio (AI / MLOps curricula RAG)

Uses the standalone tool at `~/Desktop/folio` with shared index `~/.folio`. Wire this repo with:

```bash
make folio-setup         # once, if tool venv missing
make folio-install       # .cursor/rules/folio.mdc + skills
make folio-bootstrap     # install/refresh shared index
make folio-query Q='hybrid RAG architecture for agents'
# or: ./bin/folio query '...' --json
```
