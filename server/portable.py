"""User-initiated exports of explicitly licensed, verified NAS snapshots."""

import csv
import hashlib
import html
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, quote

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import VERSION, archives
from .archives import encode, sha, verified
from .extract import canonicalize_url
from .storage import database


class Export(BaseModel, extra="forbid"):
    format: Literal["markdown", "zip", "html", "json", "csv", "pdf"]
    ids: list[int] | None = Field(default=None, min_length=1)
    folder_id: int | None = None

    @property
    def complete(self):
        return self.format == "zip"

    @property
    def with_media(self):
        return self.format in ("markdown", "html", "json", "zip")


def public_link(url):
    try:
        parts = urlsplit(url or "")
        if (
            parts.scheme in ("http", "https")
            and parts.hostname
            and not parts.username
            and not parts.password
        ):
            query = urlencode(
                [
                    (k, v)
                    for k, v in parse_qsl(parts.query)
                    if k.lower()
                    in {"id", "p", "page", "article", "story", "v", "post", "item"}
                    and re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", v)
                ]
            )
            fragment = (
                parts.fragment
                if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", parts.fragment)
                else ""
            )
            return urlunsplit(
                (
                    parts.scheme,
                    parts.netloc,
                    quote(parts.path, safe="/%:@-._~"),
                    query,
                    fragment,
                )
            )
    except ValueError:
        pass
    return ""


def markdown(item):
    def escape(s):
        return re.sub(r"([\\`*_{}\[\]()#+!|>~])", r"\\\1", html.escape(s))

    images = "\n".join(f"![配图]({p})" for p in item["images"])
    return f'# {escape(item["title"])}\n\n{escape(item["source"])} · {item["link"]}\n\n{escape(item["body"])}\n\n{images}\n'


def entries(db, archive, request, manifest, write):
    chosen = set(request.ids or [])
    rows = db.execute(
        """SELECT s.*,f.name folder,a.policy,v.id version,v.digest,v.created,v.manifest
        FROM saves s LEFT JOIN folders f ON f.id=s.folder_id LEFT JOIN archives a ON a.post_id=s.post_id
        LEFT JOIN snapshots v ON v.post_id=s.post_id
        WHERE (? IS NULL OR s.folder_id=?) ORDER BY s.post_id,v.id DESC""",
        (request.folder_id,) * 2,
    )
    seen = set()
    for row in rows:
        pid = row["post_id"]
        if request.ids and pid not in chosen:
            continue
        if pid in seen and not request.complete:
            continue
        seen.add(pid)
        grant = archive.grant(db, pid)
        if not (
            grant
            and grant.export
            and row["policy"] == archives.fingerprint(grant)
            and row["version"]
        ):
            manifest["skipped"].append(dict(id=pid, reason="无授权或无快照"))
            continue
        version = row["version"]
        doc = json.loads(
            verified(archive.root / "articles" / f"{version}.json", row["digest"])
        )
        meta = json.loads(
            verified(archive.root / "manifests" / f"{version}.json", row["manifest"])
        )
        item = {
            k: doc[k]
            for k in (
                "title",
                "body",
                "source",
                "published",
                "author",
                "translations",
                "content_kind",
            )
        }
        item.update(
            id=pid,
            version=version,
            created=row["created"],
            origin=public_link(grant.url),
            origin_id=sha(canonicalize_url(grant.url).encode()),
            link=public_link(doc["link"]),
            discussion=public_link(doc["discussion_url"]),
            folder=row["folder"],
            tags=json.loads(row["tags"]),
            note=row["note"],
            images=[],
            attachments=[],
            missing=meta["missing"],
        )
        if (
            grant.comments != "none"
            and doc["comments"]
            and archives.document(db, pid, grant)["comments"]
        ):
            item["comments"] = [
                dict(c, url=public_link(c["url"])) for c in doc["comments"]
            ]
        for key, asset in meta["assets"].items():
            ext = {
                "image/jpeg": "jpg",
                "image/png": "png",
                "image/webp": "webp",
                "image/gif": "gif",
                "application/pdf": "pdf",
            }[asset["mime"]]
            if ext == "pdf" and (not grant.attachments or not request.complete):
                continue
            if not re.fullmatch("[0-9a-f]{64}", key):
                raise ValueError("无效资源")
            path = f"assets/{key}.{ext}"
            item["attachments" if ext == "pdf" else "images"].append(path)
            if request.with_media and path not in manifest["files"]:
                write(path, verified(archive.root / "assets" / key, key))
        yield item
    for pid in sorted(chosen - seen):
        manifest["skipped"].append(dict(id=pid, reason="不在收藏中"))


