"""End-to-end M9 verification drill covering V39–V43 on isolated directories (no real secrets or paid APIs)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.net import FetchError, FetchResponse
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _ok_resp, _setup_two_models


def run_drill() -> int:
    clock = {"ts": 1799000000}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        ai_calls: list[dict] = []

        def mock_fetch(url, headers=None):
            if "hn.algolia.com/api/v1/items/55555" in url:
                return FetchResponse(
                    200,
                    url,
                    {"content-type": "application/json"},
                    json.dumps(
                        {
                            "children": [
                                {"id": 201, "author": "alice", "text": "Solid approach with clear measurements.", "points": None, "children": [{"id": 301}]},
                                {"id": 202, "author": "bob", "text": "However, memory spikes on ARM nodes could be a real issue.", "points": None, "children": []},
                                {"id": 203, "author": "carol", "text": "Works nicely for small personal self-hosted instances.", "points": None, "children": []},
                            ]
                        }
                    ).encode("utf-8"),
                )
            if "lobste.rs/s/lob999.json" in url:
                return FetchResponse(
                    200,
                    url,
                    {"content-type": "application/json"},
                    json.dumps(
                        {
                            "comments": [
                                {"short_id": "lc1", "commenting_user": {"username": "dev1"}, "comment_plain": "Clean design and minimal dependencies.", "url": "https://lobste.rs/c/lc1", "score": 9},
                                {"short_id": "lc2", "commenting_user": {"username": "dev2"}, "comment_plain": "Actually I prefer a separate worker process for safety.", "url": "https://lobste.rs/c/lc2", "score": 4},
                            ]
                        }
                    ).encode("utf-8"),
                )
            raise FetchError(404, "not found")

        def mock_ai(url, payload, headers):
            sys_msg = payload["messages"][0]["content"]
            user_msg = payload["messages"][-1]["content"]
            ai_calls.append({"sys": sys_msg, "user": user_msg})
            if "short_summary" in sys_msg:
                return _ok_resp(url, json.dumps({"short_summary": "包含基准数据与复现脚本的深度工程指南。", "key_points": [{"kind": "fact", "text": "含 10 组实测对比"}]}, ensure_ascii=False))
            if "dimensions" in sys_msg:
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "dimensions": {"info_value": 23, "depth": 17, "credibility": 18, "novelty": 13, "utility": 9, "expression": 8},
                            "tags": ["深度解读", "工具"],
                            "reason": "提供真实测试与清晰取舍",
                        },
                        ensure_ascii=False,
                    ),
                )
            if "translations" in sys_msg:
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "translations": {
                                "201": "方案扎实，测量数据清晰。",
                                "202": "不过 ARM 节点的内存峰值可能是个隐患。",
                                "203": "在小型自托管实例上运行很好。",
                            }
                        },
                        ensure_ascii=False,
                    ),
                )
            if "has_dissent" in sys_msg:
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "summary": "基于 3 条采样评论，正面认可方案清晰，也有评论提醒 ARM 内存峰值风险。",
                            "has_dissent": True,
                            "viewpoints": [
                                {"stance": "support", "point": "测量清晰，适合小规模自托管"},
                                {"stance": "dissent", "point": "关注 ARM 节点内存峰值"},
                            ],
                        },
                        ensure_ascii=False,
                    ),
                )
            if "same_event" in sys_msg:
                if "Kindle" in user_msg:
                    return _ok_resp(
                        url,
                        json.dumps(
                            {
                                "same_event": True,
                                "event_title": "Kindle 天气站项目发布",
                                "event_summary": "同一开源项目的发布与实测角度",
                                "angle_a": "发布",
                                "angle_b": "实测",
                            },
                            ensure_ascii=False,
                        ),
                    )
                return _ok_resp(url, json.dumps({"same_event": False}))
            return _ok_resp(url, "OK")

        app = create_app(live_dir, fetch=mock_fetch, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
        with TestClient(app) as c:
            _login(c, device="M9Drill")
            with database(live_dir) as db:
                db.execute("DELETE FROM entries")
                db.execute("DELETE FROM posts")
                # 6 calibration samples with pre-written human judgments
                samples = [
                    (1, "SQLite WAL 512MB 容器调优指南", "包含 10 组实测数据与 WAL 检查点脚本，适合个人 NAS 服务部署参考。\n\n## 测试结果\n内存稳定在 140MB 以内。", "BlogA", "技术", "full", "article", 1799000000, "https://a.example/wal", 12),
                    (2, "Ask HN: Best lightweight RSS reader?", "Short question asking for self-hosted RSS recommendations with low RAM.", "HN", "社区", "full", "discussion", 1798999000, "https://news.ycombinator.com/item?id=55555", 24),
                    (3, "开源 Kindle 桌面天气站发布", "把闲置 Kindle 改造成墨水屏天气站，支持半小时刷新和夜间省电模式。", "MakerB", "动手做", "full", "article", 1798998000, "https://b.example/kindle", 8),
                    (4, "转载自某站：简短资讯", "转载自某站：今日某软件发布小版本。", "RepC", "见闻", "summary", "article", 1798997000, "https://c.example/rep", None),
                    (5, "限时优惠码 SAVE50 推广", "立即下单领券购买云主机，年度最低价推广活动。", "AdD", "见闻", "summary", "article", 1798996000, "https://d.example/ad", None),
                    (6, "缺少正文条目", "", "EmptyE", "太空", "summary", "article", 1798995000, "https://e.example/empty", None),
                    # Pair for Card 43 AI event cluster + link dedup + unrelated
                    (7, "实测 Kindle 桌面天气站续航表现", "把闲置 Kindle 改成桌面天气站后的两周电池测试。", "RevF", "动手做", "full", "article", 1798997500, "https://f.example/kindle-rev", 5),
                    (8, "SQLite WAL 512MB 容器调优指南（同链）", "镜像收录", "MirrorG", "技术", "summary", "article", 1798999500, "https://a.example/wal", None),
                    (9, "Lobsters 讨论：单进程架构取舍", "Comparing single-process SQLite services vs multi-container stacks.", "Lobsters", "社区", "full", "discussion", 1798994000, "https://lobste.rs/s/lob999/single", 18),
                    (10, "V2EX 讨论：NAS 上必备的小工具", "大家平时在极空间或群晖上常驻哪些小工具？", "V2EX", "社区", "full", "discussion", 1798993000, "https://www.v2ex.com/t/8888", 42),
                    # Extra posts for Card 40 multi-page snapshot stability
                    *[(i, f"校准样本 {i}", "包含清晰内容与具体说明的常规技术文章，用于验证分页快照稳定性。", f"Src{i%3}", "技术", "summary", "article", 1798990000 - i * 60, f"https://s.example/{i}", i % 7) for i in range(11, 17)],
                ]
                for pid, title, body, src, topic, ck, pk, pub, url, rc in samples:
                    disc = url if ("ycombinator" in url or "lobste.rs" in url or "v2ex.com" in url) else None
                    db.execute(
                        """INSERT INTO posts(id, title, body, excerpt, author, source, topic, content_kind, post_kind, published, collected, canonical_url, link, discussion_url, reply_count)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (pid, title, body, body[:120], src, src, topic, ck, pk, pub, pub, url, url, disc, rc),
                    )

            # V39: screening & calibration (AI off -> local rules; AI on -> summary savings)
            human_expected = {1: "high", 2: "keep_short", 3: "high", 4: "demoted", 5: "low", 6: "insufficient"}
            p1_unscored_rec = [x["id"] for x in c.get("/v1/posts?mode=recommend").json()["items"]]
            res_local = c.post("/v1/ai/screening/run", json={"post_ids": [1, 2, 3, 4, 5, 6, 8], "include_summary": True}).json()
            assert res_local["summary_calls_saved"] == 4 and len(ai_calls) == 0
            local_map = {x["post_id"]: x for x in res_local["items"]}
            assert local_map[6]["total_score"] is None and local_map[6]["tier"] == "insufficient_evidence"
            assert local_map[2]["total_score"] >= 50 and local_map[5]["tier"] == "low" and local_map[4]["tier"] == "demoted"
            _setup_two_models(c)
            res_ai = c.post("/v1/ai/screening/run", json={"post_ids": [1, 2, 3, 4, 5, 6, 8], "include_summary": True, "force": True}).json()
            assert res_ai["summary_calls_saved"] == 4 and res_ai["ai_scored"] == 3
            disagreements = []
            cal_rows = []
            for it in res_ai["items"]:
                pid = it["post_id"]
                exp = human_expected.get(pid)
                if exp == "high" and it["tier"] not in ("top_candidate", "priority"):
                    disagreements.append(pid)
                cal_rows.append(f"#{pid}:exp={exp or 'dup'}|local={local_map[pid]['total_score']}/{local_map[pid]['tier']}|ai={it['total_score']}/{it['tier']}")
            print("V39_CAL: " + " ; ".join(cal_rows))
            print(f"V39_PASS: saved_summary_calls={res_ai['summary_calls_saved']} ai_scored={res_ai['ai_scored']} disagreements={len(disagreements)} rule={res_ai['rule_version']}")

            # V40: explainable recommend + frozen snapshot paging + mode comparison
            p1 = c.get("/v1/posts?mode=recommend").json()
            assert len(p1["items"][0]["ai_score"]["tags"]) <= 2
            assert p1["items"][0]["ai_score"]["reason"]
            p2 = c.get(f"/v1/posts?mode=recommend&cursor={p1['next']}").json()
            ids1, ids2 = [x["id"] for x in p1["items"]], [x["id"] for x in p2["items"]]
            assert len(set(ids1) & set(ids2)) == 0
            assert 5 not in (ids1 + ids2)  # promo excluded from recommend
            assert 5 in [x["id"] for x in c.get("/v1/search?q=SAVE50").json()["items"]]
            latest_ids = [x["id"] for x in c.get("/v1/posts?mode=latest").json()["items"]]
            hot_ids = [x["id"] for x in c.get("/v1/posts?mode=hot").json()["items"]]
            print(f"V40_COMPARE: p1_unscored_rec={p1_unscored_rec[:5]} p2_scored_rec={ids1[:5]} latest={latest_ids[:5]} hot={hot_ids[:5]}")
            print(f"V40_PASS: page1={ids1} page2={ids2} overlap=0 promo_in_search=ok")

            # V41 & V42: HN (read_and_ai), Lobsters (read_only), V2EX (none)
            s_hn = c.post("/v1/sources", json={"name": "HN", "url": "https://hn.algolia.com/api/v1/search?tags=front_page", "topic": "社区"}).json()
            s_lob = c.post("/v1/sources", json={"name": "Lobsters", "url": "https://lobste.rs/hottest.json", "topic": "社区"}).json()
            s_v2 = c.post("/v1/sources", json={"name": "V2EX", "url": "https://www.v2ex.com/api/topics/hot.json", "topic": "社区"}).json()
            with database(live_dir) as db:
                db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('HN', '55555', 2, ?, 'HN', 'https://news.ycombinator.com/item?id=55555')", (s_hn["id"],))
                db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('Lobsters', 'lob999', 9, ?, 'Lobsters', 'https://lobste.rs/s/lob999/single')", (s_lob["id"],))
                db.execute("INSERT OR REPLACE INTO entries(source, guid, post, source_id, source_name, discussion_url) VALUES('V2EX', '8888', 10, ?, 'V2EX', 'https://www.v2ex.com/t/8888')", (s_v2["id"],))
            assert c.post("/v1/posts/10/comments/refresh").json()["status"] == "unauthorized"
            lob = c.post("/v1/posts/9/comments/refresh").json()
            assert lob["signal_mode"] == "platform_hot" and lob["comments"][0]["likes"] == 9
            assert c.post("/v1/posts/9/ai/comments-translate").status_code == 403
            hn = c.post("/v1/posts/2/comments/refresh").json()
            assert hn["signal_mode"] == "local_selected" and all(cm["likes"] is None for cm in hn["comments"])
            tr = c.post("/v1/posts/2/ai/comments-translate").json()
            ov = c.post("/v1/posts/2/ai/discussion-overview").json()
            assert tr["translations"]["202"] and ov["has_dissent"] and ov["sample_count"] == 3
            print("V41_PASS: hn_local_null_likes=ok lob_hot_likes=ok v2ex_unauthorized=ok")
            print("V42_PASS: translate=ok dissent_overview=ok readonly_403=ok")

            # V43: deterministic + AI clustering, bookmark preserved across split, override persists, AI-off preserves clusters
            c.put("/v1/posts/7/state", json={"saved": True, "read": True})
            ev = c.post("/v1/events/cluster", json={"post_ids": [1, 3, 7, 8]}).json()
            assert ev["deterministic_merges"] >= 1 and ev["ai_merges"] >= 1
            before_clusters = [(cl["cluster_id"], cl["method"], [m["post_id"] for m in cl["members"]]) for cl in ev["clusters"]]
            kindle_cl = next(cl for cl in ev["clusters"] if {m["post_id"] for m in cl["members"]} == {3, 7})
            c.post(f"/v1/events/{kindle_cl['cluster_id']}/split", json={})
            ev2 = c.post("/v1/events/cluster", json={"post_ids": [1, 3, 7, 8]}).json()
            assert not any({m["post_id"] for m in cl["members"]} == {3, 7} for cl in ev2["clusters"])
            c.put("/v1/ai/settings", json={"enabled": False})
            ai_calls.clear()
            ev_off = c.post("/v1/events/cluster", json={"post_ids": [1, 3, 7, 8]}).json()
            assert ev_off["ai_calls"] == 0 and len(ev_off["clusters"]) == 1
            after_clusters = [(cl["cluster_id"], cl["method"], [m["post_id"] for m in cl["members"]]) for cl in ev_off["clusters"]]
            p7 = c.get("/v1/posts/7").json()
            assert p7["saved"] is True and p7["read_at"] is not None
            print(f"V43_CLUSTERS: before={before_clusters} after_split_and_aicoff={after_clusters}")
            print("V43_PASS: url_dedup=ok ai_cluster=ok split_persisted=ok ai_off_preserved=ok bookmark_kept=ok")

    print("M9_DRILL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
