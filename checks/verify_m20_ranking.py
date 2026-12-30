"""Compare complete authenticated feeds with the pre-V99 implementation."""

import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BASE = "63eeab78d84c5bfc6e634a73e1317b601ec13364"


def sample():
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.auth import initialize
    from server.storage import database
    from server.test_api import PASSWORD, login

    now = 1798423200
    rng = random.Random(99)
    with (
        TemporaryDirectory() as root,
        TestClient(create_app(root, now=lambda: now)) as c,
    ):
        initialize(root, "tester", PASSWORD)
        login(c)
        with database(root) as db:
            for i in range(1, 418):
                title = rng.choice(
                    ["Rust", "xRust2", "SQLite", "天宫", "SwiftUI", "《摄影》", "广告"]
                )
                published = now - rng.choice([0, 10, 259200, 259201, 500000])
                db.execute(
                    """INSERT INTO posts(id,title,topic,source,body,author,published,collected)
                    VALUES(?,?,?,?,?,'writer',?,?)""",
                    (
                        i,
                        title,
                        f"频道{i % 5}",
                        f"源{rng.randrange(13)}",
                        rng.choice(["Python", "火星", "Docker", "无"]),
                        published,
                        now,
                    ),
                )
                if i % 3 == 0:
                    db.execute(
                        """INSERT INTO post_scores(post_id,content_hash,tier,total_score,
                        tags_json,created_at,updated_at) VALUES(?,'test',?,?,?,1,1)""",
                        (
                            i,
                            rng.choice(["low", "priority", "demoted", "normal"]),
                            rng.randrange(100),
                            json.dumps([f"主题{i % 7}"]),
                        ),
                    )
            db.execute("""INSERT INTO event_clusters(id,title,created_at,updated_at)
                          VALUES(1,'新闻',1,1)""")
            db.executemany(
                "INSERT INTO event_cluster_members(cluster_id,post_id,added_at) VALUES(1,?,1)",
                [(i,) for i in range(1, 20)],
            )
        for i in range(2):
            c.post(
                "/v1/sources",
                json={"name": f"源{i}", "url": f"https://example.org/feed{i}"},
            ).raise_for_status()

        def feed():
            params = {"mode": "recommend"}
            result = []
            while True:
                page = c.get("/v1/posts", params=params).raise_for_status().json()
                result.append([(p["id"], p["recommendation"]) for p in page["items"]])
                if not page["next"]:
                    return result
                params["cursor"] = page["next"]

        results = {"cold": feed()}
        c.put("/v1/interests", json={"choice": "fresh"}).raise_for_status()
        for dim, name in (
            ("entity", "Python"),
            ("channel", "频道1"),
            ("source", "源3"),
        ):
            c.put(
                "/v1/interests/profile",
                json=dict(dimension=dim, name=name, strength=90),
            ).raise_for_status()
        for style in ("balanced", "focused", "explore", "custom"):
            c.put(
                "/v1/recommendations", json=dict(style=style, custom=[15, 20, 65])
            ).raise_for_status()
            results[style] = feed()
            for pid, _ in results[style][0]:
                c.post(f"/v1/recommendations/seen/{pid}").raise_for_status()
        for action in ("less", "block_source", "block_topic"):
            pid = list(results.values())[-1][0][0][0]
            c.post(
                "/v1/recommendations/feedback", json=dict(post_id=pid, action=action)
            ).raise_for_status()
            results[action] = feed()
        for action in ("pause", "resume", "disable"):
            c.put("/v1/interests/control", json={"action": action}).raise_for_status()
            results[action] = feed()
        return results


def snapshot(root, cursor=None):
    """Cross a process/version boundary and check a page beyond the first batch."""
    from fastapi.testclient import TestClient
    from server.app import create_app
    from server.auth import initialize
    from server.storage import database
    from server.test_api import PASSWORD, login

    now = 1798423200
    with TestClient(create_app(root, now=lambda: now)) as c:
        if not cursor:
            initialize(root, "tester", PASSWORD)
            with database(root) as db:
                db.executemany(
                    """INSERT INTO posts(id,title,topic,source,body,author,published,collected)
                    VALUES(?, 'SQLite', '技术', '来源', '内容', '作者', ?, ?)""",
                    ((pid, now - pid, now) for pid in range(1, 503)),
                )
        login(c)

        def page(token):
            params = {"mode": "recommend"}
            if token:
                params["cursor"] = token
            return c.get("/v1/posts", params=params).raise_for_status().json()

        if cursor:
            return page(cursor)
        for _ in range(25):
            cursor = page(cursor)["next"]
        expected = page(cursor)
        # A recomputation would exclude this row. A frozen snapshot retains it.
        pid = expected["items"][0]["id"]
        c.put(f"/v1/posts/{pid}/state", json={"read": True}).raise_for_status()
        frozen = page(cursor)
        if frozen["items"][0]["id"] != pid:
            raise AssertionError("Read changed frozen order")
        return cursor, frozen


def compare():
    import tarfile

    with TemporaryDirectory() as tmp:
        archive = Path(tmp) / "base.tar"
        subprocess.run(
            ["git", "archive", BASE, "server", "-o", str(archive)], check=True
        )
        with tarfile.open(archive) as files:
            files.extractall(tmp, filter="data")
        script = Path(tmp) / "verify.py"
        script.write_bytes(Path(__file__).read_bytes())
        baseline = json.loads(
            subprocess.check_output([sys.executable, str(script), "sample"], cwd=tmp)
        )

        def old_snapshot(root, *args):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, str(script), "snapshot", str(root), *args], cwd=tmp
                )
            )

        old_root = Path(tmp) / "from-old"
        token, expected = old_snapshot(old_root)
        if snapshot(old_root, token) != expected:
            raise AssertionError("New service failed to continue the old cursor")
        new_root = Path(tmp) / "from-new"
        token, expected = snapshot(new_root)
        if old_snapshot(new_root, token) != expected:
            raise AssertionError("Old service failed to continue the new cursor")
    current = json.loads(json.dumps(sample()))
    if baseline != current:
        raise AssertionError("Feed order, pagination or explanations changed")
    return {
        k: dict(
            pages=len(v),
            items=sum(map(len, v)),
            sha256=hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest(),
        )
        for k, v in current.items()
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["snapshot"]:
        print(json.dumps(snapshot(*sys.argv[2:])))
    else:
        print(
            json.dumps(sample() if sys.argv[1:] == ["sample"] else compare(), indent=2)
        )
