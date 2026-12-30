import asyncio
import contextlib
import platform
import secrets
import threading
from pathlib import Path
from time import perf_counter, time

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response

from . import (
    VERSION,
    ai,
    ai_edition,
    ai_runtime,
    briefs,
    discovery,
    interests,
    library,
    maintenance,
    reading,
    recommendations,
    source,
    watches,
)
from . import archives as snapshots
from .auth import protected_routes
from .net import FetchError
from .storage import database, migrate

ROOT = Path(__file__).parent
ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/avif",
}


def create_app(
    directory,
    demo=False,
    now=time,
    fetch=None,
    *,
    archives=False,
    backup_dir=None,
    backup_volume=None,
    background=False,
    poll_interval=15.0,
    ai_poll_interval=1.0,
    media_max_bytes: int | None = None,
    ai_transport=None,
    secret_key=None,
    secret_key_path=None,
):
    Path(directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    migrate(directory, now=now)
    ai_worker = ai_runtime.AIJobWorker(
        directory,
        now=now,
        ai_transport=ai_transport,
        secret_key=secret_key,
        secret_key_path=secret_key_path,
    )
    ai_worker.recover_on_startup()
    with database(directory) as db:
        if demo:
            from .samples import seed

            seed(db)

    # PRAGMA data_version only compares values on the same connection.
    # Serialize its use, and never hold a read transaction between requests.
    feature_cache = recommendations.FeatureCache()
    first_page_lock = threading.Lock()
    first_page_db = None
    cached_snapshot = None

    @contextlib.contextmanager
    def feed_db(first_page):
        if first_page and first_page_db is not None:
            with first_page_lock, first_page_db:
                yield first_page_db
        else:
            with database(directory) as db:
                yield db

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal first_page_db, cached_snapshot
        with database(directory, check_same_thread=False) as connection:
            first_page_db = connection
            try:
                async with workers(app):
                    yield
            finally:
                first_page_db = cached_snapshot = None

    @contextlib.asynccontextmanager
    async def workers(app):
        task = None
        backup_task = ai_task = brief_task = archive_task = None
        if background:
            wake_event = asyncio.Event()
            event_loop = asyncio.get_running_loop()
            app.state.ai_worker.set_wake_callback(
                lambda: event_loop.call_soon_threadsafe(wake_event.set)
            )

            async def loop():
                first_cycle = True
                while True:
                    try:
                        results = await asyncio.to_thread(app.state.scheduler.tick)
                        if hasattr(app.state, "observation"):
                            await asyncio.to_thread(app.state.observation.record, results)
                        await asyncio.to_thread(_maybe_cleanup, directory, now, media_max_bytes)
                    except Exception as error:
                        # Keep polling after transient disk or worker failures.
                        print("Scheduler cycle failed", type(error).__name__, flush=True)
                    if not first_cycle:
                        try:
                            await asyncio.to_thread(
                                ai_edition.safe_background_tick,
                                directory,
                                now=now,
                                ai_transport=ai_transport,
                                secret_key=secret_key,
                                secret_key_path=secret_key_path,
                                lock=app.state.ai_worker._lock,
                            )
                        except Exception as error:
                            print("Edition tick failed", type(error).__name__, flush=True)
                    first_cycle = False
                    await asyncio.sleep(poll_interval)

            async def ai_loop():
                while True:
                    wake_event.clear()
                    ran = None
                    try:
                        ran = await asyncio.to_thread(app.state.ai_worker.step)
                    except Exception as error:
                        print("AI worker cycle failed", type(error).__name__, flush=True)
                    if ran is not None:
                        continue
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(wake_event.wait(), timeout=ai_poll_interval)

            async def brief_loop():
                while True:
                    try:
                        await asyncio.to_thread(briefs.tick, directory, int(now()))
                    except Exception as error:
                        print("Brief tick failed", type(error).__name__, flush=True)
                    await asyncio.sleep(min(15, poll_interval))

            async def archive_loop():
                while True:
                    try:
                        await asyncio.to_thread(archive.tick)
                    except Exception as error:
                        print("Archive cycle failed",type(error).__name__,flush=True)
                    await asyncio.sleep(15)
            async def backup_loop():
                while True:
                    try:
                        await asyncio.to_thread(manager.execute, "daily")
                    except Exception as error:
                        print("Backup failed", type(error).__name__, flush=True)
                    await asyncio.sleep(1800)

            backup_task = asyncio.create_task(backup_loop())
            if archives:
                archive_task=asyncio.create_task(archive_loop())
            brief_task = asyncio.create_task(brief_loop())
            task = asyncio.create_task(loop())
            ai_task = asyncio.create_task(ai_loop())
        try:
            yield
        finally:
            app.state.ai_worker.set_wake_callback(None)
            for t in (task, ai_task, brief_task, archive_task, backup_task):
                if t is not None:
                    t.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await t

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "version": VERSION, "arch": platform.machine()}

    routes = protected_routes(app, directory, now)
    if demo:

        @routes.get("/v1/coast.jpg")
        def cover():
            return FileResponse(ROOT / "coast.jpg")

    @routes.get("/v1/storage")
    def storage():
        return maintenance.storage_usage(directory, media_max_bytes)

    @routes.delete("/v1/storage/cache")
    def clear_cache():
        maintenance.clear_ai_cache(directory)
        return storage()

    @routes.delete("/v1/storage/expired")
    def clear_expired():
        return maintenance.cleanup(directory, now=now, media_max_bytes=media_max_bytes)

    @routes.get("/v1/updates")
    def updates(after: int, mode: str = "latest", topic: str | None = None):
        if mode not in library.VALID_MODES:
            raise HTTPException(400, "排序模式无效")
        with database(directory) as db:
            clauses = ["id > ?"]
            params: list = [after]
            if mode == "hot":
                clauses.append("reply_count IS NOT NULL")
            if topic:
                clauses.append("topic = ?")
                params.append(topic)
            else:
                hidden = library.hidden_topics_list(db)
                if hidden:
                    placeholders = ",".join("?" for _ in hidden)
                    clauses.append(f"topic NOT IN ({placeholders})")
                    params.extend(hidden)
            return db.execute(
                f"SELECT count(*) FROM posts WHERE {' AND '.join(clauses)}", params
            ).fetchone()[0]

    @routes.get("/v1/posts")
    def posts(
        cursor: str | None = None,
        mode: str = "latest",
        topic: str | None = None,
    ):
        if mode not in library.VALID_MODES:
            raise HTTPException(400, "排序模式无效")
        notes = {}

        def present(rows):
            items = library.hydrate_posts(db, rows, include_blocks=False)
            if mode == "recommend":
                recommendations.hide_blocked_clusters(db, items)
            for item in items:
                if item["id"] in notes:
                    item["recommendation"] = notes[item["id"]]
            return items

        parsed_snapshot, offset, snap_token = library.parse_cursor(cursor, mode)
        nonlocal cached_snapshot
        first_page = mode == "recommend" and not cursor and topic is None
        with feed_db(first_page) as db:
            cacheable = db is first_page_db
            if cacheable:
                revision = db.execute("PRAGMA data_version").fetchone()[0]
                started = int(now())
                if cached_snapshot:
                    version, created, token = cached_snapshot
                    if revision == version and 0 <= started - created < 30:
                        snap_token = token
            snapshot = (
                parsed_snapshot
                if parsed_snapshot is not None
                else db.execute("SELECT coalesce(max(id), 0) FROM posts").fetchone()[0]
            )
            if snap_token is not None:
                snap_data = library.load_feed_snapshot(db, token=snap_token, mode=mode)
                if snap_data is not None:
                    snap_id, ordered_ids, notes = snap_data
                    page_ids = ordered_ids[offset : offset + 10]
                    if page_ids:
                        ph = ",".join("?" for _ in page_ids)
                        found = {
                            int(r["id"]): r
                            for r in db.execute(
                                f"SELECT {library.POST_COLUMNS} FROM posts WHERE id IN ({ph})",
                                page_ids,
                            ).fetchall()
                        }
                        page_rows = [found[pid] for pid in page_ids if pid in found]
                    else:
                        page_rows = []
                    has_more = len(ordered_ids) > offset + 10
                    return {
                        "items": present(page_rows),
                        "snapshot": snap_id,
                        "next": f"{mode}.{snap_id}.{offset + 10}.{snap_token}" if has_more else None,
                        "mode": mode,
                        "all_hidden": False,
                    }

            ranked, all_hidden = library.load_feed_candidates(
                db, snapshot=snapshot, mode=mode, topic=topic, now_ts=int(now()), notes=notes,
                feature_cache=feature_cache if cacheable else None
            )
            page_rows = ranked[offset : offset + 10]
            has_more = len(ranked) > offset + 10
            next_cursor = None
            if has_more:
                if mode == "recommend":
                    new_token = secrets.token_hex(6)
                    library.save_feed_snapshot(
                        db,
                        token=new_token,
                        mode=mode,
                        topic=topic,
                        post_snapshot=snapshot,
                        ordered_ids=[int(r["id"]) for r in ranked], notes=notes,
                        ts=int(now()),
                    )
                    if cacheable:
                        cached_snapshot = revision, started, new_token
                    next_cursor = f"{mode}.{snapshot}.{offset + 10}.{new_token}"
                else:
                    next_cursor = f"{mode}.{snapshot}.{offset + 10}"
            return {
                "items": present(page_rows),
                "snapshot": snapshot,
                "next": next_cursor,
                "mode": mode,
                "all_hidden": all_hidden,
            }

    @routes.get("/v1/posts/{post_id}")
    def detail(post_id: int, explore: bool = False):
        observer = getattr(app.state, "observation", None)
        started = perf_counter()
        with database(directory) as db:
            if explore and post_id not in discovery.eligible(db, int(now()), reserved=True):
                raise HTTPException(404, "该探索内容已不可用")
            row = db.execute("SELECT * FROM posts WHERE id=?", (post_id,)).fetchone()
            if not row:
                raise HTTPException(404, "找不到文章")
            item = (discovery.present(db, [row], detail=True) if explore
                    else library.hydrate_posts(db, [row], include_blocks=True))[0]
            from .ai_reading import _check_source_allow_ai
            item["source_allows_ai"] = _check_source_allow_ai(db, row)
            if observer:
                enabled = db.execute("SELECT enabled FROM ai_settings WHERE id=1").fetchone()[0]
        item["discussions"] = source.discussions_for_post(directory, post_id)
        if observer:
            observer.record_read(enabled, (perf_counter() - started) * 1000)
        return item

    interests.register(routes, directory, now)
    discovery.register(routes, directory, now)
    briefs.register(routes, directory, now)
    watches.register(routes, directory)
    recommendations.register(routes, directory, now)
    reading.register(routes, directory, now)
    scheduler = source.register(routes, directory, fetch, now)
    archive=snapshots.Archive(directory,scheduler,now,archives)
    library.register(routes, directory, now, archive)
    archive.enforce()
    app.state.archive=archive
    archive.register(routes)
    from . import portable, backups
    portable.register(routes, archive)
    manager = backups.Backups(archive, backup_dir, backup_volume)
    manager.register(routes)
    app.state.backups = manager
    ai.register(
        routes,
        directory,
        now=now,
        ai_transport=ai_transport,
        secret_key=secret_key,
        secret_key_path=secret_key_path,
        on_enqueue=ai_worker.wake,
        fetch=scheduler.fetch,
    )
    app.state.scheduler = scheduler
    app.state.ai_worker = ai_worker

    icon_lock = threading.Lock()
    icon_origin_locks: dict[str, threading.Lock] = {}
    icon_miss: dict[str, float] = {}

    @routes.get("/v1/sources/{source_id}/icon")
    def source_icon(source_id: int):
        with database(directory) as db:
            row = db.execute("SELECT url,canonical_url,link_only FROM sources WHERE id=?", (source_id,)).fetchone()
        if not row:
            raise HTTPException(404, "暂无来源图标")
        listing = scheduler.catalog.get(row["canonical_url"])
        if row["link_only"] or (listing and (not listing.admitted or listing.display == "link")):
            raise HTTPException(404, "暂无来源图标")
        origin = source.source_site_origin(row["url"])
        if not origin:
            raise HTTPException(404, "暂无来源图标")
        cache_key = f"source-icon:{origin}"
        cached = maintenance.get_cached_media(directory, cache_key, now=now)
        if cached is not None:
            body, ctype = cached
            return Response(
                content=body,
                media_type=ctype,
                headers={
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, max-age=86400",
                },
            )
        ts = now()
        with icon_lock:
            missed_at = icon_miss.get(origin)
            if missed_at is not None and ts - missed_at < 1800:
                raise HTTPException(404, "暂无来源图标")
            origin_lock = icon_origin_locks.get(origin)
            if origin_lock is None:
                origin_lock = threading.Lock()
                icon_origin_locks[origin] = origin_lock
        with origin_lock:
            cached = maintenance.get_cached_media(directory, cache_key, now=now)
            if cached is not None:
                body, ctype = cached
                return Response(
                    content=body,
                    media_type=ctype,
                    headers={
                        "X-Content-Type-Options": "nosniff",
                        "Cache-Control": "private, max-age=86400",
                    },
                )
            discovered = source.discover_source_icon(origin, scheduler.fetch)
            if discovered is None:
                with icon_lock:
                    icon_miss[origin] = now()
                raise HTTPException(404, "暂无来源图标")
            body, ctype = discovered
            maintenance.put_cached_media(
                directory, cache_key, None, ctype, body, now=now, max_bytes=media_max_bytes
            )
            with icon_lock:
                icon_miss.pop(origin, None)
            return Response(
                content=body,
                media_type=ctype,
                headers={
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "private, max-age=86400",
                },
            )

    @routes.get("/v1/posts/{post_id}/media/{slot}")
    def media(post_id: int, slot: str):
        with database(directory) as db:
            keys = db.execute("""SELECT s.canonical_url FROM entries e JOIN sources s
                ON s.id=e.source_id WHERE e.post=?""", (post_id,))
            if any(not scheduler.catalog[k[0]].admitted for k in keys if k[0] in scheduler.catalog):
                raise HTTPException(404, "来源已停用")
        target = source.media_url_for_slot(directory, post_id, slot)
        if not target:
            raise HTTPException(404, "找不到图片")
        cached = maintenance.get_cached_media(directory, target, now=now)
        if cached is not None:
            body, ctype = cached
            return Response(
                content=body,
                media_type=ctype,
                headers={"X-Content-Type-Options": "nosniff"},
            )
        try:
            resp = scheduler.fetch(
                target, headers={"Accept": "image/png,image/jpeg,image/webp,image/gif,image/avif"}
            )
        except (FetchError, TimeoutError, OSError):
            raise HTTPException(502, "图片加载失败")
        ctype = (resp.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if resp.status != 200 or ctype not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(502, "图片不可用")
        maintenance.put_cached_media(
            directory, target, post_id, ctype, resp.body, now=now, max_bytes=media_max_bytes
        )
        return Response(
            content=resp.body,
            media_type=ctype,
            headers={"X-Content-Type-Options": "nosniff"},
        )

    app.include_router(routes)
    return app


def _maybe_cleanup(directory, now, media_max_bytes: int | None):
    ts = int(now())
    with database(directory) as db:
        row = db.execute("SELECT value FROM meta WHERE key='last_cleanup'").fetchone()
        last = int(row["value"]) if row and row["value"].isdigit() else 0
    if ts - last >= maintenance.CLEANUP_INTERVAL_SEC:
        maintenance.cleanup(directory, now=now, media_max_bytes=media_max_bytes)
