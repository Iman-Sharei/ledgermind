"""
Load test for the API with p95 targets (ADR 0006). Run against a running stack (compose or stage), never prod:

    make loadtest HOST=http://localhost:8080 USERS=30 SPAWN=1 DURATION=3m

Each simulated user signs up once (or logs in), records a few transactions, then does what the web app does
most: home, lists, month report, budgets, insights strip, and an occasional assistant question (offline engine
unless the target has OPENAI_API_KEY). The run exits 1 when any endpoint's p95 is over its target or more
than 1% of requests failed, so it can gate a release.

Sign-up / login are throttled per IP (THROTTLE_AUTH_RATE, 20/min by default): keep the spawn rate low
(≤ 0.3/s) or raise the rate on the stage target for the test.
"""

from __future__ import annotations

import os
import random
import time
import uuid
from datetime import date

from locust import HttpUser, between, events, task

# p95 targets in milliseconds, by request name (the `name=` below). Anything not listed: DEFAULT_P95_MS.
P95_TARGET_MS = {
    "GET /api/health/live/": 50,
    "GET /api/ledger/home/": 300,
    "GET /api/ledger/transactions/": 300,
    "POST /api/ledger/transactions/": 300,
    "GET /api/ledger/accounts/": 200,
    "GET /api/reports/month/": 500,
    "GET /api/budget/month/": 300,
    "GET /api/dues/cheques/": 300,
    "GET /api/agent/strip/": 800,
    "POST /api/agent/ask/": 2500,
    # One password hash is ~1 s on purpose (Django's PBKDF2 work factor slows guessing); it happens once per
    # session, so sign-in gets its own budget instead of a weaker hash.
    "POST /api/auth/register/": 2500,
    "POST /api/auth/login/": 2500,
}
DEFAULT_P95_MS = int(os.getenv("LOADTEST_DEFAULT_P95_MS", "500"))
MAX_FAIL_RATIO = float(os.getenv("LOADTEST_MAX_FAIL_RATIO", "0.01"))
PASSWORD = f"Lt-{uuid.uuid4().hex}!"  # random per run: the accounts are throwaway (unique e-mail each)


class LedgerMindUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        self.email = f"load-{uuid.uuid4().hex[:12]}@loadtest.invalid"
        token = self._auth("/api/auth/register/") or self._auth("/api/auth/login/")
        self.client.headers["Authorization"] = f"Bearer {token}"
        accounts = self.client.get("/api/ledger/accounts/", name="GET /api/ledger/accounts/").json()
        rows = accounts.get("results", accounts) if isinstance(accounts, dict) else accounts
        if rows:
            self.account_id = rows[0]["id"]
        else:
            res = self.client.post("/api/ledger/accounts/", json={"name": "Cash", "kind": "other", "currency": "AMD", "initial_balance": "100000000"}, name="POST /api/ledger/accounts/")
            self.account_id = res.json()["id"]
        for _ in range(5):
            self.add_expense()

    def _auth(self, path: str) -> str | None:
        for _ in range(5):
            res = self.client.post(path, json={"email": self.email, "password": PASSWORD}, name=f"POST {path}")
            if res.status_code == 429:  # per-IP auth throttle: wait it out instead of failing the run
                time.sleep(float(res.headers.get("Retry-After", "5")))
                continue
            if res.ok:
                return res.json().get("access")
            return None
        return None

    @task(2)
    def live(self):
        self.client.get("/api/health/live/", name="GET /api/health/live/")

    @task(10)
    def home(self):
        self.client.get("/api/ledger/home/", name="GET /api/ledger/home/")

    @task(6)
    def transactions(self):
        self.client.get("/api/ledger/transactions/", name="GET /api/ledger/transactions/")

    @task(3)
    def add_expense(self):
        self.client.post(
            "/api/ledger/transactions/",
            json={
                "type": "expense",
                "amount": str(random.randint(500, 20000)),  # noqa: S311 - load data, not security
                "account_id": self.account_id,
                "occurred_on": date.today().isoformat(),
                "title": random.choice(["SAS supermarket", "Yandex taxi", "Coffee", "Pharmacy"]),  # noqa: S311
            },
            name="POST /api/ledger/transactions/",
        )

    @task(3)
    def month_report(self):
        today = date.today()
        self.client.get(f"/api/reports/month/?year={today.year}&month={today.month}", name="GET /api/reports/month/")

    @task(2)
    def budgets(self):
        today = date.today()
        self.client.get(f"/api/budget/month/?year={today.year}&month={today.month}", name="GET /api/budget/month/")

    @task(2)
    def cheques(self):
        self.client.get("/api/dues/cheques/", name="GET /api/dues/cheques/")

    @task(4)
    def strip(self):
        self.client.get("/api/agent/strip/", name="GET /api/agent/strip/")

    @task(1)
    def ask(self):
        self.client.post("/api/agent/ask/", json={"message": "how much did I spend this month?"}, name="POST /api/agent/ask/")


@events.quitting.add_listener
def _gate(environment, **kwargs):
    """Fail the run (exit 1) on a p95 over target or too many errors."""
    stats = environment.stats
    over = []
    for entry in stats.entries.values():
        if not entry.num_requests:
            continue
        target = P95_TARGET_MS.get(entry.name, DEFAULT_P95_MS)
        p95 = entry.get_response_time_percentile(0.95)
        if p95 > target:
            over.append(f"{entry.name}: p95 {p95:.0f}ms > {target}ms")
    fail_ratio = stats.total.fail_ratio
    if over or fail_ratio > MAX_FAIL_RATIO:
        for line in over:
            print(f"[p95] {line}")
        if fail_ratio > MAX_FAIL_RATIO:
            print(f"[errors] fail ratio {fail_ratio:.2%} > {MAX_FAIL_RATIO:.0%}")
        environment.process_exit_code = 1
    else:
        print("[p95] all endpoints within target")
