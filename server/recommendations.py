"""NAS-only ranking, explicit feedback and same-pool comparison."""
import json
import secrets
from collections import Counter, defaultdict, deque
from hashlib import sha256
from typing import Literal, NamedTuple

from fastapi import HTTPException
from pydantic import BaseModel, StrictBool, StrictInt, field_validator

from . import ai_scoring, signals
from .storage import database


def labels(row, scores):
    post = dict(row, tags_json=scores.get(row["id"], {}).get("tags_json"))
    return [(dim, name) for dim, name in signals.dimensions(post) if name]


def topics(keys, fallback):
    return [n for d, n in keys if d == "topic"] or [fallback]


def profile(db, ts):
    mode = signals.mode(db)
    if not mode or mode == "disabled":
        return {}
    learned = {key: min(6, signals.weight(item)) for key, item in signals.aggregate(db, ts).items()}
    reset = db.execute("SELECT baseline FROM learning_choice").fetchone()[0]
    if not reset or learned:
        for dim, name, strength in db.execute(
                "SELECT dimension,name,strength FROM interest_settings WHERE strength IS NOT NULL"):
            learned[dim, name] = 8 + strength / 10
    return learned


def blocked_targets(db, action):
    return {r[0] for r in db.execute("SELECT target FROM recommendation_feedback WHERE action=?", (action,))}


def hide_blocked_clusters(db, items):
    # A cluster summary can name a blocked source even after filtering the members.
    clusters = [p for p in items if p.get("event_cluster")]
    if not clusters:
        return
    sources = blocked_targets(db, "block_source")
    muted = blocked_targets(db, "block_topic")
    if not sources and not muted:
        return
    for item in clusters:
        members = db.execute("""SELECT p.*, s.tags_json FROM event_cluster_members m
            JOIN posts p ON p.id=m.post_id LEFT JOIN post_scores s ON p.id=s.post_id
            WHERE m.cluster_id=?""", (item["event_cluster"]["cluster_id"],))
        for member in members:
            if (member["source"] in sources or member["topic"] in muted
                    or muted.intersection(topics(signals.dimensions(member), member["topic"]))):
                del item["event_cluster"]
                break


class ArticleFeatures(NamedTuple):
    labels: tuple
    promotional: bool


class FeatureCache:
    """Per-service cache for public classification only, guarded by the feed lock."""

    def __init__(self):
        self.entries = {}

    def classify(self, rows, scores):
        # Rebuild the index, not the features. Prune removed articles and keep
        # the working set bounded even when there are more rows than slots.
        current = {}
        features = {}
        for row in rows:
            pid = row["id"]
            # Hash exactly the text window available to both local classifiers.
            body = (row["body"] or "")[:4000]
            key = (row["source"], row["topic"], row["title"], sha256(body.encode()).digest(),
                   scores.get(pid, {}).get("tags_json"))
            entry = self.entries.get(pid)
            if entry is None or entry[0] != key:
                entry = key, ArticleFeatures(
                    tuple(labels(row, scores)),
                    ai_scoring.is_promotional(row["title"] or "", body),
                )
            if len(current) < 65536:
                current[pid] = entry
            features[pid] = entry[1]
        self.entries = current
        return features


def describe(db, rows, scores, ts, features=None):
    weights = profile(db, ts)
    mode = signals.mode(db)
    seen = set()
    if mode == "active":
        seen = {r[0] for r in db.execute(
            "SELECT post_id FROM recommendation_seen WHERE ts>?", (ts - signals.DAY,))}

    corrections = {}
    if mode != "disabled":
        for action, name, created in db.execute(
                "SELECT action,target,ts FROM recommendation_feedback WHERE action IN ('more','less')"):
            age_weeks = max(0, ts - created) / (7 * signals.DAY)
            corrections[name] = round((10 if action == "more" else -10) * 0.5 ** age_weeks, 3)
    muted = blocked_targets(db, "block_topic")
    notes = {}
    for row in rows:
        pid = row["id"]
        keys = features[pid].labels if features is not None else labels(row, scores)
        matches = sorted((k for k in keys if k in weights), key=weights.get, reverse=True) if weights else []
        direct = any(d != "channel" for d, _ in matches)
        bucket = "known" if direct else "related" if matches else "new"
        names = topics(keys, row["topic"])
        if muted.intersection(names) or row["topic"] in muted:
            continue
        topic = names[0]
        sc = scores.get(pid, {})
        notes[pid] = dict(quality=ai_scoring.TIER_LABELS.get(sc.get("tier")), qualityReason=sc.get("reason"),
                          correction=corrections.get(topic, 0), bucket=bucket, topic=topic, matches=[n for _, n in matches],
                          affinity=sum(weights[k] for k in matches), seen=pid in seen, relaxed=[])
    return notes


