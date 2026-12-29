"""One current contribution per article and kind, inside the caller's transaction."""
import json
from collections import Counter
from itertools import groupby

from . import article_features

DAY = 86400
POINTS = {"saved": 10, "liked": 8, "shared": 5, "reread": 4,
          "progress": 3, "duration": 2, "read": 0.5}
READ_KINDS = {"read", "duration", "progress", "reread"}
READ_CAP = 7.5


def mode(db):
    row = db.execute("SELECT mode FROM learning_choice").fetchone()
    return row[0] if row else None


def record(db, post, kind, ts):
    if mode(db) == "active":
        db.execute("""INSERT OR IGNORE INTO learning_signals(post_id,kind,occurred_at)
            VALUES(?,?,?)""", (post, kind, ts))


def cancel(db, post, kind):
    db.execute("DELETE FROM learning_signals WHERE post_id=? AND kind=?", (post, kind))


def visit_signals(db, post, active_ms, progress, shared, ts, previous, *, explore=False):
    # Only fresh crossings can advance an interest past its deletion boundary.
    prior = previous or {"active_ms": 0, "progress": 0, "shared": False}
    kinds = []
    prior_read = None
    if shared and not prior["shared"]:
        kinds.append("shared")
    if not explore and active_ms and not prior["active_ms"]:
        kinds.append("read")
        if db.execute("""SELECT 1 FROM reading_sessions WHERE post_id=? AND active_ms>0 AND learnable=1 AND scene!='explore'
                         LIMIT 1 OFFSET 1""", (post,)).fetchone():
            kinds.append("reread")
            prior_read = db.execute("SELECT seq FROM learning_signals WHERE post_id=? AND kind='read'", (post,)).fetchone()
    if prior["active_ms"] <= 30000 < active_ms:
        kinds.append("duration")
    if active_ms and prior["progress"] <= 80 < progress:
        kinds.append("progress")
    for kind in kinds:
        multiplier = 0.3 if explore and kind in READ_KINDS else 1
        # A later random visit cannot replace or refresh a stronger normal signal.
        db.execute("""INSERT OR REPLACE INTO learning_signals(post_id,kind,occurred_at,prior_read,multiplier)
            SELECT ?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM learning_signals
                WHERE post_id=? AND kind=? AND multiplier>?)""",
            (post, kind, ts, prior_read[0] if prior_read and kind == "reread" else None,
             multiplier, post, kind, multiplier))


def _read_factor(parts):
    total = sum(v for k, v in parts.items() if k in READ_KINDS)
    return READ_CAP / max(READ_CAP, total)


def _points(events):
    return {r["kind"]: round(POINTS[r["kind"]] * r["multiplier"], 4) for r in events}


def score(db, post):
    parts = _points(db.execute("SELECT kind,multiplier FROM learning_signals WHERE post_id=?", (post,)))
    factor = _read_factor(parts)
    return {"points": parts, "total": round(sum(v * factor if k in READ_KINDS else v for k, v in parts.items()), 4)}


def dimensions(post):
    try:
        tags = json.loads(post["tags_json"] or "[]")
    except ValueError:
        tags = []
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        tags = []
    features = article_features.classify(post["title"] or "", post["body"] or "", tags)
    yield "channel", post["topic"]
    yield "source", post["source"]
    for tag in features["tags"]:
        if tag != post["topic"]:
            yield "topic", tag
    for entity in features["entities"]:
        yield "entity", entity


