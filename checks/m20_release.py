"""Build the NAS source bundle and audit a locally signed IPA on macOS."""

import hashlib
import json
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from server import VERSION

REQUIRED = [f"M{i}" for i in range(12, 20)] + [
    "V97",
    "V98",
    "V99",
    "V100",
    "device",
    "monthly",
    "owner",
]


def gate(candidate, evidence):
    def accepted(row):
        return (
            row.get("candidate") == candidate
            and row.get("passed") is True
            and isinstance(row.get("proof"), str)
            and row["proof"].strip()
        )

    return [key for key in REQUIRED if not accepted(evidence.get(key, {}))]


def verify_proofs(candidate, evidence):
    """Sign-off records refer to separate local JSON proofs, never public user data."""
    from checks.m20_load import report, window
    from checks.m20_trial import summarize

    def rows(path):
        return [json.loads(line) for line in Path(path).read_text().splitlines()]

    def check(key):
        item = evidence[key]
        path = Path(item["proof"])
        if not path.is_file() or digest(path) != item.get("sha256"):
            return False
        proof = json.loads(path.read_text())
        if (
            proof["candidate"] != candidate
            or proof["check"] != key
            or proof["passed"] is not True
            or not proof["conclusion"].strip()
        ):
            return False
        if key == "V99":
            perf = report(rows(proof["load"]))
            logs = rows(proof["window"])
            stats = window(logs)
            return (
                perf["candidate"] == logs[0]["release"] == candidate
                and perf["mixed"] is True
                and all(perf[k]["passed"] for k in ("recommend", "search"))
                and stats["errors"] == 0
                and all(
                    len({s[k] for s in logs if s.get(k)}) >= 3
                    for k in ("fetch", "brief", "backup")
                )
            )
        if key == "V100":
            return summarize(rows(proof["daily"]), proof["improved"])["ready"]
        return True

    blocked = gate(candidate, evidence)
    for key in REQUIRED:
        if key in blocked:
            continue
        try:
            if check(key):
                continue
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            pass
        blocked.append(key)
    return [k for k in REQUIRED if k in blocked]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package():
    base = Path(".build/ipa")
    ipa = base / f"Shiqu-{VERSION}-b37-signed.ipa"
    nas = base / f"Shiqu-{VERSION}-nas.zip"
    with TemporaryDirectory() as folder:
        with ZipFile(ipa) as z:
            z.extractall(folder)
        app = Path(folder) / "Payload/Shiqu.app"
        (app / "Shiqu").chmod(0o755)
        subprocess.run(
            ["codesign", "--verify", "--deep", "--strict", str(app)], check=True
        )
        info = plistlib.loads((app / "Info.plist").read_bytes())
        profile = plistlib.loads(
            subprocess.check_output(
                ["security", "cms", "-D", "-i", str(app / "embedded.mobileprovision")]
            )
        )
        expires = profile["ExpirationDate"].replace(tzinfo=timezone.utc)
        if (
            info["CFBundleShortVersionString"] != VERSION
            or info["CFBundleVersion"] != "37"
            or info["CFBundleIdentifier"] != "local.shiyue.Shiqu"
            or not profile["Entitlements"]["application-identifier"].endswith(
                ".local.shiyue.Shiqu"
            )
        ):
            raise ValueError("Wrong candidate")
    paths = [
        "Dockerfile",
        "docker-compose.yml",
        ".dockerignore",
        "docs/BACKUP-RESTORE.md",
        "checks/__init__.py",
        "checks/m20_load.py",
        "checks/m20_watch.py",
    ]
    paths += subprocess.check_output(
        ["git", "ls-files", "server", "catalog"], text=True
    ).splitlines()
    with ZipFile(nas, "w", ZIP_DEFLATED) as z:
        for path in sorted(paths):
            z.writestr(
                ZipInfo(path), Path(path).read_bytes(), compress_type=ZIP_DEFLATED
            )
    hashes = {p.name: digest(p) for p in (ipa, nas)}
    candidate = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    blocked = verify_proofs(
        candidate,
        json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else {},
    )
    if expires <= datetime.now(timezone.utc):
        blocked.append("expired")
    return dict(
        candidate=candidate,
        sha256=hashes,
        profile_expires=expires.isoformat(),
        blocked=blocked,
    )


if __name__ == "__main__":
    print(json.dumps(package(), indent=2))