BUCKETS = ("known", "related", "new")


def mix(ranked, notes, ratios):
    # Only the best remaining item per (source, topic) can win a slot.
    pools = {k: defaultdict(deque) for k in BUCKETS}
    by_rank = {k: deque() for k in BUCKETS}
    for rank, row in enumerate(ranked):
        note = notes[row["id"]]
        pair = row["source"], note["topic"]
        group = note["bucket"]
        pools[group][pair].append(rank)
        by_rank[group].append((rank, pair))
    only_new = not pools["known"] and not pools["related"]
    # A valid lowest rank in the preferred bucket is unbeatable. Only scan
    # all heads when a constraint forces a choice between different pairs.
    taken = bytearray(len(ranked))
    def violations(source, topic):
        return (repeated and result[-1]["source"] == source,
                need_source and source in sources, topics[topic] >= 4)

    counts = Counter()
    result = []
    for position in range(1, len(ranked)+1):
        # Largest cumulative shortfall first. Never restart counters at page boundaries.
        priority = ("new",) if only_new else sorted(BUCKETS, key=lambda k: counts[k] * 100 - position * ratios[k])
        if (position - 1) % 10 == 0:
            sources, topics = set(), Counter()
        need_source = len(sources) + 10 - ((position-1) % 10) <= 4
        repeated = len(result) >= 2 and result[-1]["source"] == result[-2]["source"]
        best = None
        for order, group in enumerate(priority):
            group_ranks = by_rank[group]
            while group_ranks and taken[group_ranks[0][0]]:
                group_ranks.popleft()
            if not group_ranks:
                continue
            rank, (source, topic) = group_ranks[0]
            if not any(violations(source, topic)):
                chosen, pair = group, (source, topic)
                best = ((False, False, False), order, rank)
                break
            for (source, topic), queue in pools[group].items():
                key = (violations(source, topic), order, queue[0])
                if best is None or key < best:
                    best, chosen, pair = key, group, (source, topic)
            if best and not any(best[0]):
                break
        relaxed_rules = best[0]
        rank = pools[chosen][pair].popleft()
        row = ranked[rank]
        taken[rank] = 1
        if not pools[chosen][pair]:
            del pools[chosen][pair]
        sources.add(pair[0])
        topics[pair[1]] += 1
        reasons = notes[row["id"]]["relaxed"]
        if chosen != priority[0]:
            reasons.append("目标分组合格候选不足")
        for relaxed, reason in zip(relaxed_rules, ("连续同源", "来源不足", "主题集中")):
            if relaxed:
                reasons.append(reason)
        result.append(row)
        counts[chosen] += 1
    return result


class Style(BaseModel):
    style: Literal["focused", "balanced", "explore", "custom"] = "balanced"
    custom: tuple[StrictInt, StrictInt, StrictInt] = (60, 25, 15)

    @field_validator("custom")
    @classmethod
    def percentages(cls, values):
        if min(values) < 0 or sum(values) != 100:
            raise ValueError("三项比例合计应为 100%")
        return values

    def ratios(self):
        presets = {"custom": self.custom, "focused": [80, 15, 5],
                   "balanced": [60, 25, 15], "explore": [40, 30, 30]}
        return dict(zip(BUCKETS, presets[self.style]))


def settings(db):
    row = db.execute("SELECT value FROM recommendation_style WHERE id=1").fetchone()
    return Style.model_validate_json(row[0]) if row else Style()


class Feedback(BaseModel):
    post_id: int
    action: Literal["block_source", "block_topic", "more", "less", "quality"]