def retain_windows(db, ts, ids):
    """Preserve only local features and daily totals when article bodies expire."""
    db.execute("DELETE FROM retired_reads WHERE ts<?", (ts - 365 * DAY,))
    db.execute("DELETE FROM retired_signals WHERE occurred_at<=?", (ts - 180 * DAY,))
    if not ids:
        return
    marks = ",".join("?" for _ in ids)
    first = db.execute("""SELECT max(coalesce((SELECT max(article) FROM retired_reads),0),
                            coalesce((SELECT max(article) FROM retired_signals),0))""").fetchone()[0]
    # The feed can reuse SQLite rowids after deletion. Give each retired article its own key.
    keys = {post: first+i for i, post in enumerate(ids, 1)}
    rows = db.execute(f"""SELECT r.post_id, min(r.created_at), sum(r.active_ms), p.topic, p.source
        FROM reading_sessions r JOIN posts p ON p.id=r.post_id
        WHERE r.post_id IN ({marks}) AND active_ms>0 AND created_at>=?
        GROUP BY r.post_id,(r.created_at+28800)/86400
        UNION ALL SELECT h.post_id,coalesce(h.qualified_at,h.read_at),NULL,p.topic,p.source
        FROM read_history h JOIN posts p ON p.id=h.post_id WHERE h.post_id IN ({marks})
        AND coalesce(h.qualified_at,h.read_at)>=?
        AND NOT EXISTS (SELECT 1 FROM reading_sessions r WHERE r.post_id=h.post_id AND r.active_ms>0)""",
        (*ids, ts-365*DAY, *ids, ts-365*DAY))
    db.executemany("INSERT INTO retired_reads VALUES(?,?,?,?,?)", ((keys[r[0]], *r[1:]) for r in rows))
    rows = db.execute(f"""SELECT s.*,p.title,substr(p.body,1,4000) AS body,p.topic,p.source,sc.tags_json
        FROM learning_signals s JOIN posts p ON p.id=s.post_id LEFT JOIN post_scores sc ON sc.post_id=p.id
        WHERE s.post_id IN ({marks}) AND occurred_at>?""", (*ids, ts-180*DAY))
    db.executemany("INSERT INTO retired_signals VALUES(?,?,?,?,?,?,?)",
        ((r["seq"], keys[r["post_id"]], r["occurred_at"], r["kind"], json.dumps(list(dimensions(r))), r["prior_read"], r["multiplier"]) for r in rows))


def _groups(db, rows, ts):
    for _, group in groupby(rows, key=lambda r: r["post_id"]):
        events = list(group)
        yield events, dimensions(events[0])
    retired = db.execute("SELECT * FROM retired_signals WHERE occurred_at>? ORDER BY article", (ts-180*DAY,))
    for _, group in groupby(retired, key=lambda r: r["article"]):
        events = list(group)
        yield events, json.loads(events[0]["dimensions"])


def empty_item(dimension, name):
    return dict(dimension=dimension, name=name, manual=False, basis=Counter(),
                long=0., recent=0., day=0., change=0.)


def aggregate(db, ts):
    rows = db.execute("""SELECT s.*, p.title, substr(p.body,1,4000) AS body,
        p.topic, p.source, sc.tags_json FROM learning_signals s
        JOIN posts p ON p.id=s.post_id LEFT JOIN post_scores sc ON sc.post_id=p.id
        WHERE s.occurred_at>? ORDER BY s.post_id""", (ts - 180 * DAY,))
    cutoffs = {(r["dimension"], r["name"]): r["cutoff"]
               for r in db.execute("SELECT * FROM interest_settings WHERE cutoff>0")}
    result = {}
    for events, labels in _groups(db, rows, ts):
        for dimension, name in labels:
            if not name:
                continue
            cutoff = cutoffs.get((dimension, name), 0)
            current = [e for e in events if e["seq"] > cutoff
                       and (not cutoff or e["kind"] != "reread" or (e["prior_read"] or 0) > cutoff)]
            if not current:
                continue
            item = result.setdefault((dimension, name), empty_item(dimension, name))
            parts = _points(current)
            factor = _read_factor(parts)
            for event in current:
                age = max(0, ts - event["occurred_at"]) / DAY
                kind = event["kind"]
                points = parts[kind]
                if kind in READ_KINDS:
                    points *= factor
                item["basis"][kind] += 1
                item["long"] += points * (1 - age / 180)
                item["recent"] += points * max(0, 1 - age / 14)
                item["day"] += points * max(0, 1 - age)
                if age < 28:
                    item["change"] += points if age < 14 else -points
    return result


def weight(item):
    return .6 * item["long"] + .3 * item["recent"] + .1 * item["day"]
