"""One disposable account on an empty M2 volume. Never reset an existing account."""
import json
import os
import platform
import secrets
import socket
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from server.auth import initialize

root = Path(os.environ["SHIQU_DATA_DIR"])
state = root / "m2.session"
host = socket.gethostname()
headers = {}


def api(path, data=None, method=None):
    request = Request("http://127.0.0.1:8765/" + path,
                      None if data is None else json.dumps(data).encode(),
                      {"Content-Type": "application/json", **headers}, method=method)
    with urlopen(request, timeout=90) as response:
        return json.load(response)


def verify():
    for _ in range(60):
        try:
            health = api("healthz")
            break
        except URLError:
            time.sleep(1)
    else:
        raise RuntimeError("server unavailable")
    print("M2", host, platform.system(), platform.python_version(), health)
    assert health == dict(ok=True, version="0.2.0", arch="aarch64")
    try:
        api("v1/posts")
        raise AssertionError("guest access")
    except HTTPError as exc:
        assert exc.code == 401
        print("M2 guest", exc.code)
    if not state.exists():
        password = secrets.token_urlsafe(32)
        initialize(root, "m2check", password)
        token = api("v1/login", dict(name="m2check", password=password, device="Z2S M2"))["token"]
        with state.open("x") as file:
            json.dump(dict(token=token), file)
        print("M2 login OK")
    saved = json.loads(state.read_text())
    headers["Authorization"] = "Bearer " + saved["token"]
    sessions = api("v1/sessions")
    current = next(s["id"] for s in sessions if s["current"])
    if "host" not in saved:
        for _ in range(40):
            src = api("v1/sources")[0]
            if src.get("last_attempt"):
                break
            time.sleep(1)
        print("M2 initial", src)
        for i in range(2):
            added = api("v1/refresh", {})
            print("M2 refresh", i+1, "HTTP 200 inserted", added)
        assert added == 0
    posts = api("v1/posts")["items"]
    assert len(posts) >= 3
    item = api("v1/posts/" + str(saved.get("id", posts[0]["id"])))
    assert item["body"] and item["source"] == "NASA"
    sources = [[s["id"], s["name"], s["url"], s["enabled"]] for s in api("v1/sources")]
    snapshot = dict(session=current, sources=sources, **{k:item[k] for k in ("id","title","link")})
    print("M2 posts", len(posts), snapshot)
    if "host" not in saved:
        state.write_text(json.dumps(dict(**saved, **snapshot, host=host)))
        print("M2 baseline PASS")
    elif saved["host"] != host:
        assert all(saved[k] == v for k, v in snapshot.items())
        api("v1/sessions/current", method="DELETE")
        (root / "m2.done").touch()
        state.unlink()
        print("M2 rebuild PASS", saved["host"], host, "test session revoked")


if __name__ == "__main__":
    os.umask(0o077)
    verify()
