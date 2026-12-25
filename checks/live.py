"""Run an opt-in, real NASA integration check with a disposable account."""

import secrets
import sys
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.source import download


def verify(ip=None):
    with TemporaryDirectory() as directory:
        app = create_app(directory, fetch=lambda: download(ip))
        password = secrets.token_urlsafe(24)
        initialize(directory, "temporary", password)
        with TestClient(app) as client:
            login = client.post(
                "/v1/login",
                json=dict(name="temporary", password=password, device="Mac"),
            )
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            assert not client.get("/v1/posts").json()["items"]
            for _ in range(2):
                response = client.post("/v1/refresh")
                print(
                    datetime.now().astimezone().isoformat(),
                    "HTTP",
                    response.status_code,
                    "inserted",
                    response.json(),
                )
                response.raise_for_status()
            items = client.get("/v1/posts").json()["items"]
            assert len(items) >= 3
            for post in items[:3]:
                story = client.get(f"/v1/posts/{post['id']}").json()
                assert (
                    story["body"]
                    and story["source"] == "NASA"
                    and story["link"] == post["link"]
                )
                print(
                    story["title"],
                    datetime.fromtimestamp(story["published"], timezone.utc),
                    story["link"],
                )


if __name__ == "__main__":
    verify(*sys.argv[1:])
