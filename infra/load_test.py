"""Many students at once, on the sample data. Needs `python -m app.demo load` first.

uvx locust -f infra/load_test.py --headless -u 50 -r 25 -t 30s --host http://localhost:8080

Each student reads a page, waits 1 to 3 seconds and goes on. Only for your own computer.
"""

import os
import random
from urllib.parse import urlparse

import requests
from locust import HttpUser, between, events, task

LOGIN = {"email": "demo@example.com", "password": os.getenv("DEMO_PASSWORD", "ExamReady-Demo-2027")}
WORDS = ["integration testing", "boundary value analysis", "code review", "risk", "defect life cycle"]
token = ""


@events.test_start.add_listener
def local_only(environment, **_):
    if urlparse(environment.host).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("This test only runs against your own computer.")
    # One login for all, because the app allows only ten for one account in fifteen minutes.
    global token
    answer = requests.post(f"{environment.host}/api/v1/auth/login", json=LOGIN, timeout=30)
    answer.raise_for_status()
    token = answer.json()["access_token"]


class Student(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        self.client.headers["Authorization"] = f"Bearer {token}"
        courses = self.get("courses").json()["items"]
        self.course = next(c["id"] for c in courses if c["code"] == "SE-412")
        self.materials = [m["id"] for m in self.get("courses/{id}/materials").json()["items"]]

    def get(self, path, **more):
        real = path.replace("{id}", getattr(self, "course", ""))
        return self.client.get(f"/api/v1/{real}", name=path, **more)

    @task(5)
    def dashboard(self):
        for path in ("me", "courses", "me/today", "me/readiness", "me/cards"):
            self.get(path)

    @task(3)
    def read(self):
        page = f"/api/v1/materials/{random.choice(self.materials)}/pages/1"
        self.client.get(page, name="materials/{id}/pages/1")

    @task(2)
    def topics(self):
        self.get("courses/{id}/map")

    @task(2)
    def plan(self):
        self.get("courses/{id}/plan")

    @task(2)
    def progress(self):
        self.get("courses/{id}/readiness")
        self.get("courses/{id}/mastery")

    @task(1)
    def search(self):
        self.get("courses/{id}/search", params={"q": random.choice(WORDS)})
