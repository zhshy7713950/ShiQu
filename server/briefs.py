"""Private magazine. Only local reads, no AI jobs or notification delivery."""
from datetime import datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from . import ai_edition as daily
from . import ai_reading, ai_scoring, recommendations, signals, watches
from .storage import database

DAYS = 90
FOCUS, WATCH, HOT, DEEP, NEW = SECTIONS = ("今日重点", "关注动态", "社区热议", "深度阅读", "意外发现")


class Settings(BaseModel, strict=True, extra="forbid"):
    enabled: bool = True
    hour: int = Field(7, ge=0, le=23)
    minute: int = Field(0, ge=0, le=59)
    count: int = Field(6, ge=3, le=15)
    sections: list[str] = Field(default_factory=lambda: list(SECTIONS))

    @field_validator("sections")
    @classmethod
    def validate_sections(cls, value):
        if len(set(value)) != len(value) or set(value).difference(SECTIONS):
            raise ValueError("栏目无效")
        return value


def settings(db):
    row = db.execute("SELECT value FROM meta WHERE key='brief_settings'").fetchone()
    return Settings.model_validate_json(row[0]) if row else Settings()


def select(db, ts, config):
    if not config.sections:
        return []
    since = db.execute("SELECT max(created) FROM briefs").fetchone()[0] or ts - 86400
    candidates = db.execute(f"""SELECT p.* FROM posts p
        WHERE p.id IN ({watches.SUBSCRIBED})
        AND p.id NOT IN (SELECT post_id FROM read_history)
        AND p.topic NOT IN (SELECT topic FROM hidden_topics)
        AND p.collected BETWEEN ? AND ?
        AND NOT EXISTS (SELECT 1 FROM brief_items i WHERE i.post_id=p.id)""", (ts - 30 * 86400, ts)).fetchall()
    used = {r[0] for r in db.execute("""SELECT post_id FROM brief_items
        UNION SELECT post_id FROM daily_edition_items""")}
    events = dict(db.execute("SELECT post_id,cluster_id FROM event_cluster_members"))
    excluded = {events[i] for i in used if i in events}
    scores = {r["post_id"]: dict(r) for r in db.execute(
        "SELECT post_id,tags_json,tier,screen_status,is_candidate,total_score FROM post_scores")}
    notes = recommendations.describe(db, candidates, scores, ts)
    blocked = recommendations.blocked_targets(db, "block_source")
    hits = {r[0] for r in db.execute("""SELECT h.post_id FROM watch_hits h
        JOIN watches w ON w.id=h.watch_id WHERE NOT w.paused""")}
    pools = {s: [] for s in SECTIONS}
    for p in candidates:
        pid = p["id"]
        score = scores.get(pid, {})
        if (pid in used or events.get(pid) in excluded or pid not in notes or p["source"] in blocked
                or not (score or ai_scoring.screen_post_locally(db, p))["is_candidate"]
                or score.get("tier") in ("low", "insufficient_evidence")
                or (score.get("total_score") is not None and score["total_score"] < daily.MIN_QUALITY_SCORE)
                or not (p["title"] or "").strip()):
            continue
        note = notes[pid]
        quality = score.get("total_score") or 50
        pools[FOCUS].append((quality + note["affinity"] + note["correction"], pid))
        if pid in hits and p["collected"] > since:
            pools[WATCH].append((p["collected"], pid))
        if p["reply_count"]:
            pools[HOT].append((p["reply_count"], pid))
        minutes = daily._estimate_reading_minutes(p)
        if minutes >= 2:
            pools[DEEP].append((minutes, pid))
        if note["bucket"] == "new":
            pools[NEW].append((quality, pid))

    return assign(pools, events, config)


