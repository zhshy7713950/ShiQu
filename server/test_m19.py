import csv
import io
import json
import zipfile
from unittest import TestCase
from server import test_m18
from server.storage import database


class Portable(TestCase):
    def setUp(self):
        f = self.f = test_m18.Collections()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.permit()
        f.state(f.a, saved=True)
        f.nasa.update(export=True)
        f.start()

    def package(self, fmt, **scope):
        response = self.f.a.post("/v1/exports", json={"format": fmt, **scope})
        response.raise_for_status()
        return zipfile.ZipFile(io.BytesIO(response.content))

    def test_markdown(self):
        z = self.package("markdown", ids=[1])
        md = z.read("1.md").decode()
        self.assertIn("深海星云实验记录", md)
        self.assertEqual(z.read(md.split("](")[-1].split(")")[0]), self.f.image)

    def test_formats(self):
        f = self.f
        f.permit(2)
        title = '中文,"标题"\n第二行'
        with database(f.root) as db:
            db.execute(
                "UPDATE posts SET title=?,body=?,link=? WHERE id=2",
                (title, "长文" * 4000, "https://example.org/a?id=42&token=secret"),
            )
        f.state(f.a, 2, saved=True)
        f.state(f.a, 3, saved=True)
        for fmt in ("zip", "html", "csv", "json", "pdf"):
            z = self.package(fmt)
            manifest = json.loads(z.read("manifest.json"))
            self.assertEqual([r["id"] for r in manifest["skipped"]], [3])
            self.assertEqual(len(manifest["items"]), 2)
            self.assertNotIn(b"secret", b"".join(z.read(k) for k in z.namelist()))
            if fmt == "csv":
                self.assertEqual(
                    list(csv.reader(io.StringIO(z.read("index.csv").decode())))[2][0],
                    title,
                )
            if fmt == "html":
                self.assertIn(b'<img src="assets/', z.read("1.html"))
            if fmt == "json":
                self.assertEqual(json.loads(z.read("2.json"))["title"], title)
            if fmt == "json":
                self.assertEqual(
                    json.loads(z.read("2.json"))["link"], "https://example.org/a?id=42"
                )
            if fmt == "pdf":
                self.assertTrue(z.read("1.pdf").startswith(b"%PDF"))
                self.assertGreater(z.read("2.pdf").count(b"/Type /Page"), 3)

    def test_increment(self):
        from server.vault import backup

        root = self.f.data / "points"
        first = backup(self.f.data, root)
        self.assertEqual(first["counts"]["snapshots"], 1)
        self.assertEqual(len(first["files"]), 4)
        second = backup(self.f.data, root)
        self.assertEqual(second["new_bytes"], 0)
        self.assertEqual(first["files"], second["files"])

    def test_restore(self):
        from server.vault import backup, restore

        f = self.f
        root = f.data / "points"
        point = backup(f.data, root)
        path = root / (point["id"] + ".json")
        target = f.data / "isolated"
        restore(path, target, f.app.state.scheduler.catalog)
        self.assertEqual(
            next((target / "archives/assets").iterdir()).read_bytes(), f.image
        )
        with self.assertRaises(ValueError):
            restore(path, target, f.app.state.scheduler.catalog)
        z = f.data / "portable.zip"
        z.write_bytes(f.a.post("/v1/exports", json={"format": "zip"}).content)
        restore(z, f.data / "read", f.app.state.scheduler.catalog)
        self.assertIn("深海星云", next((f.data / "read").glob("*.md")).read_text())
        f.nasa.update(archive=False, export=False)
        f.start()
        restore(path, f.data / "redacted", f.app.state.scheduler.catalog)
        self.assertFalse(list((f.data / "redacted/archives/assets").glob("*")))
        with self.assertRaisesRegex(ValueError, "撤权"):
            restore(z, f.data / "denied", f.app.state.scheduler.catalog)
        self.assertFalse((f.data / "denied").exists())
        (root / "blocks" / point["files"]["reader.sqlite"]["blocks"][0]).unlink()
        with self.assertRaises(ValueError):
            restore(path, f.data / "missing", f.app.state.scheduler.catalog)
        self.assertFalse((f.data / "missing").exists())

    def test_backup_api(self):
        a = self.f.a
        response = a.post("/v1/backups")
        response.raise_for_status()
        point = a.get("/v1/backups").json()["points"][0]
        path = "/v1/backups/" + point["id"]
        a.post(path + "/verify").raise_for_status()
        result = a.post(path + "/restore").json()
        self.assertTrue((self.f.data / result["directory"] / "reader.sqlite").exists())
        self.assertEqual(a.get("/v1/saves").json()["total"], 1)

    def test_legacy(self):
        from server import maintenance, vault

        f = self.f
        old = f.data / "legacy.tar.gz"
        with self.assertRaisesRegex(ValueError, "旧包"):
            maintenance.backup_library(f.data, old)
        self.assertFalse(old.exists())
        f.nasa.update(archive=False)
        f.start()
        maintenance.backup_library(f.data, old, version="1.0.2")
        result = vault.restore(old, f.data / "old", f.app.state.scheduler.catalog)
        self.assertEqual(result["counts"]["saves"], 1)

    def test_volume_retry(self):
        from server.backups import Backups
        from fastapi import HTTPException

        f = self.f
        root = f.data / "mount"
        root.mkdir()
        manager = Backups(f.app.state.archive, str(root), "backup-test")
        with self.assertRaises(HTTPException):
            manager.execute("daily")
        self.assertEqual(list(root.iterdir()), [])
        (root / ".shiqu-volume").write_text("backup-test")
        manager.execute("daily")
        manager.execute("daily")
        self.assertEqual([r["ok"] for r in manager.status()["records"]], [True, False])
        self.assertEqual(len(manager.status()["points"]), 1)

    def test_corrupt_and_future(self):
        from server import vault
        from hashlib import sha256

        f = self.f
        root = f.data / "repository"
        m = vault.backup(f.data, root)
        path = root / (m.pop("id") + ".json")
        block = root / "blocks" / m["files"]["reader.sqlite"]["blocks"][0]
        block.write_bytes(b"x" * block.stat().st_size)
        dest = f.data / "damaged"
        with self.assertRaisesRegex(ValueError, "块校验"):
            vault.restore(path, dest, f.app.state.scheduler.catalog)
        self.assertFalse(dest.exists())
        raw = json.dumps(dict(m, schema=4)).encode()
        path = root / (sha256(raw).hexdigest() + ".json")
        path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "版本"):
            vault.restore(path, dest, f.app.state.scheduler.catalog)
        self.assertFalse(dest.exists())

    def test_scopes(self):
        f = self.f
        folder = f.a.post("/v1/folders", json={"name": "空间"}).json()["id"]
        f.state(f.a, 1, folder_id=folder)
        f.state(f.a, 2, saved=True)
        for fmt in ("zip", "markdown", "html", "csv", "pdf", "json"):
            for scope in (dict(ids=[1]), dict(folder_id=folder), dict(ids=[1, 2]), {}):
                z = self.package(fmt, **scope)
                manifest = json.loads(z.read("manifest.json"))
                self.assertEqual([item["id"] for item in manifest["items"]], [1])
                self.assertEqual(
                    len(manifest["skipped"]),
                    int(not scope or 2 in scope.get("ids", [])),
                )

    def test_interrupted_publish(self):
        import errno
        from unittest.mock import patch
        import os
        from server import vault

        root = self.f.data / "failures"
        rename = os.replace
        for error in (OSError(errno.ENOSPC, "no space"), InterruptedError()):

            def fail_manifest(src, dst, **kwargs):
                if str(dst).endswith(".json"):
                    raise error
                return rename(src, dst, **kwargs)

            with patch("os.replace", side_effect=fail_manifest), self.assertRaises(
                OSError
            ):
                vault.backup(self.f.data, root)
            self.assertFalse(list(root.glob("*.json")))
        point = vault.backup(self.f.data, root)
        vault.restore(
            root / (point["id"] + ".json"),
            self.f.data / "retry",
            self.f.app.state.scheduler.catalog,
        )
