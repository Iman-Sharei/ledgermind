.PHONY: migrate test api web compose aieng-setup aieng-install aieng-build aieng-query aieng-status

migrate:
	cd backend && DJANGO_ENV=local python manage.py migrate

test:
	cd backend && DJANGO_ENV=test python -m pytest apps/authn/tests apps/ledger/tests -q

api:
	cd backend && DJANGO_ENV=local python manage.py runserver 0.0.0.0:8000

web:
	cd web && NEXT_PUBLIC_API_URL=http://localhost:8000/api npm run dev

compose:
	docker compose up --build

# Standalone tool: ~/Desktop/aieng
AIENG_TOOL ?= $(HOME)/Desktop/aieng

aieng-setup:
	cd "$(AIENG_TOOL)" && python3.12 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -e .

aieng-install:
	"$(AIENG_TOOL)/.venv/bin/aieng" install --project --platform cursor --dir .
	"$(AIENG_TOOL)/.venv/bin/aieng" install --project --platform agents --dir .

aieng-build:
	"$(AIENG_TOOL)/.venv/bin/aieng" build

aieng-query:
	./bin/aieng query "$(Q)"

aieng-status:
	./bin/aieng status