def assign(pools, events, config):
    """Match slots to events. Move a previous pick only to avoid an empty slot."""
    enabled = [s for s in SECTIONS if s in config.sections]
    for pool in pools.values():
        pool.sort(reverse=True)
    owners = {}
    picks = {}

    def fill(slot, visited):
        section, _ = slot
        alternatives = []
        for _, pid in pools[section]:
            event = events.get(pid, -pid)
            if event in visited:
                continue
            if event not in owners:
                owners[event] = slot
                picks[slot] = pid
                return True
            alternatives.append((event, pid))
        for event, pid in alternatives:
            if event in visited:
                continue
            visited.add(event)
            if fill(owners[event], visited):
                owners[event] = slot
                picks[slot] = pid
                return True
        return False

    first = (([FOCUS] if FOCUS in enabled else []) + enabled)[:config.count]
    order = sorted(first, key=lambda s: (s == FOCUS, len(pools[s])))
    while len(picks) < config.count:
        before = len(picks)
        for section in order:
            fill((section, len(picks)), set())
            if len(picks) == config.count:
                break
        if len(picks) == before and order == enabled:
            break
        order = enabled
    return [(s, pid) for s in SECTIONS for (name, _), pid in picks.items() if s == name]


def publish(db, day, ts, config):
    chosen = select(db, ts, config)
    issue = db.execute("INSERT INTO briefs(day,created) VALUES(?,?)", (day, ts)).lastrowid
    db.executemany("INSERT INTO brief_items VALUES(?,?,?,?)",
                   [(issue, i, s, pid) for i, (s, pid) in enumerate(chosen, 1)])


def intro(db, live, minutes):
    if not live:
        return ""
    lead = live[0]
    post = db.execute("SELECT * FROM posts WHERE id=?", (lead["post_id"],)).fetchone()
    highlight = f"本期从《{post['title'][:32]}》读起。"
    allowed = db.execute("""SELECT enabled FROM ai_settings WHERE id=1 AND NOT EXISTS
        (SELECT 1 FROM ai_task_policies WHERE feature='summary' AND mode='disabled')""").fetchone()
    if allowed and allowed[0] and ai_reading._check_source_allow_ai(db, post):
        cached = ai_reading.find_cached_result(
            db, post["id"], "summary", "zh-Hans", ai_reading.compute_content_hash(post, "summary"),
            ai_reading.SUMMARY_RULE_VERSION)
        if cached:
            summary = ai_reading._format_summary_result(cached, post)["short_summary"].strip()
            if len(summary) >= 8 and daily._CJK_RE.search(summary):
                highlight = summary[:45].rstrip("。！？") + "。"
    if len(live) > 1:
        other = live[-1]
        follow = f"也可以翻到「{other['section']}」，看看《{other['title'][:22]}》。"
    else:
        follow = "今天只有这一篇符合条件，适合留几分钟慢慢读完。"
    return (f"{highlight}{follow}本期从订阅中选出 {len(live)} 篇，预计阅读 {minutes} 分钟。"
            "每篇都附有入选理由。时间有限时可以先收藏本期，稍后按目录中的已读标记接着看。")


def first_day(local):
    return daily._archive_min_date_key(local, DAYS)


