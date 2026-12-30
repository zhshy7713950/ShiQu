"""Disposable loopback fixture for the simulator suite. Never imported by server."""

import json
import os
import struct
import time
import zlib
from tempfile import TemporaryDirectory

import uvicorn
from fastapi import Response

from server.app import create_app
from server.auth import initialize
from server.net import FetchError, FetchResponse, safe_fetch
from server.storage import database


def fixture(directory):
    broken = False
    overrides = {"www.nasa.gov": os.getenv("SHIQU_NASA_IP")} if os.getenv("SHIQU_NASA_IP") else None

    scheduled_new = False

    def _wide_png(width=1200, height=400):
        def chunk(tag, data):
            crc = zlib.crc32(tag + data) & 0xFFFFFFFF
            return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

        row = b"\x00" + bytes(
            v for x in range(width) for v in (30 + (x * 180) // width, 90, 170)
        )
        raw = row * height
        ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 1))
            + chunk(b"IEND", b"")
        )

    wide_png = _wide_png()
    icon_png = _wide_png(32, 32)

    available=None
    def fetch(url, headers=None):
        if available is not None and url.startswith("https://www.nasa.gov") and not overrides:
            return FetchResponse(404,url,{},b"")
        if url=="https://mock-feed.example/archive.jpg":
            if not available:
                raise TimeoutError()
            return FetchResponse(200,url,{"content-type":"image/png"},wide_png)
        if url == "https://community.home-assistant.io/latest.rss":
            return FetchResponse(200, url, {}, b"""<rss version="2.0"><channel><title>Sample</title>
                <item><title>Open source</title><link>https://example.org/story</link></item>
                </channel></rss>""")
        if broken:
            return FetchResponse(200, url, {}, b"<html/>")
        if url == "https://mock-feed.example/":
            return FetchResponse(
                200,
                url,
                {"content-type": "text/html"},
                b'<html><head><link rel="apple-touch-icon" sizes="128x128" href="/logo.png"></head></html>',
            )
        if url == "https://mock-feed.example/logo.png":
            return FetchResponse(200, url, {"content-type": "image/png"}, icon_png)
        if url == "https://sched.example/rss":
            extra = (
                "<item><title>Scheduled Arrived</title><guid>s2</guid>"
                "<link>https://sched.example/post/2</link>"
                "<description>Arrived while app was closed.</description></item>"
                if scheduled_new
                else ""
            )
            return FetchResponse(
                200,
                url,
                {},
                (
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    "<rss version='2.0'><channel><title>Sched Feed</title>"
                    "<item><title>Scheduled Base</title><guid>s1</guid>"
                    "<link>https://sched.example/post/1</link>"
                    "<description>Initial scheduled item.</description></item>"
                    f"{extra}</channel></rss>"
                ).encode("utf-8"),
            )
        if url == "https://mock-feed.example/rss":
            return FetchResponse(
                200,
                url,
                {},
                (
                    b'<?xml version="1.0" encoding="UTF-8"?>'
                    b"<rss version='2.0'><channel><title>Mock Feed</title>"
                    b"<item><title>Fixture Managed Story</title><guid>fm1</guid>"
                    b"<link>https://mock-feed.example/post/1</link>"
                    b"<description>Managed from the phone.</description></item>"
                    b"</channel></rss>"
                ),
            )
        return safe_fetch(url, headers=headers, timeout=12.0, ip_overrides=overrides)

    m8_fail_segment = {"match": ""}
    m8_segment_delay = {"ms": 0}

    def mock_ai_transport(url, payload, headers):
        sys_msg = payload.get("messages", [{}])[0].get("content", "")
        msg = payload.get("messages", [{}])[-1].get("content", "")
        if m8_segment_delay["ms"] > 0 and ("SQLite 2027" in msg or "Final paragraph" in msg):
            time.sleep(m8_segment_delay["ms"] / 1000.0)
        if m8_fail_segment["match"] and m8_fail_segment["match"] in msg:
            m8_fail_segment["match"] = ""
            err_body = json.dumps({"error": {"code": "rate_limit", "message": "模拟中段限流"}}).encode("utf-8")
            return FetchResponse(429, url, {"content-type": "application/json"}, err_body)
        if msg == "Reply with OK.":
            reply = "OK"
        elif "translations" in sys_msg and "comment" in sys_msg.lower():
            parsed = json.loads(msg)
            tr = {c["id"]: f"中译评论：{c['text'][:40]}" for c in parsed.get("comments", [])}
            reply = json.dumps({"translations": tr}, ensure_ascii=False)
        elif "has_dissent" in sys_msg:
            parsed = json.loads(msg)
            cnt = parsed.get("sample_count", 0)
            reply = json.dumps(
                {
                    "summary": f"基于 {cnt} 条采样评论，读者既肯定了轻量化体验，也提出了内存和锁竞争的质疑。",
                    "has_dissent": True,
                    "viewpoints": [
                        {"stance": "support", "point": "轻量化自托管部署体验友好"},
                        {"stance": "dissent", "point": "担忧小内存 ARM 上的并发锁竞争"},
                    ],
                },
                ensure_ascii=False,
            )
        elif "dimensions" in sys_msg:
            reply = json.dumps(
                {
                    "dimensions": {"info_value": 23, "depth": 18, "credibility": 18, "novelty": 13, "utility": 9, "expression": 8},
                    "tags": ["深度解读", "实用工具"],
                    "reason": "提供可复现测试数据与明确取舍",
                },
                ensure_ascii=False,
            )
        elif "short_summary" in sys_msg:
            reply = json.dumps(
                {
                    "short_summary": "示例文章说明了 SQLite 原子迁移与代码块保留策略，并指出最终发射窗口仍待核实。",
                    "key_points": [
                        {"kind": "fact", "text": "2027 年迁移方案并未取消，保留既有数据。"},
                        {"kind": "opinion", "text": "作者认为分段对照更便于核查事实与数字。"},
                        {"kind": "speculation", "text": "具体发布时间可能随实测进度调整。"},
                    ],
                },
                ensure_ascii=False,
            )
        elif '"excerpt"' in sys_msg and msg.startswith("{"):
            parsed = json.loads(msg)
            reply = json.dumps(
                {
                    "title": f"中文译题：{parsed.get('title', '')}",
                    "excerpt": f"中文摘录：{parsed.get('excerpt', '')}",
                },
                ensure_ascii=False,
            )
        else:
            reply = f"译文：{msg}"
        body = json.dumps(
            {
                "choices": [{"message": {"content": reply}}],
                "usage": {"prompt_tokens": 24, "completion_tokens": 10},
            },
            ensure_ascii=False,
        ).encode("utf-8")
        return FetchResponse(200, url, {"content-type": "application/json"}, body)

    app = create_app(
        directory,
        demo=True,
        archives=True,
        fetch=fetch,
        background=True,
        poll_interval=1.0,
        ai_poll_interval=0.2,
        ai_transport=mock_ai_transport,
    )

    @app.post("/fixture/library")
    def library():
        with database(directory) as db:
            db.execute("DELETE FROM posts WHERE source LIKE '样本%'")
            db.execute("DELETE FROM entries")
            db.execute("DELETE FROM sources")
            db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, enabled, next_due)
                VALUES('NASA','https://www.nasa.gov/news-release/feed/','https://nasa.gov/news-release/feed','太空',7200,0,1,4102444800)"""
            )

    @app.post("/fixture/broken")
    def invalid():
        nonlocal broken
        broken = True

    initialize(directory, "tester", "Disposable-123")

    @app.post("/fixture/edit")
    def edit():
        with database(directory) as db:
            db.execute("UPDATE posts SET title='更新后的工具箱' WHERE id=12")
            db.execute("UPDATE posts SET title='更新后的家庭面板' WHERE id=24")

    fail = False
    fail_state_remaining = 0
    fail_topics_remaining = 0
    posts_down = False
    archive_fail = False

    @app.post("/fixture/posts-down")
    def posts_down_only():
        nonlocal posts_down
        posts_down = True

    offline = False
    offline_remaining = 0

    @app.post("/fixture/offline")
    def set_offline():
        nonlocal offline, offline_remaining
        offline = True
        offline_remaining = 0

    @app.post("/fixture/offline/{count}")
    def set_offline_count(count: int):
        nonlocal offline_remaining
        offline_remaining = max(0, count)

    @app.post("/fixture/online")
    def set_online():
        nonlocal offline, offline_remaining, posts_down, archive_fail
        posts_down = offline = archive_fail = False
        offline_remaining = 0

    @app.post("/fixture/schedule-push")
    def schedule_push():
        nonlocal scheduled_new
        scheduled_new = True
        with database(directory) as db:
            db.execute(
                """INSERT OR REPLACE INTO sources(name,url,canonical_url,topic,interval_sec,allow_extract,enabled,next_due)
                VALUES('SchedFeed','https://sched.example/rss','https://sched.example/rss','技术',60,0,1,0)"""
            )

    @app.post("/fixture/watch-push")
    def watch_push():
        with database(directory) as db:
            sid = db.execute("""INSERT INTO sources(name,url,canonical_url,next_due)
                VALUES('SchedFeed','https://sched.example/rss','https://sched.example/rss',4102444800)""").lastrowid
        app.state.scheduler.refresh_source(sid)

    @app.post("/fixture/reset")
    def reset():
        from server.samples import seed

        nonlocal broken, fail, fail_state_remaining, fail_topics_remaining, scheduled_new, offline, offline_remaining
        nonlocal posts_down, archive_fail
        nonlocal available
        available=None
        next(x for x in app.state.scheduler.catalog.values() if x.name=="NASA").archive=False
        next(x for x in app.state.scheduler.catalog.values() if x.name=="NASA").export=False
        broken = fail = scheduled_new = posts_down = offline = archive_fail = False
        fail_state_remaining = fail_topics_remaining = offline_remaining = 0
        m8_fail_segment["match"] = ""
        m8_segment_delay["ms"] = 0
        with database(directory) as db:
            db.execute("DELETE FROM briefs")
            db.execute("DELETE FROM meta WHERE key='brief_settings'")
            db.execute("DELETE FROM watches")
            db.execute("DELETE FROM daily_edition_items")
            db.execute("DELETE FROM daily_editions")
            db.execute("DELETE FROM event_cluster_members")
            db.execute("DELETE FROM event_clusters")
            db.execute("DELETE FROM event_split_overrides")
            db.execute("DELETE FROM post_comments")
            db.execute("DELETE FROM post_comment_sync")
            db.execute("DELETE FROM post_scores")
            db.execute("DELETE FROM retired_reads")
            db.execute("DELETE FROM retired_signals")
            db.execute("DELETE FROM ignored_visits")
            db.execute("DELETE FROM reading_sessions")
            db.execute("DELETE FROM imported_signals")
            db.execute("DELETE FROM learning_choice")
            db.execute("DELETE FROM recommendation_style")
            db.execute("DELETE FROM recommendation_feedback")
            db.execute("DELETE FROM interest_settings")
            db.execute("DELETE FROM read_history")
            db.execute("DELETE FROM likes")
            db.execute("DELETE FROM saves")
            db.execute("DELETE FROM folders")
            db.execute("DELETE FROM hidden_topics")
            db.execute("DELETE FROM ai_feedback")
            db.execute("DELETE FROM ai_routing_events")
            db.execute("DELETE FROM ai_health_state")
            db.execute("DELETE FROM ai_jobs")
            db.execute("DELETE FROM ai_results")
            db.execute("DELETE FROM ai_ledger")
            db.execute("DELETE FROM ai_alerts")
            db.execute("DELETE FROM ai_task_policies")
            for feat in ("translate", "summary", "score", "comments", "events", "edition"):
                db.execute(
                    "INSERT OR IGNORE INTO ai_task_policies(feature, mode, primary_binding_id, fallback_binding_ids, updated_at) VALUES(?, 'auto', NULL, '[]', 0)",
                    (feat,),
                )
            db.execute("DELETE FROM ai_key_models")
            db.execute("DELETE FROM ai_models")
            db.execute("DELETE FROM ai_keys")
            db.execute("DELETE FROM ai_providers")
            db.execute("UPDATE ai_settings SET enabled=0, paid_enabled=0, background_paused=0, monthly_budget_micro_yuan=10000000, daily_request_limit=NULL, daily_token_limit=NULL WHERE id=1")
            db.execute("DELETE FROM entries")
            db.execute("DELETE FROM posts")
            db.execute("DELETE FROM sources")
            # Keep NASA far in the future during UI fixture resets so background tick won't interfere
            db.execute(
                """INSERT INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, enabled, next_due)
                VALUES('NASA','https://www.nasa.gov/news-release/feed/','https://nasa.gov/news-release/feed','太空',7200,0,1,4102444800)"""
            )
            seed(db)

    @app.post("/fixture/reading-link")
    def reading_link():
        with database(directory) as db:
            db.execute("UPDATE posts SET link='http://127.0.0.1:8766/healthz' WHERE id=25")

    @app.post("/fixture/m14")
    def discovery(count: int = 25):
        with database(directory) as db:
            for pid, topic in enumerate("技术 科技 社区 太空 在路上 见闻 设计 讨论 工具 旅行 宝藏网站 家庭实验室 人文 生活 动手做 科学 城市观察 城市漫步".split(), 1):
                db.execute("UPDATE posts SET topic=?,reply_count=? WHERE id=?", (topic, pid if pid <= 4 else None, pid))

            db.execute("""INSERT INTO entries(source,guid,post,source_id)
                SELECT 'NASA',id,id,(SELECT id FROM sources WHERE name='NASA') FROM posts WHERE id<=?""", (count,))

    @app.post("/fixture/m13-local")
    def local_article():
        with database(directory) as db:
            db.execute("""UPDATE posts SET title='SQLite 如何处理并发读取？',
                body='在写入事务尚未提交时，另一个连接仍能读取提交前的数据。对比两组实验，观察读写行为。',
                topic='技术', post_kind='article', reply_count=NULL WHERE id=24""")

    @app.post("/fixture/m8-fail-next-segment")
    def m8_fail_next():
        m8_fail_segment["match"] = "Final paragraph"

    @app.post("/fixture/m8-segment-delay/{ms}")
    def m8_set_segment_delay(ms: int):
        m8_segment_delay["ms"] = max(0, min(int(ms), 5000))

    @app.post("/fixture/m8-reset-health")
    def m8_reset_health():
        with database(directory) as db:
            db.execute("DELETE FROM ai_health_state")

    def _m10_keys():
        from server.ai_edition import beijing_date_key

        now_ts = int(time.time())
        return (
            now_ts,
            beijing_date_key(now_ts),
            beijing_date_key(now_ts - 86400),
            beijing_date_key(now_ts - 2 * 86400),
        )

    @app.post("/fixture/m17")
    def seed_brief():
        ts, _, yesterday, _ = _m10_keys()
        with database(directory) as db:
            db.execute("DELETE FROM briefs")
            db.execute("INSERT OR REPLACE INTO meta VALUES('brief_settings',?)", ('{"hour":0}',))
            db.execute("UPDATE posts SET source='NASA',collected=? WHERE id<=25", (ts,))
            issue = db.execute("INSERT INTO briefs(day,created) VALUES(?,?)", (yesterday, ts-86400)).lastrowid
            db.execute("INSERT INTO brief_items VALUES(?,1,'意外发现',1)", (issue,))
            db.execute("""INSERT INTO entries(source,guid,post,source_id)
                SELECT 'NASA',id,id,(SELECT id FROM sources WHERE name='NASA') FROM posts WHERE id<=25""")

    @app.post("/fixture/m10-seed")
    def seed_m10():
        nonlocal archive_fail
        archive_fail = False
        from server import ai_reading

        ts, today_key, yesterday_key, two_days_ago_key = _m10_keys()
        with database(directory) as db:
            db.execute("DELETE FROM daily_edition_items")
            db.execute("DELETE FROM daily_editions")
            db.execute("DELETE FROM event_cluster_members WHERE cluster_id=601")
            db.execute("DELETE FROM event_clusters WHERE id=601")
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(
                    71, 'Sunset from the coastal train',
                    '坐了四个小时的慢车，最喜欢的却是过桥这十几秒。海面、夕阳，还有一列橘红的小火车。\n\n站长指了指山坡上的小路，沿着它走到尽头，能看到整座桥。',
                    'Lin Yu', 'Coast Notes', '在路上', ?, ?, '/v1/wide.png', 'https://www.nasa.gov/',
                    'https://example.org/m10-71', '沿着站长指的小路，找到拍下整座桥的角度。',
                    'full', '', '[]', 'article'
                )""",
                (ts - 1800, ts - 1800),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(
                    72, 'A world of radio on one map',
                    '转动地球，点亮一座城市，就能听到当地的声音。在深夜的厨房听完了一整场里斯本的爵士节目。',
                    '波段漫游', 'Show HN', '宝藏网站', ?, ?, NULL, 'https://www.nasa.gov/',
                    'https://example.org/m10-72', '从一张地图出发，听见城市日常的声音。',
                    'full', '', '[]', 'article'
                )""",
                (ts - 2400, ts - 2400),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(
                    73, '把闲置的 Kindle 改成桌面天气站',
                    '翻出抽屉里吃灰三年的 Kindle，花了一个周末，把它改成了不用一直插电的天气站。',
                    '阿木同学', 'V2EX', '动手做', ?, ?, '/v1/wide.png', 'https://www.nasa.gov/',
                    'https://example.org/m10-73', '利用墨水屏的低功耗，给旧设备一个新用途。',
                    'full', '', '[]', 'article'
                )""",
                (ts - 3000, ts - 3000),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(
                    74, '你的 NAS 上，有哪些舍不得删的小工具？',
                    '一个自动把家人发来的照片按月份归档的小脚本，跑了三年，几乎没管过它。',
                    '小周', 'V2EX', '家庭实验室', ?, ?, NULL, 'https://www.nasa.gov/',
                    'https://example.org/m10-74', '三种家人真的会用到的家庭服务器小工具。',
                    'full', '', '[]', 'discussion'
                )""",
                (ts - 3600, ts - 3600),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(
                    75, 'Hands-on: small-town radio discovery',
                    '试用手记：小城电台也能直接按城市名称搜到了。',
                    'CityWeekly', '城市周刊', '见闻', ?, ?, NULL, 'https://www.nasa.gov/',
                    'https://example.org/m10-75', '小城电台搜索实测体验。',
                    'full', '', '[]', 'article'
                )""",
                (ts - 2500, ts - 2500),
            )
            for pid, orig_t, tr_t in (
                (71, "Sunset from the coastal train", "沿海慢车，去看一场落进海里的日落"),
                (72, "A world of radio on one map", "把全世界的电台装进一张地图"),
            ):
                prow = db.execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
                thash = ai_reading.compute_content_hash(prow, "title_translate")
                db.execute(
                    """INSERT OR REPLACE INTO ai_results(
                        id, post_id, task_type, target_lang, content_hash, rule_version,
                        source_text, result_text, result_json, status, total_segments, completed_segments,
                        input_basis, provider_name, model_id, ledger_id, created_at, updated_at
                    ) VALUES(?, ?, 'title_translate', 'zh-Hans', ?, 'title_v1',
                        ?, ?, ?, 'ready', 1, 1, 'title', '火山模拟M10', 'doubao-m10-free', NULL, ?, ?)""",
                    (
                        900 + pid,
                        pid,
                        thash,
                        orig_t,
                        tr_t,
                        json.dumps({"original_title": orig_t, "translated_title": tr_t}, ensure_ascii=False),
                        ts,
                        ts,
                    ),
                )
            db.execute(
                """INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, rule_version, created_at, updated_at)
                VALUES(601, '电台地图新增城市搜索', '同一次更新的发布与实测视角', 72, 'ai', 72, 'event_v1', ?, ?)""",
                (ts, ts),
            )
            db.execute(
                "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(601, 72, '公告', 0, ?)",
                (ts,),
            )
            db.execute(
                "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(601, 75, '评测', 1, ?)",
                (ts,),
            )

            # Today's published edition (4 items)
            db.execute(
                """INSERT INTO daily_editions(
                    id, date_key, status, generation_mode, fallback_note, empty_reason,
                    window_hours, backfilled, rule_version, provider_name, model_id,
                    selection_stats_json, candidates_json, published_at, created_at, updated_at
                ) VALUES(801, ?, 'published', 'ai', '', '', 24, 0, 'edition_v1', '火山模拟M10', 'doubao-m10-free', '{}', '[]', ?, ?, ?)""",
                (today_key, ts, ts, ts),
            )
            db.executemany(
                """INSERT INTO daily_edition_items(
                    edition_id, position, post_id, original_post_id, title, translated_title,
                    source, topic, link, discussion_url, image, published, estimated_minutes,
                    reason, reason_source, score_snapshot, tier_snapshot, created_at
                ) VALUES(801, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'ai', ?, 'top_candidate', ?)""",
                [
                    (1, 71, 71, "Sunset from the coastal train", "沿海慢车，去看一场落进海里的日落", "Coast Notes", "在路上", "https://www.nasa.gov/", "/v1/wide.png", ts - 1800, 6, "沿着站长指的小路，找到拍下整座桥的角度。", 92, ts),
                    (2, 72, 72, "A world of radio on one map", "把全世界的电台装进一张地图", "Show HN", "宝藏网站", "https://www.nasa.gov/", None, ts - 2400, 2, "从一张地图出发，听见城市日常的声音。", 89, ts),
                    (3, 73, 73, "把闲置的 Kindle 改成桌面天气站", None, "V2EX", "动手做", "https://www.nasa.gov/", "/v1/wide.png", ts - 3000, 4, "利用墨水屏的低功耗，给旧设备一个新用途。", 86, ts),
                    (4, 74, 74, "你的 NAS 上，有哪些舍不得删的小工具？", None, "V2EX", "家庭实验室", "https://www.nasa.gov/", None, ts - 3600, 3, "三种家人真的会用到的家庭服务器小工具。", 84, ts),
                ],
            )

            # Yesterday's archive (1 expired index + 1 live article)
            db.execute(
                """INSERT INTO daily_editions(
                    id, date_key, status, generation_mode, fallback_note, empty_reason,
                    window_hours, backfilled, rule_version, provider_name, model_id,
                    selection_stats_json, candidates_json, published_at, created_at, updated_at
                ) VALUES(802, ?, 'published', 'ai', '', '', 24, 0, 'edition_v1', '火山模拟M10', 'doubao-m10-free', '{}', '[]', ?, ?, ?)""",
                (yesterday_key, ts - 86400, ts - 86400, ts - 86400),
            )
            db.executemany(
                """INSERT INTO daily_edition_items(
                    edition_id, position, post_id, original_post_id, title, translated_title,
                    source, topic, link, discussion_url, image, published, estimated_minutes,
                    reason, reason_source, score_snapshot, tier_snapshot, created_at
                ) VALUES(802, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'ai', ?, 'recommended', ?)""",
                [
                    (1, None, 9901, "往期已清理文章索引样本", None, "Coast Notes", "在路上", "https://www.nasa.gov/", None, ts - 90000, 4, "原文已超过保留期，保留索引与原站入口。", 85, ts - 86400),
                    (2, 73, 73, "把闲置的 Kindle 改成桌面天气站", None, "V2EX", "动手做", "https://www.nasa.gov/", "/v1/wide.png", ts - 3000, 4, "利用墨水屏的低功耗，给旧设备一个新用途。", 86, ts - 86400),
                ],
            )

            # Two days ago archive (uncached date for weak-network failure guard test)
            db.execute(
                """INSERT INTO daily_editions(
                    id, date_key, status, generation_mode, fallback_note, empty_reason,
                    window_hours, backfilled, rule_version, provider_name, model_id,
                    selection_stats_json, candidates_json, published_at, created_at, updated_at
                ) VALUES(803, ?, 'published', 'local_rule', '本地规则生成', '', 24, 0, 'edition_v1', '', '', '{}', '[]', ?, ?, ?)""",
                (two_days_ago_key, ts - 2 * 86400, ts - 2 * 86400, ts - 2 * 86400),
            )
            db.execute(
                """INSERT INTO daily_edition_items(
                    edition_id, position, post_id, original_post_id, title, translated_title,
                    source, topic, link, discussion_url, image, published, estimated_minutes,
                    reason, reason_source, score_snapshot, tier_snapshot, created_at
                ) VALUES(803, 1, 74, 74, '前日精选：极简备份实践', NULL, 'V2EX', '家庭实验室',
                    'https://www.nasa.gov/', NULL, NULL, ?, 3, '用于弱网回看保护验证。', 'local_rule', 80, 'recommended', ?)""",
                (ts - 2 * 86400, ts - 2 * 86400),
            )

    @app.post("/fixture/m10-bad-image")
    def m10_bad_image():
        _, today_key, _, _ = _m10_keys()
        with database(directory) as db:
            db.execute("UPDATE posts SET image='/v1/m10-bad-cover.png' WHERE id=71")
            db.execute(
                """UPDATE daily_edition_items SET image='/v1/m10-bad-cover.png'
                WHERE position=1 AND edition_id=(SELECT id FROM daily_editions WHERE date_key=?)""",
                (today_key,),
            )

    @app.post("/fixture/m10-noimage")
    def m10_noimage():
        _, today_key, _, _ = _m10_keys()
        with database(directory) as db:
            db.execute("UPDATE posts SET image=NULL WHERE id=71")
            db.execute(
                """UPDATE daily_edition_items SET image=NULL
                WHERE position=1 AND edition_id=(SELECT id FROM daily_editions WHERE date_key=?)""",
                (today_key,),
            )

    @app.post("/fixture/m10-empty")
    def m10_empty():
        ts, today_key, _, _ = _m10_keys()
        with database(directory) as db:
            row = db.execute("SELECT id FROM daily_editions WHERE date_key=?", (today_key,)).fetchone()
            if row:
                db.execute("DELETE FROM daily_edition_items WHERE edition_id=?", (row["id"],))
                db.execute(
                    """UPDATE daily_editions SET status='published', generation_mode='local_rule',
                    empty_reason='今日候选文章暂未达到精选标准，已留空不凑数。', updated_at=? WHERE id=?""",
                    (ts, row["id"]),
                )
            else:
                db.execute(
                    """INSERT INTO daily_editions(
                        date_key, status, generation_mode, fallback_note, empty_reason,
                        window_hours, backfilled, rule_version, provider_name, model_id,
                        selection_stats_json, candidates_json, published_at, created_at, updated_at
                    ) VALUES(?, 'published', 'local_rule', '', '今日候选文章暂未达到精选标准，已留空不凑数。', 24, 0, 'edition_v1', '', '', '{}', '[]', ?, ?, ?)""",
                    (today_key, ts, ts, ts),
                )

    @app.post("/fixture/m10-archive-fail")
    def m10_archive_fail():
        nonlocal archive_fail
        archive_fail = True

    @app.post("/fixture/m10-fallback")
    def m10_fallback():
        nonlocal archive_fail
        archive_fail = False
        from server import ai_reading

        ts, today_key, _, _ = _m10_keys()
        with database(directory) as db:
            db.execute(
                "UPDATE ai_settings SET enabled=0, paid_enabled=0, background_paused=0, updated_at=? WHERE id=1",
                (ts,),
            )
            db.execute(
                """INSERT OR REPLACE INTO sources(id, name, url, canonical_url, topic, interval_sec, allow_extract, allow_ai, comment_policy, comment_policy_note, enabled, next_due)
                VALUES(91, 'Hacker News', 'https://hn.algolia.com/api/v1/search?tags=front_page', 'https://hn.algolia.com/api/v1/search?tags=front_page', '社区', 1800, 0, 1, 'read_and_ai', 'HN 官方公开接口，允许阅读与按需翻译总结', 1, 4102444800)"""
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind, discussion_url, reply_count
                ) VALUES(
                    76, 'Offline-first RSS readers in 2026',
                    'Even with AI disabled, cached title translations and authorized original comments stay completely readable.',
                    'alice', 'Hacker News', '社区', ?, ?, NULL, 'https://www.nasa.gov/',
                    'https://example.org/m10-76', 'Local fallback reading experience.',
                    'full', '', '[]', 'article', 'https://news.ycombinator.com/item?id=76001', 12
                )""",
                (ts - 1200, ts - 1200),
            )
            db.execute(
                "INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url, reply_count) VALUES('Hacker News', '76001', 76, 91, 'Hacker News', 'https://news.ycombinator.com/item?id=76001', 12)"
            )
            p76 = db.execute("SELECT * FROM posts WHERE id=76").fetchone()
            t76_hash = ai_reading.compute_content_hash(p76, "title_translate")
            db.execute(
                """INSERT OR REPLACE INTO ai_results(
                    id, post_id, task_type, target_lang, content_hash, rule_version,
                    source_text, result_text, result_json, status, total_segments, completed_segments,
                    input_basis, provider_name, model_id, ledger_id, created_at, updated_at
                ) VALUES(976, 76, 'title_translate', 'zh-Hans', ?, 'title_v1',
                    'Offline-first RSS readers in 2026', '本地降级下的缓存译题样本', ?, 'ready', 1, 1,
                    'title', '火山模拟M10', 'doubao-m10-free', NULL, ?, ?)""",
                (
                    t76_hash,
                    json.dumps(
                        {
                            "original_title": "Offline-first RSS readers in 2026",
                            "translated_title": "本地降级下的缓存译题样本",
                        },
                        ensure_ascii=False,
                    ),
                    ts,
                    ts,
                ),
            )
            db.execute("DELETE FROM post_comments WHERE post_id=76")
            db.execute(
                """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, likes, signal_kind, selection_reason, fetched_at)
                VALUES(76, 'hacker_news', 'Hacker News', 'c7601', 'alice', 'Cached translations and original comments remain readable even when AI is turned off.', 'https://news.ycombinator.com/item?id=7601', NULL, 'local_selected', '本地选取（信息密度较高）', ?)""",
                (ts,),
            )
            db.execute(
                """INSERT OR REPLACE INTO post_comment_sync(post_id, status, policy, policy_note, source_platform, discussion_url, total_sampled, displayed_count, signal_mode, error_message, fetched_at)
                VALUES(76, 'ready', 'read_and_ai', 'HN 官方公开接口', 'hacker_news', 'https://news.ycombinator.com/item?id=76001', 1, 1, 'local_selected', '', ?)""",
                (ts,),
            )
            row = db.execute("SELECT id FROM daily_editions WHERE date_key=?", (today_key,)).fetchone()
            if row:
                ed_id = row["id"]
                db.execute("DELETE FROM daily_edition_items WHERE edition_id=?", (ed_id,))
                db.execute(
                    """UPDATE daily_editions SET status='published', generation_mode='local_rule',
                    fallback_note='AI 功能已关闭，使用本地规则生成今日精选', empty_reason='',
                    provider_name='', model_id='', updated_at=? WHERE id=?""",
                    (ts, ed_id),
                )
            else:
                cur = db.execute(
                    """INSERT INTO daily_editions(
                        date_key, status, generation_mode, fallback_note, empty_reason,
                        window_hours, backfilled, rule_version, provider_name, model_id,
                        selection_stats_json, candidates_json, published_at, created_at, updated_at
                    ) VALUES(?, 'published', 'local_rule', 'AI 功能已关闭，使用本地规则生成今日精选', '', 24, 0, 'edition_v1', '', '', '{}', '[]', ?, ?, ?)""",
                    (today_key, ts, ts, ts),
                )
                ed_id = cur.lastrowid
            db.execute(
                """INSERT INTO daily_edition_items(
                    edition_id, position, post_id, original_post_id, title, translated_title,
                    source, topic, link, discussion_url, image, published, estimated_minutes,
                    reason, reason_source, score_snapshot, tier_snapshot, created_at
                ) VALUES(?, 1, 76, 76, 'Offline-first RSS readers in 2026', '本地降级下的缓存译题样本',
                    'Hacker News', '社区', 'https://www.nasa.gov/', 'https://news.ycombinator.com/item?id=76001',
                    NULL, ?, 3, '本地规则按质量分与来源多样性自动选出。', 'local_rule', 82, 'recommended', ?)""",
                (ed_id, ts - 1200, ts),
            )

    @app.post("/fixture/m9-seed")
    def seed_m9():
        ts = 1798252000
        with database(directory) as db:
            db.execute("DELETE FROM event_cluster_members")
            db.execute("DELETE FROM event_clusters")
            db.execute("DELETE FROM event_split_overrides")
            db.execute("DELETE FROM post_comments")
            db.execute("DELETE FROM post_comment_sync")
            db.execute("DELETE FROM post_scores")
            db.execute("DELETE FROM feed_snapshots")
            db.execute(
                "UPDATE ai_settings SET enabled=1, paid_enabled=0, background_paused=0, updated_at=? WHERE id=1",
                (ts,),
            )
            # Ensure a mock AI model is ready if m8-seed was not called first
            from server.ai import _encrypt_secret, _ensure_master_key

            mk = _ensure_master_key(directory)
            if not db.execute("SELECT 1 FROM ai_providers WHERE id=910").fetchone():
                db.execute(
                    "INSERT INTO ai_providers(id, name, kind, base_url, enabled, priority, created_at, updated_at) VALUES(910, '火山模拟M9', 'volcengine', 'https://ark.example/api/v3', 1, 10, ?, ?)",
                    (ts, ts),
                )
                ct, nonce, tag, mk_id, fp = _encrypt_secret(mk, "SYNTH-M9-UI-KEY", 910, 910, 1)
                db.execute(
                    """INSERT INTO ai_keys(
                        id, provider_id, name, secret_ciphertext, secret_nonce, secret_tag,
                        secret_key_id, secret_fingerprint, key_version, quota_group, enabled, priority, created_at, updated_at
                    ) VALUES(910, 910, 'Key1', ?, ?, ?, ?, ?, 1, '', 1, 10, ?, ?)""",
                    (ct, nonce, tag, mk_id, fp, ts, ts),
                )
                db.execute(
                    """INSERT INTO ai_models(
                        id, provider_id, model_id, display_name, is_endpoint, capabilities,
                        pricing_tier, enabled, priority, created_at, updated_at
                    ) VALUES(910, 910, 'doubao-m9-free', '豆包M9免费', 0, '["comments","events","full_translate","score","summary","title_translate","translate"]', 'free_verified', 1, 10, ?, ?)""",
                    (ts, ts),
                )
                db.execute(
                    "INSERT INTO ai_key_models(id, key_id, model_id, enabled, priority, created_at, updated_at) VALUES(910, 910, 910, 1, 10, ?, ?)",
                    (ts, ts),
                )
            # Sources for HN (read_and_ai), Lobsters (read_only), V2EX (none)
            db.execute(
                """INSERT OR REPLACE INTO sources(id, name, url, canonical_url, topic, interval_sec, allow_extract, allow_ai, comment_policy, comment_policy_note, enabled, next_due)
                VALUES(91, 'Hacker News', 'https://hn.algolia.com/api/v1/search?tags=front_page', 'https://hn.algolia.com/api/v1/search?tags=front_page', '社区', 1800, 0, 1, 'read_and_ai', 'HN 官方公开接口，允许阅读与按需翻译总结', 1, 4102444800)"""
            )
            db.execute(
                """INSERT OR REPLACE INTO sources(id, name, url, canonical_url, topic, interval_sec, allow_extract, allow_ai, comment_policy, comment_policy_note, enabled, next_due)
                VALUES(92, 'Lobsters', 'https://lobste.rs/hottest.json', 'https://lobste.rs/hottest.json', '社区', 1800, 0, 1, 'read_only', 'Lobsters 仅允许展示原评论，不发 AI', 1, 4102444800)"""
            )
            # Posts 61 & 62: Event cluster pair (lead 61 + secondary 62)
            db.execute(
                """INSERT OR REPLACE INTO posts(id, title, body, author, source, topic, published, collected, link, canonical_url, discussion_url, post_kind, content_kind, reply_count)
                VALUES(61, 'Radio Globe adds city search update', 'Radio Globe launched instant city search across thousands of live local stations.', 'Alice', 'Hacker News', '工具', ?, ?, 'https://www.nasa.gov/', 'https://example.org/rg-61', 'https://news.ycombinator.com/item?id=61001', 'article', 'full', 42)""",
                (ts, ts),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(id, title, body, author, source, topic, published, collected, link, canonical_url, discussion_url, post_kind, content_kind, reply_count)
                VALUES(62, 'Hands-on review: Radio Globe city search', 'Testing small-town radio discovery after the new city search release.', 'Bob', 'CityWeekly', '见闻', ?, ?, 'https://www.nasa.gov/', 'https://example.org/rg-62', NULL, 'article', 'full', NULL)""",
                (ts - 600, ts - 600),
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(id, title, body, author, source, topic, published, collected, link, canonical_url, discussion_url, post_kind, content_kind, reply_count)
                VALUES(63, '限时优惠码 PROMO99 推广广告', '领券立即下单购买云主机活动。', 'AdBot', 'AdFeed', '见闻', ?, ?, 'https://www.nasa.gov/', 'https://example.org/ad-63', NULL, 'article', 'summary', NULL)""",
                (ts - 300, ts - 300),
            )
            db.execute(
                "INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url, reply_count) VALUES('Hacker News', '61001', 61, 91, 'Hacker News', 'https://news.ycombinator.com/item?id=61001', 42)"
            )
            # Pre-seed score for 61 (top_candidate, 89, 2 tags) and 63 (low promo, 20)
            from server import ai_reading
            from server.ai_scoring import _compute_score_hash

            p61 = db.execute("SELECT * FROM posts WHERE id=61").fetchone()
            t61_hash = ai_reading.compute_content_hash(p61, "title_translate")
            db.execute(
                """INSERT OR REPLACE INTO ai_results(
                    id, post_id, task_type, target_lang, content_hash, rule_version,
                    source_text, result_text, result_json, status, total_segments, completed_segments,
                    input_basis, provider_name, model_id, ledger_id, created_at, updated_at
                ) VALUES(961, 61, 'title_translate', 'zh-Hans', ?, 'title_v1',
                    'Radio Globe adds city search update', 'Radio Globe 新增城市搜索功能', ?, 'ready', 1, 1,
                    'title', '火山模拟M9', 'doubao-m9-free', NULL, ?, ?)""",
                (
                    t61_hash,
                    json.dumps(
                        {
                            "original_title": "Radio Globe adds city search update",
                            "translated_title": "Radio Globe 新增城市搜索功能",
                        },
                        ensure_ascii=False,
                    ),
                    ts,
                    ts,
                ),
            )
            db.execute(
                """INSERT OR REPLACE INTO post_scores(
                    post_id, content_hash, rule_version, screen_status, screen_reason,
                    is_candidate, source_kind, total_score, tier,
                    dim_info_value, dim_depth, dim_credibility, dim_novelty, dim_utility, dim_expression,
                    tags_json, reason, evidence_note, provider_name, model_id, created_at, updated_at
                ) VALUES(61, ?, 'score_v1', 'candidate', '通过本地初筛', 1, 'ai', 89, 'top_candidate',
                    23, 18, 18, 13, 9, 8, '["实用工具","深度解读"]', '功能明确且具备实测细节', '基于全文评估', '火山模拟M9', 'doubao-m9-free', ?, ?)""",
                (_compute_score_hash(p61), ts, ts),
            )
            db.execute(
                """INSERT OR REPLACE INTO post_scores(
                    post_id, content_hash, rule_version, screen_status, screen_reason,
                    is_candidate, source_kind, total_score, tier,
                    tags_json, reason, evidence_note, provider_name, model_id, created_at, updated_at
                ) VALUES(63, 'ad63', 'score_v1', 'filtered_promo', '命中推广关键词', 0, 'local', 20, 'low',
                    '["推广"]', '命中推广关键词，仅在最新与搜索可见', '本地初筛', 'local', 'local-rule', ?, ?)""",
                (ts, ts),
            )
            # Event cluster linking 61 and 62
            db.execute(
                """INSERT INTO event_clusters(id, title, summary, lead_post_id, method, window_hours, rule_version, created_at, updated_at)
                VALUES(501, 'Radio Globe 新增城市搜索', '同一更新的发布与实测报道', 61, 'ai', 72, 'event_v1', ?, ?)""",
                (ts, ts),
            )
            db.execute(
                "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(501, 61, '公告', 0, ?)",
                (ts,),
            )
            db.execute(
                "INSERT INTO event_cluster_members(cluster_id, post_id, angle, position, added_at) VALUES(501, 62, '评测', 1, ?)",
                (ts,),
            )
            # Pre-seed authorized HN comments for post 61 (likes=NULL -> hidden in UI)
            db.execute(
                """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, likes, signal_kind, selection_reason, fetched_at)
                VALUES(61, 'hacker_news', 'Hacker News', 'c6101', 'alice', 'Instant city search works surprisingly smoothly on mobile browsers.', 'https://news.ycombinator.com/item?id=6101', NULL, 'local_selected', '本地选取（信息密度较高）', ?)""",
                (ts,),
            )
            db.execute(
                """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, likes, signal_kind, selection_reason, fetched_at)
                VALUES(61, 'hacker_news', 'Hacker News', 'c6102', 'bob', 'However, duplicate city names still need region filtering to avoid confusion.', 'https://news.ycombinator.com/item?id=6102', NULL, 'local_selected', '本地选取（呈现不同意见）', ?)""",
                (ts,),
            )
            db.execute(
                """INSERT INTO post_comments(post_id, source_platform, source_name, external_id, author, body, url, likes, signal_kind, selection_reason, fetched_at)
                VALUES(61, 'hacker_news', 'Hacker News', 'c6103', 'carol', 'Nice lightweight alternative to heavy streaming apps.', 'https://news.ycombinator.com/item?id=6103', NULL, 'local_selected', '本地选取（信息密度较高）', ?)""",
                (ts,),
            )
            db.execute(
                """INSERT INTO post_comment_sync(post_id, status, policy, policy_note, source_platform, discussion_url, total_sampled, displayed_count, signal_mode, error_message, fetched_at)
                VALUES(61, 'ready', 'read_and_ai', 'HN 官方公开接口', 'hacker_news', 'https://news.ycombinator.com/item?id=61001', 3, 3, 'local_selected', '', ?)""",
                (ts,),
            )

    @app.post("/fixture/m8-seed")
    def seed_m8():
        from server import ai_reading
        from server.ai import _encrypt_secret, _ensure_master_key

        master_key = _ensure_master_key(directory)
        ts = 1798251000
        long_blocks = [
            {"type": "heading", "level": 2, "text": "Schema Safety"},
            {
                "type": "paragraph",
                "text": "SQLite 2027 migration keeps existing data intact while upgrading tables atomically. The upgrade pipeline validates schema_migrations checksums before committing, isolates backup snapshots from active WAL writes, and refuses to overwrite any existing data directory during recovery drills.",
                "links": [
                    {"text": "Official Docs", "url": "https://www.nasa.gov/"},
                    {"text": "Astronomy Picture of the Day", "url": "https://www.nasa.gov/"},
                    {"text": "Jean-Francois Millet", "url": "https://www.nasa.gov/"},
                    {"text": "Starry Night Gallery", "url": "https://www.nasa.gov/"},
                    {"text": "Milky Way Archive", "url": "https://www.nasa.gov/"},
                    {"text": "NASA Science Activation", "url": "https://www.nasa.gov/"},
                    {"text": "Yale University Art Gallery", "url": "https://www.nasa.gov/"},
                    {"text": "Michigan Tech University", "url": "https://www.nasa.gov/"},
                ],
            },
            {"type": "image", "url": "https://mock-feed.example/logo.png", "alt": "Coast diagram"},
            {"type": "code", "language": "python", "text": "def migrate():\n    return 'ok'"},
            {"type": "paragraph", "text": "Final paragraph confirming rollback safety and zero data loss."},
        ]
        with database(directory) as db:
            db.execute(
                "UPDATE ai_settings SET enabled=1, paid_enabled=0, background_paused=0, updated_at=? WHERE id=1",
                (ts,),
            )
            db.execute(
                "INSERT INTO ai_providers(id, name, kind, base_url, enabled, priority, created_at, updated_at) VALUES(910, '火山模拟M8', 'volcengine', 'https://ark.example/api/v3', 1, 10, ?, ?)",
                (ts, ts),
            )
            ct, nonce, tag, mk_id, fp = _encrypt_secret(master_key, "SYNTH-M8-UI-KEY", 910, 910, 1)
            db.execute(
                """INSERT INTO ai_keys(
                    id, provider_id, name, secret_ciphertext, secret_nonce, secret_tag,
                    secret_key_id, secret_fingerprint, key_version, quota_group, enabled, priority, created_at, updated_at
                ) VALUES(910, 910, 'Key1', ?, ?, ?, ?, ?, 1, '', 1, 10, ?, ?)""",
                (ct, nonce, tag, mk_id, fp, ts, ts),
            )
            db.execute(
                """INSERT INTO ai_models(
                    id, provider_id, model_id, display_name, is_endpoint, capabilities,
                    pricing_tier, enabled, priority, created_at, updated_at
                ) VALUES(910, 910, 'doubao-m8-free', '豆包M8免费', 0, '["full_translate","summary","title_translate","translate"]', 'free_verified', 1, 10, ?, ?)""",
                (ts, ts),
            )
            db.execute(
                "INSERT INTO ai_key_models(id, key_id, model_id, enabled, priority, created_at, updated_at) VALUES(910, 910, 910, 1, 10, ?, ?)",
                (ts, ts),
            )
            db.execute(
                """INSERT OR REPLACE INTO ai_task_policies(feature, mode, primary_binding_id, fallback_binding_ids, updated_at)
                VALUES('translate', 'no_fallback', 910, '[]', ?)""",
                (ts,),
            )
            # Post 40: Long bilingual foreign article with heading, link, image, code, and paragraphs
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(40, 'Atomic SQLite Upgrades in Practice', ?, 'Alice', 'EngBlog', '技术', 1798250900, 1798250900, NULL,
                    'https://www.nasa.gov/', 'https://example.org/sqlite-40',
                    'How to run atomic schema upgrades without losing reading history.',
                    'full', '', ?, 'article')""",
                (
                    "SQLite 2027 migration keeps existing data intact.\n\nFinal paragraph confirming rollback safety and zero data loss.",
                    json.dumps(long_blocks, ensure_ascii=False),
                ),
            )
            # Pre-seed an auto-translated title result with real content hash so is_stale starts false
            post40 = db.execute("SELECT * FROM posts WHERE id=40").fetchone()
            title_hash = ai_reading.compute_content_hash(post40, "title_translate")
            title_json = json.dumps(
                {
                    "original_title": "Atomic SQLite Upgrades in Practice",
                    "translated_title": "实战中的 SQLite 原子升级",
                    "original_excerpt": "How to run atomic schema upgrades without losing reading history.",
                    "translated_excerpt": "如何在不丢失阅读历史的情况下完成原子架构升级。",
                },
                ensure_ascii=False,
            )
            db.execute(
                """INSERT INTO ai_results(
                    id, post_id, task_type, target_lang, content_hash, rule_version,
                    source_text, result_text, result_json, status, total_segments, completed_segments,
                    input_basis, provider_name, model_id, ledger_id, created_at, updated_at
                ) VALUES(940, 40, 'title_translate', 'zh-Hans', ?, 'title_v1',
                    'Atomic SQLite Upgrades in Practice', '实战中的 SQLite 原子升级', ?, 'ready', 1, 1,
                    'title', '火山模拟M8', 'doubao-m8-free', NULL, ?, ?)""",
                (title_hash, title_json, ts, ts),
            )
            # Post 41: Excerpt-only foreign post
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(41, 'Preview Only Release Note',
                    'Short RSS excerpt describing only a partial preview of the upcoming launch event.',
                    'Bob', 'PreviewFeed', '太空', 1798250800, 1798250800, NULL,
                    'https://www.nasa.gov/', 'https://example.org/preview-41',
                    'Short RSS excerpt describing only a partial preview.',
                    'summary', '未获正文提取授权，仅展示摘录', '[]', 'article')""",
            )
            # Post 42: Short discussion post
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks, post_kind
                ) VALUES(42, 'Ask HN: Favorite self-hosted reader?',
                    'Ask HN: Which self-hosted RSS reader do you still use every day?',
                    'Carol', 'Hacker News', '社区', 1798250700, 1798250700, NULL,
                    'https://news.ycombinator.com/', 'https://example.org/short-42',
                    'Ask HN: Which self-hosted RSS reader do you still use every day?',
                    'full', '', '[]', 'discussion')""",
            )

    @app.post("/fixture/m7-seed")
    def seed_m7():
        with database(directory) as db:
            ts = 1798251000
            db.execute("UPDATE ai_settings SET enabled=0, paid_enabled=0, background_paused=0, updated_at=? WHERE id=1", (ts,))
            db.execute(
                "INSERT INTO ai_providers(id, name, kind, base_url, enabled, priority, created_at, updated_at) VALUES(901, '火山模拟', 'volcengine', 'https://ark.example/api/v3', 1, 10, ?, ?)",
                (ts, ts),
            )
            db.execute(
                "INSERT INTO ai_models(id, provider_id, model_id, display_name, is_endpoint, capabilities, pricing_tier, input_price_micro_per_1k, output_price_micro_per_1k, enabled, priority, created_at, updated_at) VALUES(901, 901, 'doubao-free', '豆包免费', 0, '[\"title_translate\",\"translate\",\"summary\"]', 'free_verified', NULL, NULL, 1, 10, ?, ?)",
                (ts, ts),
            )
            db.execute(
                "INSERT INTO ai_models(id, provider_id, model_id, display_name, is_endpoint, capabilities, pricing_tier, input_price_micro_per_1k, output_price_micro_per_1k, enabled, priority, created_at, updated_at) VALUES(902, 901, 'doubao-paid', '豆包付费', 0, '[\"title_translate\",\"translate\",\"summary\"]', 'paid', 1000, 2000, 1, 20, ?, ?)",
                (ts, ts),
            )
            # Sample jobs across all 6 statuses for Task Center UI test
            jobs_data = [
                (901, 25, "title_translate", "zh-Hans", "k-q", "h-q", "queued", 50, 0, 0, 3, 2, 0, "", "", "", "", 0, "{}", ts, ts),
                (902, 24, "full_translate", "zh-Hans", "k-r", "h-r", "running", 20, 1, 1, 3, 3, 1, "火山模拟", "doubao-free", "", "", 0, "{}", ts, ts),
                (903, 23, "title_translate", "zh-Hans", "k-s", "h-s", "succeeded", 40, 0, 1, 3, 1, 1, "火山模拟", "doubao-free", "", "", 0, "{}", ts, ts),
                (904, 22, "title_translate", "zh-Hans", "k-f1", "h-f1", "failed", 40, 0, 1, 3, 1, 0, "火山模拟", "doubao-free", "rate_limit", "触发限流，可安全重试", 1, "{}", ts, ts),
                (905, 21, "title_translate", "zh-Hans", "k-f2", "h-f2", "failed", 40, 0, 1, 3, 1, 0, "火山模拟", "doubao-free", "content_filtered", "内容安全拒绝，不重试", 0, "{}", ts, ts),
                (906, 20, "title_translate", "zh-Hans", "k-c", "h-c", "cancelled", 50, 0, 0, 3, 1, 0, "", "", "", "用户已取消", 0, "{}", ts, ts),
                (907, 19, "title_translate", "zh-Hans", "k-p", "h-p", "pending_reconcile", 40, 0, 1, 3, 1, 0, "火山模拟", "doubao-paid", "timeout", "计费不明，等待人工核账", 0, "{}", ts, ts),
            ]
            db.executemany(
                """INSERT INTO ai_jobs(
                    id, post_id, task_type, target_lang, dedupe_key, input_hash, status,
                    priority, is_interactive, attempts, max_attempts, total_segments, completed_segments,
                    last_provider_name, last_model_id, error_code, error_message, safe_to_retry,
                    payload_json, created_at, updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                jobs_data,
            )
            db.execute(
                """INSERT INTO ai_routing_events(
                    job_id, task_type, attempt_no, from_binding_id, from_label,
                    to_binding_id, to_label, action, reason_code, reason_message, created_at
                ) VALUES(904, 'title_translate', 1, NULL, '火山模拟/Key1/doubao-a', NULL, '智谱模拟/Key2/glm-free', 'failover', 'model_quota_exhausted', '单模型额度耗尽，已自动切换', ?)""",
                (ts,),
            )
            db.execute(
                """INSERT INTO ai_health_state(
                    scope_type, scope_id, state, cooldown_until, reason_code,
                    reason_message, half_open_in_flight, consecutive_failures, updated_at
                ) VALUES('binding', '999', 'cooldown', 4102444800, 'rate_limit', '模拟限流冷却中', 0, 1, ?)""",
                (ts,),
            )

    @app.post("/fixture/m2")
    def seed_m2():
        blocks = [
            {"type": "heading", "level": 2, "text": "章节一"},
            {"type": "paragraph", "text": "这是一篇完整订阅正文，直接在拾趣里顺畅阅读。"},
            {"type": "list_item", "text": "保留列表顺序"},
            {"type": "list_item", "text": "过滤广告与脚本"},
            {"type": "image", "url": "https://mock-feed.example/missing.png", "alt": "坏图"},
            {"type": "paragraph", "text": "坏图会自动收起，不影响下方文字阅读。"},
        ]
        with database(directory) as db:
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks
                ) VALUES (
                    30, '完整正文与讨论合并样本',
                    '这是一篇完整订阅正文，直接在拾趣里顺畅阅读。',
                    '编辑部', 'SourceA', '技术', 1798102000, NULL, 'https://www.nasa.gov/',
                    'https://nasa.gov/', '这是一篇完整订阅正文，直接在拾趣里顺畅阅读。',
                    'full', '', ?
                )""",
                (json.dumps(blocks, ensure_ascii=False),),
            )
            db.execute(
                """INSERT OR REPLACE INTO entries(source, guid, post, source_name, discussion_url, item_url)
                VALUES('SourceA', 'm2-a', 30, 'SourceA', 'https://forum-a.example/t/1', 'https://www.nasa.gov/'),
                      ('SourceB', 'm2-b', 30, 'SourceB', 'https://forum-b.example/t/2', 'https://www.nasa.gov/')"""
            )
            db.execute(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks
                ) VALUES (
                    29, '仅展示摘录样本',
                    '未授权抓取正文时，这里只展示订阅摘录，点查看原文在 App 内打开。',
                    'NASA', 'NASA', '太空', 1798101500, NULL, 'https://www.nasa.gov/',
                    'https://nasa.gov/summary', '未授权抓取正文时，这里只展示订阅摘录。',
                    'summary', '未获正文提取授权，仅展示摘录', '[]'
                )"""
            )

    @app.post("/fixture/m18-online")
    def online():
        nonlocal available
        available=True

    @app.post("/fixture/m18")
    def archive_samples():
        nonlocal available
        available=False
        scheduler=app.state.scheduler
        listing=next(x for x in scheduler.catalog.values() if x.name=="NASA")
        listing.archive=True
        listing.export=True
        with database(directory) as db:
            sid=db.execute("SELECT id FROM sources WHERE name='NASA'").fetchone()[0]
            for pid in (31,25,24,23):
                db.execute("DELETE FROM entries WHERE post=?",(pid,))
                if pid!=24:
                    db.execute("INSERT INTO entries(source,guid,post,source_id) VALUES('NASA',?,?,?)",(str(pid),pid,sid))
                db.execute("UPDATE posts SET content_kind='full',source='NASA',image=?,body=? WHERE id=?",
                    ("https://mock-feed.example/archive.jpg" if pid==31 else None,"" if pid==23 else "快照样本",pid))
                db.execute("INSERT INTO saves(post_id,saved_at) VALUES(?,?)",(pid,pid))
        for pid in (31,25,24,23):
            app.state.archive.capture(pid)

    @app.post("/fixture/m3")
    def seed_m3():
        with database(directory) as db:
            db.executemany(
                """INSERT OR REPLACE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link,
                    canonical_url, excerpt, content_kind, content_note, blocks,
                    post_kind, discussion_url, reply_count, score
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        31,
                        "把旧 Kindle 改成桌面天气站",
                        "用墨水屏显示今天的温度和降水。",
                        "阿木同学",
                        "SourceA",
                        "动手做",
                        1798103000,
                        1798103000,
                        None,
                        "https://example.org/kindle",
                        "https://example.org/kindle",
                        "用墨水屏显示今天的温度和降水。",
                        "full",
                        "",
                        json.dumps([{"type": "paragraph", "text": "正文独有词：磁悬浮笔记"}], ensure_ascii=False),
                        "article",
                        "https://forum-a.example/t/31",
                        86,
                        210,
                    ),
                    (
                        32,
                        "HN 外链：开源工具设计笔记",
                        "讨论如何设计轻量可靠的命令行工具。",
                        "alice",
                        "Hacker News",
                        "技术",
                        1798102900,
                        1798102900,
                        None,
                        "https://example.org/cli-design",
                        "https://example.org/cli-design",
                        "讨论如何设计轻量可靠的命令行工具。",
                        "summary",
                        "未获正文提取授权，仅展示摘录",
                        "[]",
                        "article",
                        "https://news.ycombinator.com/item?id=51000001",
                        64,
                        180,
                    ),
                    (
                        33,
                        "Ask HN: 哪些自建工具最值得留着？",
                        "纯文字讨论样本，分享你每天都在用的自托管小工具。",
                        "bob",
                        "Hacker News",
                        "社区",
                        1798102800,
                        1798102800,
                        None,
                        "https://news.ycombinator.com/item?id=51000002",
                        "https://news.ycombinator.com/item?id=51000002",
                        "纯文字讨论样本，分享你每天都在用的自托管小工具。",
                        "full",
                        "",
                        json.dumps([{"type": "paragraph", "text": "纯文字讨论样本，分享你每天都在用的自托管小工具。"}], ensure_ascii=False),
                        "discussion",
                        "https://news.ycombinator.com/item?id=51000002",
                        0,
                        5,
                    ),
                    (
                        34,
                        "同源第二篇：极简备份实践",
                        "保持数据在自己的硬盘里。",
                        "carol",
                        "Hacker News",
                        "技术",
                        1798102750,
                        1798102750,
                        None,
                        "https://example.org/backup",
                        "https://example.org/backup",
                        "保持数据在自己的硬盘里。",
                        "summary",
                        "未获正文提取授权，仅展示摘录",
                        "[]",
                        "article",
                        None,
                        None,
                        None,
                    ),
                    (
                        35,
                        "V2EX 热议：周末阅读清单",
                        "本周最值得翻开的两本小册子。",
                        "lin",
                        "V2EX",
                        "见闻",
                        1798102600,
                        1798102600,
                        None,
                        "https://example.org/reading",
                        "https://example.org/reading",
                        "本周最值得翻开的两本小册子。",
                        "summary",
                        "未获正文提取授权，仅展示摘录",
                        "[]",
                        "article",
                        "https://v2ex.example/t/35",
                        120,
                        None,
                    ),
                ],
            )
            db.execute(
                """INSERT OR REPLACE INTO entries(source, guid, post, source_name, discussion_url, item_url, reply_count)
                VALUES('Hacker News', 'hn-32', 32, 'Hacker News', 'https://news.ycombinator.com/item?id=51000001', 'https://example.org/cli-design', 64),
                      ('Lobsters', 'lb-32', 32, 'Lobsters', 'https://lobste.rs/s/32', 'https://example.org/cli-design', 12)"""
            )

    @app.post("/fixture/fail-state")
    def fail_next_state():
        nonlocal fail_state_remaining
        fail_state_remaining = 4

    @app.post("/fixture/fail-state/{count}")
    def fail_state_count(count: int):
        nonlocal fail_state_remaining
        fail_state_remaining = max(0, count)

    @app.post("/fixture/fail-topics/{count}")
    def fail_topics_count(count: int):
        nonlocal fail_topics_remaining
        fail_topics_remaining = max(0, count)

    @app.post("/fixture/icon-demo")
    def icon_demo():
        with database(directory) as db:
            db.execute(
                """INSERT OR IGNORE INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, enabled, next_due)
                VALUES('MockLogo', 'https://mock-feed.example/rss', 'https://mock-feed.example/rss', '在路上', 7200, 0, 1, 4102444800)"""
            )
            db.execute("UPDATE posts SET source='MockLogo' WHERE id=25")

    @app.post("/fixture/clear-hot")
    def clear_hot():
        with database(directory) as db:
            db.execute("UPDATE posts SET reply_count=NULL")

    @app.post("/fixture/fail")
    def fail_next_page():
        nonlocal fail
        fail = True

    @app.middleware("http")
    async def fault(request, call_next):
        nonlocal fail, fail_state_remaining, fail_topics_remaining, offline, offline_remaining, archive_fail
        if (
            archive_fail
            and request.method == "GET"
            and request.url.path.startswith("/v1/editions/")
            and request.url.path != "/v1/editions/today"
        ):
            return Response(
                content=json.dumps({"detail": "往期精选暂不可用，请稍后重试"}, ensure_ascii=False),
                status_code=503,
                media_type="application/json",
            )
        if posts_down and request.url.path == "/v1/posts":
            return Response(status_code=503)
        if (offline or offline_remaining > 0) and request.url.path.startswith("/v1/"):
            if offline_remaining > 0:
                offline_remaining -= 1
            return Response(
                content=json.dumps({"detail": "NAS 暂不可达"}, ensure_ascii=False),
                status_code=503,
                media_type="application/json",
            )
        if fail and "cursor" in request.query_params:
            fail = False
            return Response(status_code=503)
        if fail_state_remaining > 0 and request.method == "PUT" and request.url.path.endswith("/state"):
            fail_state_remaining -= 1
            return Response(
                content=json.dumps({"detail": "写入暂不可用，请重试"}, ensure_ascii=False),
                status_code=503,
                media_type="application/json",
            )
        if (
            fail_topics_remaining > 0
            and request.method == "PUT"
            and (
                request.url.path.endswith("/preferences/hidden-topics")
                or request.url.path.endswith("/preferences/topic")
            )
        ):
            fail_topics_remaining -= 1
            return Response(
                content=json.dumps({"detail": "屏蔽保存暂不可用，请重试"}, ensure_ascii=False),
                status_code=503,
                media_type="application/json",
            )
        return await call_next(request)

    @app.get("/v1/wide.png")
    def get_wide_png():
        return Response(content=wide_png, media_type="image/png")

    @app.get("/v1/m10-bad-cover.png")
    def get_m10_bad_cover():
        return Response(status_code=502)

    @app.post("/fixture/devices")
    def many_devices():
        with database(directory) as db:
            db.executemany(
                "INSERT INTO sessions(digest, device, created, expires) VALUES(?, ?, ?, 4102444800)",
                [
                    (f"fixture-device-{i}".encode(), f"备用设备 {i}", 1798100000 + i)
                    for i in range(1, 16)
                ],
            )

    @app.post("/fixture/topics")
    def many_topics():
        with database(directory) as db:
            db.executemany(
                """INSERT OR IGNORE INTO posts(
                    id, title, body, author, source, topic, published, collected, image, link
                ) VALUES (?, ?, '频道样本内容', '编辑', '样本 · 频道', ?, 1798100000, 1798100000, NULL, NULL)""",
                [
                    (100 + i, f"频道样本 {i}", f"频道{i:02d}")
                    for i in range(1, 25)
                ],
            )

    @app.post("/fixture/save-many")
    def save_many():
        with database(directory) as db:
            db.execute("DELETE FROM saves")
            db.executemany(
                "INSERT INTO saves(post_id, saved_at, folder_id) VALUES(?, ?, NULL)",
                [(post_id, 1798100000 + post_id) for post_id in range(1, 25)],
            )

    @app.post("/fixture/wide-cover")
    def wide_cover():
        with database(directory) as db:
            db.execute("UPDATE posts SET image='/v1/wide.png' WHERE id=25")

    @app.post("/fixture/add")
    def add():
        with database(directory) as db:
            db.executemany(
                """INSERT OR IGNORE INTO posts(id, title, body, author, source, topic, published, image, link) VALUES
                (?, ?, '刚刚加入的样本', '林屿','样本 · 海岸手记','在路上',1798101000,NULL,NULL)""",
                [(26, "海上升起了月亮"), (27, "天亮前的第一班车")],
            )

    @app.post("/fixture/revoke")
    def revoke():
        from fastapi.testclient import TestClient

        with TestClient(app) as other:
            token = other.post(
                "/v1/login",
                json=dict(name="tester", password="Disposable-123", device="Mac"),
            ).json()["token"]
            other.headers["Authorization"] = "Bearer " + token
            for item in other.get("/v1/sessions").json():
                if not item["current"]:
                    other.delete("/v1/sessions/" + str(item["id"])).raise_for_status()

    return app


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        uvicorn.run(fixture(directory), host="127.0.0.1", port=8766, access_log=False)
