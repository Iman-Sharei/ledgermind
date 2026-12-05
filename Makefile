.PHONY: migrate test test-pg lint audit eval ci loadtest db-backup restore-drill api check-integrations constraints web compose folio-setup folio-install folio-bootstrap folio-update folio-query folio-status

# Prefer backend/.venv when it exists, so `make` works without activating it.
PYTHON ?= $(if $(wildcard backend/.venv/bin/python),.venv/bin/python,python)

migrate:
	cd backend && DJANGO_ENV=local $(PYTHON) manage.py migrate

test:
	cd backend && DJANGO_ENV=test $(PYTHON) -m pytest -q

# The same suite on PostgreSQL 16 + pgvector (what CI runs). Starts a throwaway container on port 55432.
# PG_BIN_DIR must hold pg_dump/pg_restore 16 (the backup restore drill test); Debian/Ubuntu: postgresql-client-16.
PG_TEST_PORT ?= 55432
PG_BIN_DIR ?= /usr/lib/postgresql/16/bin
test-pg:
	docker rm -f lm-pgtest >/dev/null 2>&1 || true  # a leftover (stopped) container would block the wait below
	docker run -d --rm --name lm-pgtest -e POSTGRES_DB=ledgermind -e POSTGRES_USER=ledgermind -e POSTGRES_PASSWORD=ledgermind \
	  -p $(PG_TEST_PORT):5432 pgvector/pgvector:pg16 >/dev/null
	until docker exec lm-pgtest pg_isready -h 127.0.0.1 -U ledgermind >/dev/null 2>&1; do sleep 1; done  # TCP: not the init-time server
	cd backend && POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=$(PG_TEST_PORT) PG_BIN_DIR=$(PG_BIN_DIR) \
	  $(PYTHON) -m pytest -q --ds=config.settings.test_pg; status=$$?; docker stop lm-pgtest >/dev/null; exit $$status

lint:
	cd backend && $(PYTHON) -m ruff check .

# Known vulnerabilities in what the Docker image installs.
audit:
	cd backend && $(PYTHON) -m pip_audit --strict -r requirements-production.txt

# Offline agent eval: 100% expected; a drop against evals/baseline.json fails.
eval:
	cd backend && DJANGO_ENV=local $(PYTHON) manage.py migrate --noinput -v0 && DJANGO_ENV=local $(PYTHON) manage.py agent_eval --min-score 1.0

# What .github/workflows/ci.yml runs (minus the secret scan and the image build).
ci: lint audit test eval
	cd backend && DJANGO_ENV=test $(PYTHON) manage.py makemigrations --check --dry-run

# Load test with p95 gates against a running stack (exit 1 when over target). Never point it at production.
HOST ?= http://localhost:8080
USERS ?= 20
SPAWN ?= 0.3
DURATION ?= 2m
loadtest:
	uvx --from locust locust -f backend/loadtest/locustfile.py --headless --host $(HOST) -u $(USERS) -r $(SPAWN) -t $(DURATION) --only-summary

# Database backup + restore drill inside the running compose stack (ADR 0006).
db-backup:
	docker compose exec api python manage.py db_backup

restore-drill:
	docker compose exec api python manage.py db_restore_drill

api:
	cd backend && DJANGO_ENV=local $(PYTHON) manage.py runserver 0.0.0.0:8000

# Which optional services (OpenAI, e-mail, webhook, backups, FX, broker) are configured, and do they answer?
# Inside Docker: docker compose exec api python manage.py check_integrations --ping
check-integrations:
	cd backend && DJANGO_ENV=local $(PYTHON) manage.py check_integrations --ping

# After upgrading packages and passing `make test`: re-pin the production tree Docker installs.
constraints:
	cd backend && $(PYTHON) scripts/freeze_constraints.py

web:
	cd web && NEXT_PUBLIC_API_URL=http://localhost:8000/api npm run dev

compose:
	docker compose up --build

# Standalone tool: ~/Desktop/folio — shared index ~/.folio
FOLIO_TOOL ?= $(HOME)/Desktop/folio

folio-setup:
	cd "$(FOLIO_TOOL)" && python3.12 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -e .

folio-install:
	folio install --project --platform cursor --dir .
	folio install --project --platform agents --dir .

folio-bootstrap:
	folio bootstrap

folio-update:
	folio update

folio-query:
	./bin/folio query "$(Q)"

folio-status:
	./bin/folio status