def detail(db, row, *, summary=False):
    from .library import versions
    items = []
    muted = recommendations.blocked_targets(db, "block_topic")
    blocked = recommendations.blocked_targets(db, "block_source")
    rows = db.execute(f"""SELECT p.*,i.section,r.read_at,s.tags_json,
        EXISTS({watches.SUBSCRIBED} AND e.post=p.id) AS permitted,
        p.topic IN (SELECT topic FROM hidden_topics) AS hidden,
        EXISTS(SELECT 1 FROM saves WHERE post_id=p.id) AS saved,
        EXISTS(SELECT 1 FROM likes WHERE post_id=p.id) AS liked
        FROM brief_items i LEFT JOIN posts p ON p.id=i.post_id
        LEFT JOIN post_scores s ON s.post_id=p.id
        LEFT JOIN read_history r ON r.post_id=p.id
        WHERE issue=? ORDER BY i.position""", (row["id"],))
    for p in rows:
        if p["id"] is not None and (p["hidden"] or p["source"] in blocked
                or p["topic"] in muted or (muted and muted.intersection(
                    recommendations.topics(signals.dimensions(p), p["topic"])))):
            continue
        if not p["permitted"]:
            expired = p["id"] is None
            items.append(dict(position=len(items) + 1, post_id=None, original_post_id=0,
                              article_available=False, archived_notice="正文已按保留策略清理" if expired else "来源已停用或撤权",
                              title="文章已过期" if expired else "文章不可用", source="", topic="", is_translated=False,
                              estimated_minutes=0, reason="", read_at=None, saved=False, liked=False))
            continue
        minutes = daily._estimate_reading_minutes(p)
        reason = {
            FOCUS: f"来自你订阅的「{p['source']}」，值得优先了解的{p['topic'] or '最新'}动态。",
            WATCH: "这篇新文章命中了你正在追踪的关键词。",
            HOT: f"已有 {p['reply_count']} 条回复，看看大家在讨论什么。",
            DEEP: f"约需 {minutes} 分钟，适合留一段完整时间细读。",
            NEW: f"换个角度，从「{p['topic'] or p['source']}」探索新内容。",
        }[p["section"]]
        items.append(dict(position=len(items) + 1, section=p["section"], post_id=p["id"],
                          original_post_id=p["id"], article_available=True, title=p["title"],
                          source=p["source"], topic=p["topic"] or "", link=p["link"],
                          image=daily._present_image(p["id"], p["image"]), is_translated=False,
                          estimated_minutes=minutes, reason=reason, read_at=p["read_at"],
                          saved=bool(p["saved"]), liked=bool(p["liked"]), **versions(db,p["id"])))
    label, weekday = daily._date_labels(row["day"])
    total = sum(i["estimated_minutes"] for i in items)
    result = dict(id=row["id"], date_key=row["day"], date_label=label, weekday_label=weekday,
                status="published", generation_mode="brief", published_at=row["created"],
                item_count=len(items), read_count=sum(i["read_at"] is not None for i in items),
                total_minutes=total, lead_title=items[0]["title"] if items else None,
                empty_reason="当前栏目没有可用的未读内容，试试调整栏目或订阅。")
    if not summary:
        live = [i for i in items if i["article_available"]]
        result.update(items=items, intro=intro(db, live, total))
    return result


def tick(directory, ts, *, read=False):
    local = datetime.fromtimestamp(ts, daily.TZ_CN)
    day = local.date().isoformat()
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        config = settings(db)
        row = db.execute("SELECT * FROM briefs WHERE day=?", (day,)).fetchone()
        due = max(0, config.hour * 60 + config.minute - 1)
        if config.enabled and not row and local.hour * 60 + local.minute >= due:
            publish(db, day, ts, config)
            row = db.execute("SELECT * FROM briefs WHERE day=?", (day,)).fetchone()
        if read:
            message = (f"每日北京时间 {config.hour:02}:{config.minute:02} 发布，稍后再来看看。"
                       if config.enabled else "可在栏目设置中重新开启，往期简报仍可阅读。")
            return dict(settings=config, date_key=day, today_published=bool(config.enabled and row),
                        archive_count=db.execute("SELECT count(*) FROM briefs").fetchone()[0],
                        pending_message=message,
                        edition=detail(db, row) if config.enabled and row else None)


def register(routes, directory, now):
    @routes.put("/v1/briefs/settings")
    def configure(config: Settings):
        with database(directory) as db:
            db.execute("INSERT OR REPLACE INTO meta VALUES('brief_settings',?)", (config.model_dump_json(),))
        return config

    @routes.get("/v1/briefs/today")
    def today():
        return tick(directory, int(now()), read=True)

    @routes.get("/v1/briefs")
    def archive():
        local = datetime.fromtimestamp(now(), daily.TZ_CN)
        day = local.date().isoformat()
        with database(directory) as db:
            db.execute("BEGIN")
            rows = db.execute("SELECT * FROM briefs WHERE day BETWEEN ? AND ? ORDER BY day DESC",
                              (first_day(local), day))
            return dict(days=DAYS, today_date_key=day, editions=[detail(db, r, summary=True) for r in rows])

    @routes.get("/v1/briefs/{day}")
    def archived(day: str):
        local = datetime.fromtimestamp(now(), daily.TZ_CN)
        with database(directory) as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM briefs WHERE day=?", (day,)).fetchone()
            if not row or not first_day(local) <= day <= local.date().isoformat():
                raise HTTPException(404, "该日没有简报或已超出 90 天回看范围")
            return detail(db, row)
