"""Account-wide, explicit opt-in for learning on the NAS."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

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


def register(routes, directory, now):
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
            db.execute("INSERT INTO learning_choice VALUES (1, ?, ?)", (payload.choice, ts))
            if payload.choice == "import":
                db.execute("""INSERT INTO imported_signals(post_id, kind, occurred_at)
                    SELECT post_id, 'saved', saved_at FROM saves
                    UNION ALL SELECT post_id, 'liked', liked_at FROM likes
                    UNION ALL SELECT post_id, 'read', coalesce(qualified_at, read_at) FROM read_history
                        WHERE coalesce(qualified_at, read_at) BETWEEN ? AND ?""", (ts - 30 * 86400, ts))
            return profile(db)
