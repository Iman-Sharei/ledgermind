# LedgerMind

Personal accounting with **AI-assisted** insights — smart ledgers for Armenia & Europe (AMD · EUR · USD · RUB).

## Stack

| Layer | Tech |
|-------|------|
| API | Django 6 + DRF (APIView + services) |
| Web | Next.js 15 + next-intl (en / hy / ru) |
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

## Docker

```bash
docker compose up --build
# app via nginx: http://localhost:8080
```

## Currencies

AMD · EUR · USD · RUB (per account). Same-currency transfers only.

## Agent

`GET /api/agent/strip/` — UI seam for AI suggestions (LLM wiring in progress).

## aieng (AI-eng knowledge RAG)

Uses the standalone tool at `~/Desktop/aieng` (shared curricula index). Wire this repo with:

```bash
make aieng-setup      # once, if tool venv missing
make aieng-install    # .cursor/rules/aieng.mdc + skills
make aieng-query Q='hybrid RAG architecture for agents'
# or: ./bin/aieng query '...' --json
```