def build(output, archive, request):
    manifest = dict(
        format=request.format,
        schema=1,
        version=VERSION,
        created=int(archive.now()),
        items=[],
        files={},
        skipped=[],
    )
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z, database(
        archive.directory
    ) as db:
        db.execute("BEGIN")

        def write(name, data):
            z.writestr(name, data)
            manifest["files"][name] = sha(data)

        catalog = io.StringIO(newline="")
        writer = csv.writer(catalog)
        writer.writerow(["标题", "原文", "来源", "文件夹", "备注"])
        renderers = {
            "markdown": ("md", lambda item: markdown(item).encode()),
            "json": ("json", encode),
            "html": ("html", render_html),
            "pdf": ("pdf", pdf),
        }
        for item in entries(db, archive, request, manifest, write):
            stem = str(item["id"])
            if request.complete:
                stem += f'-{item["version"]}'
            manifest["items"].append(
                {
                    k: item[k]
                    for k in (
                        "id",
                        "version",
                        "created",
                        "source",
                        "origin",
                        "origin_id",
                    )
                }
            )
            for fmt in (
                ("markdown", "json") if request.complete else (request.format,)
            ):
                if fmt in renderers:
                    ext, render = renderers[fmt]
                    write(stem + "." + ext, render(item))
            if request.format == "csv":
                writer.writerow(
                    [
                        csv_safe(item[k] or "")
                        for k in ("title", "link", "source", "folder", "note")
                    ]
                )
        if request.format == "csv":
            write("index.csv", catalog.getvalue().encode("utf-8-sig"))
        z.writestr("manifest.json", encode(manifest))


def register(routes, archive):
    @routes.post("/v1/exports")
    def export(request: Export):
        if not archive.enabled or request.ids and request.folder_id is not None:
            raise HTTPException(409, "请启用归档并选择一种范围")
        output = tempfile.TemporaryFile()
        try:
            build(output, archive, request)
            output.seek(0)
        except BaseException:
            output.close()
            raise

        def stream():
            with output:
                yield from iter(lambda: output.read(262144), b"")

        return StreamingResponse(
            stream(),
            media_type="application/zip",
            headers={"Cache-Control": "no-store"},
        )


def render_html(item):
    title, link, body = (html.escape(item[k]) for k in ("title", "link", "body"))
    images = "".join(f'<img src="{p}" alt="配图">' for p in item["images"])
    return (
        f'<!doctype html><meta charset="utf-8"><title>{title}</title>'
        "<style>body{max-width:42rem;margin:auto;padding:2rem;white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%}</style>"
        f'<h1>{title}</h1><a href="{link}">{link}</a><p>{body}</p>{images}'
    ).encode()


def pdf(item):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen.canvas import Canvas

    font = "STSong-Light"
    pdfmetrics.registerFont(UnicodeCIDFont(font))
    output = io.BytesIO()
    page = Canvas(output, pagesize=(595, 842))
    page.setTitle(item["title"])
    y = 786
    for field, size in (("title", 18), ("link", 10), ("body", 12)):
        for paragraph in item[field].splitlines():
            for start in range(0, len(paragraph), 490 // size):
                if y < 56:
                    page.showPage()
                    y = 786
                page.setFont(font, size)
                page.drawString(50, y, paragraph[start : start + 490 // size])
                y -= size + 7
            y -= 6
    page.save()
    return output.getvalue()


def csv_safe(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def unpack_collection(path, stage, catalog):
    from .vault import require, supported, MAX_INDEX, MAX_TOTAL, HASH

    with zipfile.ZipFile(path) as z:
        require(z.getinfo("manifest.json").file_size <= MAX_INDEX)
        m = json.loads(z.read("manifest.json"))
        supported(m, 1)
        require(m["format"] == "zip" and len(z.namelist()) == len(m["files"]) + 1)
        require(sum(i.file_size for i in z.infolist()) <= MAX_TOTAL)
        expected = set()
        for row in m["items"]:
            stem = f'{row["id"]}-{row["version"]}'
            require(re.fullmatch(r"[0-9]+-[0-9]+", stem))
            grant = next(
                (
                    e
                    for key, e in catalog.items()
                    if sha(key.encode()) == row["origin_id"]
                    and public_link(e.url) == row["origin"]
                ),
                None,
            )
            require(
                grant
                and grant.admitted
                and grant.display == "feed"
                and grant.archive
                and grant.export,
                "来源已撤权",
            )
            require(z.getinfo(stem + ".json").file_size <= MAX_INDEX)
            item = json.loads(z.read(stem + ".json"))
            require(all(item[k] == v for k, v in row.items()))
            require(
                stem + ".json" not in expected
                and grant.url
                and item["origin_id"] == row["origin_id"]
            )
            require(not item.get("comments") or grant.comments != "none", "评论已撤权")
            require(not item["attachments"] or grant.attachments, "附件已撤权")
            expected.update((stem + ".json", stem + ".md"))
            for name in item["images"] + item["attachments"]:
                require(
                    re.fullmatch("assets/" + HASH + r"\.(jpg|png|webp|gif|pdf)", name)
                )
                require(not name.endswith(".pdf") or grant.attachments)
                require(m["files"][name] == Path(name).stem)
                expected.add(name)
        require(expected == set(m["files"]))
        for name in expected:
            dest = stage / name
            dest.parent.mkdir(mode=0o700, exist_ok=True)

            digest = hashlib.sha256()
            with z.open(name) as src, dest.open("xb") as out:
                for data in iter(lambda: src.read(262144), b""):
                    digest.update(data)
                    out.write(data)
            require(digest.hexdigest() == m["files"][name])
        (stage / "manifest.json").write_bytes(encode(m))
        return dict(items=len(m["items"]), files=len(expected))
