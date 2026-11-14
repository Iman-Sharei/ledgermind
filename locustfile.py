"""Basic Locust smoke for LedgerMind API — run against a running stack."""

from locust import HttpUser, between, task


class LedgerMindUser(HttpUser):
    wait_time = between(0.5, 2)

    def on_start(self):
        email = f"load{self.environment.runner.user_count}@ledgermind.app"
        res = self.client.post(
            "/api/auth/register/",
            json={"email": email, "password": "password123"},
        )
        if res.status_code >= 400:
            res = self.client.post(
                "/api/auth/login/",
                json={"email": email, "password": "password123"},
            )
        self.token = res.json().get("access", "")

    @task(3)
    def health(self):
        self.client.get("/api/health/")

    @task(5)
    def home(self):
        self.client.get("/api/ledger/home/", headers={"Authorization": f"Bearer {self.token}"})
