"""Account-wide, explicit opt-in for learning on the NAS."""
from typing import Annotated, Literal

from fastapi import HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, StringConstraints

from . import signals
from .storage import database


class FirstChoice(BaseModel):
    choice: Literal["fresh", "import"]


def profile(db):
    row = db.execute("""SELECT (SELECT choice FROM learning_choice) AS choice,
            count(*) FILTER (WHERE kind='read') AS read,
            count(*) FILTER (WHERE kind='liked') AS liked,
            count(*) FILTER (WHERE kind='saved') AS saved
        FROM imported_signals""").fetchone()
    return {
        "choice": row["choice"],
        "imported": {k: row[k] for k in ("read", "liked", "saved")},
    }


class InterestKey(BaseModel):
    dimension: Literal["channel", "topic", "entity", "source"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class Interest(InterestKey):
    strength: int = Field(ge=1, le=100)


def dashboard(db, ts):
    items = signals.aggregate(db, ts)
    for row in db.execute("SELECT * FROM interest_settings WHERE strength IS NOT NULL"):
        key = row["dimension"], row["name"]
        item = items.setdefault(key, signals.empty_item(*key))
        item.update(manual=True, strength=row["strength"])
    for item in items.values():
        value = signals.weight(item)
        item["score"] = round(value, 4)
        item.setdefault("strength", max(1, round(100 * value / (value + 10))))
    return {"mode": signals.mode(db), "items": sorted(items.values(), key=lambda x: (-x["strength"], x["name"]))}


class Control(BaseModel):
    action: Literal["pause", "resume", "disable", "reset", "clear"]


def register(routes, directory, now):
    @routes.put("/v1/interests/control")
    def control(payload: Control):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            current = signals.mode(db)
            if current == "disabled" and payload.action == "pause":
                raise HTTPException(409, "个性化已在其他设备关闭，请重新查看")
            if not current:
                raise HTTPException(409, "请先选择学习范围")
            if payload.action in ("reset", "clear"):
                db.execute("UPDATE learning_choice SET baseline=1")
                db.execute("DELETE FROM recommendation_seen")
                db.execute("DELETE FROM recommendation_feedback WHERE action IN ('more','less')")
                db.execute("DELETE FROM learning_signals")
                db.execute("DELETE FROM retired_signals")
                db.execute("DELETE FROM imported_signals")
                if payload.action == "clear":
                    db.execute("INSERT OR IGNORE INTO ignored_visits SELECT visit_id FROM reading_sessions")
                    db.execute("DELETE FROM reading_sessions")
                    db.execute("DELETE FROM retired_reads")
                else:
                    db.execute("UPDATE reading_sessions SET learnable=0")
                db.execute("DELETE FROM interest_settings WHERE strength IS NULL")
            else:
                mode = {"pause": "paused", "disable": "disabled", "resume": "active"}[payload.action]
                db.execute("UPDATE learning_choice SET mode=?", (mode,))
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
            return dashboard(db, int(now()))

    @routes.get("/v1/interests/export", response_class=PlainTextResponse)
    def export():
        with database(directory) as db:
            data = dashboard(db, int(now()))
            names = {"channel": "频道", "topic": "主题", "entity": "实体", "source": "来源"}
            kinds = {"read": "有效打开", "saved": "收藏", "liked": "喜欢", "shared": "分享",
                     "reread": "回读", "progress": "超过 80%", "duration": "超过 30 秒"}
            modes = {"active": "学习中", "paused": "暂停", "disabled": "已关闭", None: "尚未启用"}
            lines = ["拾趣 · 个人兴趣", modes[data["mode"]], ""]
            for item in data["items"]:
                basis = "、".join(f"{kinds[k]} {n} 次" for k, n in item["basis"].items())
                origin = "主动关注" if item["manual"] else "系统推断"
                lines.append(f"{names[item['dimension']]} · {item['name']} · {item['strength']} "
                             f"（{origin}） {basis}".rstrip())
            return PlainTextResponse("\n".join(lines), headers={"Cache-Control": "no-store"})

    @routes.get("/v1/interests/profile")
    def get_dashboard():
        with database(directory) as db:
            return dashboard(db, int(now()))

    @routes.put("/v1/interests/profile")
    def follow(payload: Interest):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM learning_choice").fetchone():
                raise HTTPException(409, "请先选择学习范围")
            db.execute("UPDATE learning_choice SET baseline=0")
            db.execute("""INSERT INTO interest_settings(dimension,name,strength) VALUES(?,?,?)
                ON CONFLICT(dimension,name) DO UPDATE SET strength=excluded.strength""",
                (payload.dimension, payload.name, payload.strength))
            return dashboard(db, int(now()))

    @routes.delete("/v1/interests/profile")
    def forget(payload: InterestKey):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""INSERT INTO interest_settings(dimension,name,cutoff)
                VALUES(?,?,(SELECT coalesce(max(seq),0) FROM sqlite_sequence WHERE name='learning_signals'))
                ON CONFLICT(dimension,name) DO UPDATE SET strength=NULL,cutoff=excluded.cutoff""",
                (payload.dimension, payload.name))
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
            return dashboard(db, int(now()))

    @routes.get("/v1/interests/signals/{post_id}")
    def contributions(post_id: int):
        with database(directory) as db:
            return signals.score(db, post_id)

    @routes.get("/v1/interests")
    def get_profile():
        with database(directory) as db:
            return profile(db)

    @routes.put("/v1/interests")
    def choose(payload: FirstChoice):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT choice FROM learning_choice").fetchone()
            if existing:
                if existing["choice"] != payload.choice:
                    raise HTTPException(409, "已在其他设备完成选择，请重新查看")
                return profile(db)
            ts = int(now())
            db.execute("INSERT INTO learning_choice(id,choice,confirmed_at) VALUES (1, ?, ?)", (payload.choice, ts))
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
            if payload.choice == "import":
                db.execute("""INSERT INTO imported_signals(post_id, kind, occurred_at)
                    SELECT post_id, 'saved', saved_at FROM saves
                    UNION ALL SELECT post_id, 'liked', liked_at FROM likes
                    UNION ALL SELECT post_id, 'read', coalesce(qualified_at, read_at) FROM read_history
                        WHERE coalesce(qualified_at, read_at) BETWEEN ? AND ?""", (ts - 30 * 86400, ts))
                db.execute("""INSERT INTO learning_signals(post_id,kind,occurred_at)
                    SELECT post_id,kind,occurred_at FROM imported_signals""")
            return profile(db)
