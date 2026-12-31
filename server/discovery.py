"""Explicit exploration has its own reservations, independent of feed cursors."""
from random import SystemRandom
from typing import Literal

from . import library, recommendations, signals
from .storage import database

rng = SystemRandom()


def eligible(db, ts, *, reserved=False, include_familiar=False):
    condition = "id IN (SELECT post_id FROM discovery_draws)" if reserved else """
        id NOT IN (SELECT post_id FROM read_history)
        AND id NOT IN (SELECT post_id FROM discovery_draws)"""
    rows = db.execute(f"""SELECT {library.POST_COLUMNS} FROM posts
        WHERE topic NOT IN (SELECT topic FROM hidden_topics)
        AND id IN (SELECT e.post FROM entries e JOIN sources s ON e.source_id=s.id WHERE s.enabled=1)
        AND {condition}""").fetchall()
    scores = {r["post_id"]: dict(r) for r in db.execute(
        "SELECT post_id,tier,screen_status,tags_json FROM post_scores")}
    blocked = recommendations.blocked_targets(db, "block_source")
    notes = recommendations.describe(db, rows, scores, ts)
    return {r["id"]: dict(r, exploration_topic=notes[r["id"]]["topic"]) for r in rows
            if r["source"] not in blocked and r["id"] in notes
            and (reserved or include_familiar or notes[r["id"]]["bucket"] == "new")
            and library.eligible_for_recommendation(r, scores.get(r["id"], {}))}


def select(db, ts, mode, topic, *, include_familiar=False):
    clusters = dict(db.execute("SELECT post_id,cluster_id FROM event_cluster_members"))
    used = {clusters[r[0]] for r in db.execute("SELECT post_id FROM read_history UNION SELECT post_id FROM discovery_draws")
            if r[0] in clusters}
    rows = [r for pid, r in eligible(db, ts, include_familiar=include_familiar).items() if clusters.get(pid) not in used]
    rng.shuffle(rows)
    if mode == "roam" or not rows:
        return rows[:1], []
    if mode == "channel":
        topic = topic or rng.choice(sorted({r["topic"] for r in rows}))
        chosen = {}
        for row in rows:
            if row["topic"] == topic:
                chosen.setdefault(clusters.get(row["id"], -row["id"]), row)
        stations = dict.fromkeys(r["topic"] for r in rows
                                 if r["topic"] != topic and clusters.get(r["id"]) not in chosen)
        return list(chosen.values())[:20], list(stations)[:5]

    return box(rows, clusters), []


def box(rows, clusters):
    # Match subtopics (falling back to channels) to distinct events. A multi-channel event can move to
    # another slot when it is the only candidate for a later channel.
    themes = {}
    for row in rows:
        themes.setdefault(row["exploration_topic"], []).append(row)
    chosen = {}

    def place(topic, visited):
        for row in themes[topic]:
            event = clusters.get(row["id"], -row["id"])
            if event in visited:
                continue
            visited.add(event)
            if event not in chosen or place(chosen[event]["exploration_topic"], visited):
                chosen[event] = row
                return True
        return False

    for topic in themes:
        place(topic, set())
        if len(chosen) == 5:
            break
    return list(chosen.values())


def present(db, rows, *, detail=False):
    items = library.hydrate_posts(db, rows, include_blocks=detail)
    for item in items:
        item.pop("event_cluster", None)
    return items


def register(routes, directory, now):
    @routes.post("/v1/discover/{mode}")
    def draw(mode: Literal["roam", "channel", "box"], topic: str | None = None,
             include_familiar: bool = False):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            ts = int(now())
            db.execute("DELETE FROM discovery_draws WHERE ts<=?", (ts-signals.DAY,))
            midnight = ts - (ts + 8 * 3600) % signals.DAY
            ids = [r[0] for r in db.execute("""SELECT post_id FROM discovery_draws
                WHERE mode='box' AND ts>=? ORDER BY position""", (midnight,))]
            stations = []
            if mode == "box" and ids:
                valid = eligible(db, ts, reserved=True)
                clusters = dict(db.execute("SELECT post_id,cluster_id FROM event_cluster_members"))
                unique = {}
                for pid in ids:
                    if pid in valid:
                        unique.setdefault(clusters.get(pid, -pid), valid[pid])
                rows = list(unique.values())
            else:
                rows, stations = select(db, ts, mode, topic,
                                        include_familiar=mode == "roam" and include_familiar)
                db.executemany("INSERT INTO discovery_draws VALUES(?,?,?,?)",
                               [(r["id"], ts, mode, i) for i, r in enumerate(rows)])
            return {"items": present(db, rows), "stations": stations}
