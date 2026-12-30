"""Foreground reading visits. Reports are cumulative within a visit."""
from typing import Literal
from uuid import UUID

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field

from . import reading_stats, signals
from .storage import database


class Visit(BaseModel):
    generation: int = 0
    shared: bool = False
    post_id: int
    scene: Literal["latest", "hot", "recommend", "edition", "channel", "discover", "explore",
                   "saves", "search", "history", "likes", "event"]
    progress: int = Field(default=0, ge=0, le=100)
    active_ms: int = Field(ge=0, le=2_147_483_647)


def register(routes, directory, now):
    @routes.get("/v1/reading-stats")
    def overview(days: int = Query(7, ge=7, le=30)):
        if days not in (7, 30):
            raise HTTPException(422, "请选择近 7 天或近 30 天")
        with database(directory) as db:
            return reading_stats.summary(db, int(now()), days)

    @routes.get("/v1/reading-sessions")
    def stats(post_id: int):
        with database(directory) as db:
            result = dict(db.execute("""SELECT count(*) FILTER (WHERE active_ms>0) AS count,
                coalesce(sum(active_ms), 0) AS active_ms, coalesce(sum(shared), 0) AS shares
                FROM reading_sessions WHERE post_id=?""", (post_id,)).fetchone())

            latest = db.execute("""SELECT scene, progress, active_ms FROM reading_sessions
                WHERE post_id=? AND active_ms>0 ORDER BY rowid DESC LIMIT 1""", (post_id,)).fetchone()
            return {**result, "rereads": max(0, result["count"] - 1), "latest": dict(latest) if latest else None}

    @routes.put("/v1/reading-sessions/{visit_id}")
    def report(visit_id: UUID, visit: Visit):
        active_ms = visit.active_ms if visit.active_ms >= 3000 else 0
        if not active_ms and not visit.shared:
            return {"recorded": False}
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if active_ms and db.execute("SELECT 1 FROM posts WHERE id=?", (visit.post_id,)).fetchone():
                db.execute("INSERT OR IGNORE INTO reading_position(post_id) VALUES(?)", (visit.post_id,))
                db.execute("""UPDATE reading_position SET progress=max(progress,?)
                    WHERE post_id=? AND generation=?""", (visit.progress,visit.post_id,visit.generation))
            mode = signals.mode(db)
            if mode is None:
                # Only qualify the existing history marker for an optional future import.
                if active_ms and visit.scene != "explore":
                    db.execute("UPDATE read_history SET qualified_at=read_at WHERE post_id=?", (visit.post_id,))
                return {"recorded": False}
            if mode != "active":
                db.execute("INSERT OR IGNORE INTO ignored_visits VALUES(?)", (str(visit_id),))
                return {"recorded": False}
            if db.execute("SELECT 1 FROM ignored_visits WHERE visit_id=?", (str(visit_id),)).fetchone():
                return {"recorded": False}
            if not db.execute("SELECT 1 FROM posts WHERE id=?", (visit.post_id,)).fetchone():
                raise HTTPException(404, "找不到文章")
            previous = db.execute("SELECT * FROM reading_sessions WHERE visit_id=?", (str(visit_id),)).fetchone()
            cursor = db.execute("""INSERT INTO reading_sessions(visit_id, post_id, active_ms, created_at, scene, progress, shared)
                VALUES(?, ?, ?, ?, ?, ?, ?) ON CONFLICT(visit_id) DO UPDATE SET
                shared=max(shared, excluded.shared),
                progress=max(progress, excluded.progress), active_ms=max(active_ms, excluded.active_ms)
                WHERE post_id=excluded.post_id AND scene=excluded.scene""",
                (str(visit_id), visit.post_id, active_ms, int(now()), visit.scene, visit.progress, visit.shared))
            if not cursor.rowcount:
                raise HTTPException(409, "阅读记录与原文章或入口不符")
            if active_ms:
                db.execute("UPDATE read_history SET qualified_at=read_at WHERE post_id=?", (visit.post_id,))
            if not previous or previous["learnable"]:
                signals.visit_signals(db, visit.post_id, active_ms, visit.progress, visit.shared,
                                      int(now()), previous, explore=visit.scene == "explore")
            return {"recorded": True}