def register(routes, directory, now):
    @routes.get("/v1/recommendations")
    def style():
        with database(directory) as db:
            return settings(db)

    @routes.put("/v1/recommendations")
    def save_style(value: Style):
        with database(directory) as db:
            db.execute("INSERT OR REPLACE INTO recommendation_style VALUES(1,?)", (value.model_dump_json(),))
        return value

    @routes.post("/v1/recommendations/seen/{post_id}")
    def seen(post_id: int):
        with database(directory) as db:
            db.execute("""INSERT OR REPLACE INTO recommendation_seen
                SELECT id,? FROM posts WHERE id=? AND EXISTS
                (SELECT 1 FROM learning_choice WHERE mode='active')""", (int(now()), post_id))
        return {}

    @routes.get("/v1/recommendations/feedback")
    def feedback():
        with database(directory) as db:
            return [dict(r) for r in db.execute("SELECT * FROM recommendation_feedback ORDER BY ts DESC,id DESC")]

    @routes.post("/v1/recommendations/feedback")
    def apply(payload: Feedback):
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            post = db.execute("""SELECT p.*,s.tags_json FROM posts p LEFT JOIN post_scores s
                ON s.post_id=p.id WHERE p.id=?""", (payload.post_id,)).fetchone()
            if not post:
                raise HTTPException(404, "文章已移除")
            if payload.action == "block_source":
                target = label = post["source"]
            elif payload.action == "quality":
                target, label = str(payload.post_id), post["title"]
            else:
                target = label = topics(signals.dimensions(post), post["topic"])[0]
                if payload.action != "block_topic":
                    db.execute("DELETE FROM recommendation_feedback WHERE target=? AND action IN ('more','less')", (target,))
            entry = db.execute("""INSERT INTO recommendation_feedback(action,target,label,ts)
                VALUES(?,?,?,?) ON CONFLICT(action,target) DO UPDATE SET ts=excluded.ts RETURNING *""",
                (payload.action, target, label, int(now()))).fetchone()
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
            return dict(entry)

    @routes.delete("/v1/recommendations/feedback/{entry_id}")
    def undo(entry_id: int):
        with database(directory) as db:
            db.execute("DELETE FROM recommendation_feedback WHERE id=?", (entry_id,))
            db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")
        return {}

    @routes.post("/v1/recommendations/comparisons")
    def freeze():
        from . import library

        ts = int(now())
        token = secrets.token_hex(12)
        with database(directory) as db:
            db.execute("BEGIN IMMEDIATE")
            groups = {}
            snapshot = db.execute("SELECT coalesce(max(id),0) FROM posts").fetchone()[0]
            personal, _ = library.load_feed_candidates(db, snapshot=snapshot, mode="recommend",
                topic=None, now_ts=ts, comparison=groups)
            groups["personal"] = personal
            items = {}
            sample = dict(version="m13.1", created=ts, pool=len(personal), groups={})
            for key, rows in groups.items():
                top = rows[:10]
                sample["groups"][key] = dict(ids=[r["id"] for r in top], count=len(top),
                    sources=len({r["source"] for r in top}), missing=10-len(top))
                for r in top:
                    items[r["id"]] = dict(id=r["id"], title=r["title"], source=r["source"],
                                           excerpt=(r["excerpt"] or r["body"] or "")[:180])
            db.execute("DELETE FROM recommendation_samples WHERE created<?", (ts-30*86400,))
            db.execute("INSERT INTO recommendation_samples VALUES(?,?,?)", (token, ts, json.dumps(sample)))
            cards = list(items.values())
            secrets.SystemRandom().shuffle(cards)
            return dict(sample=token, version=sample["version"], items=cards)

    @routes.put("/v1/recommendations/comparisons/{token}")
    def evaluate(token: str, votes: dict[str, StrictBool]):
        with database(directory) as db:
            row = db.execute("SELECT payload FROM recommendation_samples WHERE token=?", (token,)).fetchone()
            if not row:
                raise HTTPException(404, "样本已失效")
            sample = json.loads(row[0])
            groups = sample["groups"].values()
            if votes.keys() != {str(i) for group in groups for i in group["ids"]}:
                raise HTTPException(422, "请对每篇样本判读一次")
            for group in groups:
                group["worth"] = sum(votes[str(i)] for i in group["ids"])
            return sample
