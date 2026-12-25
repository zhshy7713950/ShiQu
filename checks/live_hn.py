"""Run an opt-in, real Hacker News Algolia API two-round check with a disposable account."""

import secrets
import sys
from datetime import datetime, timezone
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.auth import initialize
from server.extract import canonicalize_url
from server.net import safe_fetch
from server.storage import database

HN_FRONT = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=30"


def verify(ip=None):
    overrides = {"hn.algolia.com": ip} if ip else None
    with TemporaryDirectory() as directory:
        app = create_app(
            directory,
            fetch=lambda url, headers=None: safe_fetch(
                url, headers=headers, timeout=12.0, ip_overrides=overrides
            ),
        )
        password = secrets.token_urlsafe(24)
        initialize(directory, "temporary", password)
        with database(directory) as db:
            db.execute("DELETE FROM sources")
            db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, enabled, next_due)
                VALUES('Hacker News', ?, ?, '社区', 1800, 0, 1, 0)""",
                (HN_FRONT, canonicalize_url(HN_FRONT)),
            )
        with TestClient(app) as client:
            login = client.post(
                "/v1/login",
                json=dict(name="temporary", password=password, device="Mac"),
            )
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            source_id = client.get("/v1/sources").json()[0]["id"]
            for idx in range(2):
                resp = client.post(f"/v1/sources/{source_id}/refresh")
                resp.raise_for_status()
                added = resp.json()["added"]
                print(
                    datetime.now().astimezone().isoformat(),
                    f"round={idx + 1}",
                    "HTTP",
                    resp.status_code,
                    "added",
                    added,
                )
                if idx == 0:
                    assert added > 0, "Expected items on round 1"
                else:
                    assert added == 0, f"Expected 0 duplicates on round 2, got {added}"

            all_items = []
            cursor = None
            while True:
                page = client.get("/v1/posts", params={"mode": "latest", **({"cursor": cursor} if cursor else {})}).json()
                all_items.extend(page["items"])
                cursor = page["next"]
                if not cursor:
                    break
            articles = [p for p in all_items if p["post_kind"] == "article"]
            discussions = [p for p in all_items if p["post_kind"] == "discussion"]
            print(f"Total={len(all_items)} articles={len(articles)} discussions={len(discussions)}")
            assert articles, "Expected at least one external-link article from HN front page"
            for label, sample in [("ARTICLE", articles[0]), ("DISCUSSION", discussions[0] if discussions else None)]:
                if sample is None:
                    print(f"{label}: none on current front_page snapshot")
                    continue
                detail = client.get(f"/v1/posts/{sample['id']}").json()
                assert detail["discussion_url"] and "news.ycombinator.com/item?id=" in detail["discussion_url"]
                print(
                    label,
                    detail["title"],
                    "author=" + detail["author"],
                    "published=" + str(datetime.fromtimestamp(detail["published"], timezone.utc)),
                    "replies=" + str(detail["reply_count"]),
                    "link=" + str(detail["link"]),
                    "discussion=" + str(detail["discussion_url"]),
                )


if __name__ == "__main__":
    verify(*sys.argv[1:])
