"""End-to-end M8 verification drill covering V34–V38 on isolated directories (no real secrets or paid APIs)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from server.app import create_app
from server.extract import extract_blocks
from server.net import FetchResponse
from server.storage import database
from server.test_m6 import _create_phase1_db, _login
from server.test_m8 import _err_resp, _ok_resp, _setup_two_models


def run_drill() -> int:
    clock = {"ts": 1798800000}
    with TemporaryDirectory() as live_dir, TemporaryDirectory() as key_dir:
        _create_phase1_db(live_dir, now_ts=clock["ts"])
        key_file = Path(key_dir) / "master.key"
        calls: list[dict] = []
        fault = {"fail_next": False, "fail_segment": ""}

        def mock_fetch(url, headers=None):
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<rss version='2.0'><channel><title>Mix</title>"
                "<item><title>中文测试新闻</title><guid>zh1</guid><link>https://mix.example/zh1</link><description>中文摘录</description></item>"
                "<item><title>Foreign Release Notes</title><guid>en1</guid><link>https://mix.example/en1</link><description>Brief foreign excerpt.</description></item>"
                "</channel></rss>"
            )
            return FetchResponse(200, url, {"content-type": "application/xml"}, xml.encode("utf-8"))

        def mock_ai(url, payload, headers):
            sys_msg = payload["messages"][0]["content"]
            user_msg = payload["messages"][-1]["content"]
            calls.append({"model": payload["model"], "user": user_msg})
            if fault["fail_next"]:
                fault["fail_next"] = False
                return _err_resp(url, 503, "provider_error", "temp down")
            if fault["fail_segment"] and fault["fail_segment"] in user_msg:
                fault["fail_segment"] = ""
                return _err_resp(url, 429, "rate_limit", "mid-segment limit")
            if "short_summary" in sys_msg:
                return _ok_resp(
                    url,
                    json.dumps(
                        {
                            "short_summary": "NASA 2027 任务并未取消，但发射窗口仍不确定。",
                            "key_points": [
                                {"kind": "fact", "text": "2027 计划未取消"},
                                {"kind": "speculation", "text": "窗口可能调整"},
                                {"kind": "opinion", "text": "团队认为进度稳健"},
                            ],
                        },
                        ensure_ascii=False,
                    ),
                )
            if '"excerpt"' in sys_msg and user_msg.startswith("{"):
                obj = json.loads(user_msg)
                return _ok_resp(
                    url,
                    json.dumps({"title": f"译:{obj['title']}", "excerpt": f"摘译:{obj['excerpt']}"}, ensure_ascii=False),
                )
            return _ok_resp(url, f"译({payload['model']}):{user_msg[:24]}")

        app = create_app(live_dir, fetch=mock_fetch, now=lambda: clock["ts"], ai_transport=mock_ai, secret_key_path=key_file)
        with TestClient(app) as c:
            _login(c, device="M8Drill")
            topo = _setup_two_models(c)

            # V34: cache reuse across key & default model swap, force regen, stale isolation
            r1 = c.post("/v1/posts/15/ai/title-translate").json()
            c.patch(f"/v1/ai/bindings/{topo['b1']['id']}", json={"enabled": False})
            c.patch(f"/v1/ai/bindings/{topo['b2']['id']}", json={"enabled": False})
            assert c.post("/v1/posts/15/ai/title-translate").json()["cached"] is True
            assert c.post("/v1/posts/15/ai/title-translate").json()["model_id"] == "model-a"
            assert len(calls) == 1
            r_force = c.post("/v1/posts/15/ai/title-translate", json={"force": True}).json()
            assert r_force["model_id"] == "model-b" and not r_force["cached"]
            print("V34_PASS: key_swap_cache=ok model_swap_cache=ok force_new_model=ok")

            # V35: mixed feed auto translates only new foreign allowed entries
            calls.clear()
            s_ok = c.post("/v1/sources", json={"name": "Mix", "url": "https://mix.example/rss", "topic": "技术", "allow_ai": True}).json()
            c.post(f"/v1/sources/{s_ok['id']}/refresh")
            app.state.ai_worker.run_until_idle()
            assert len(calls) == 1
            items = {i["title"]: i for i in c.get("/v1/posts?mode=latest").json()["items"]}
            assert items["中文测试新闻"].get("ai_title") is None
            assert items["Foreign Release Notes"]["ai_title"]["translated_title"] == "译:Foreign Release Notes"
            c.post(f"/v1/sources/{s_ok['id']}/refresh")
            app.state.ai_worker.run_until_idle()
            assert len(calls) == 1
            print("V35_PASS: mixed_feed_auto_translate=ok chinese_skipped=ok no_dup=ok")

            # V36: segmented bilingual translation with code/image/link preserved + mid-segment resume
            html = (
                "<article><h2>Intro</h2>"
                '<p>See <a href="https://example.org">docs</a>.</p>'
                '<img src="https://example.org/a.png" alt="pic">'
                '<pre><code class="language-py">print(1)</code></pre>'
                "<p>Conclusion paragraph.</p></article>"
            )
            blocks = extract_blocks(html, "https://example.org", "T")
            with database(live_dir) as db:
                db.execute("UPDATE posts SET content_kind='full', blocks=? WHERE id=14", (json.dumps(blocks, ensure_ascii=False),))
            c.put("/v1/ai/policies/translate", json={"mode": "no_fallback"})
            calls.clear()
            fault["fail_segment"] = "Conclusion paragraph"
            p1 = c.post("/v1/posts/14/ai/full-translate").json()
            assert p1["status"] == "partial" and p1["completed_segments"] == 2 and p1["total_segments"] == 3
            assert not any("print(1)" in x["user"] for x in calls)
            c.post("/v1/ai/health/reset", json={})
            calls.clear()
            p2 = c.post("/v1/posts/14/ai/full-translate").json()
            assert p2["status"] == "ready" and len(calls) == 1
            assert [s["block_index"] for s in p2["segments"]] == [0, 1, 4]
            print("V36_PASS: code_link_img_order=ok partial_resume_no_double_charge=ok")

            # V37: dual-layer summary (full, excerpt_only, short_post, insufficient)
            with database(live_dir) as db:
                db.execute("UPDATE posts SET content_kind='full', body=?, blocks='[]' WHERE id=13", ("NASA 2027 mission details. " * 10,))
                db.execute("UPDATE posts SET content_kind='summary', body=?, blocks='[]' WHERE id=12", ("Short RSS excerpt for previewing the event.",))
                db.execute("UPDATE posts SET content_kind='full', post_kind='discussion', body=?, blocks='[]' WHERE id=11", ("Ask HN: Favorite self-hosted reading tool?",))
                db.execute("UPDATE posts SET content_kind='summary', body='', excerpt='', blocks='[]' WHERE id=10")
            calls.clear()
            assert c.post("/v1/posts/13/ai/summary").json()["basis"] == "full" and len(calls) == 1
            assert c.post("/v1/posts/12/ai/summary").json()["basis"] == "excerpt_only" and len(calls) == 2
            assert c.post("/v1/posts/11/ai/summary").json()["basis"] == "short_post" and len(calls) == 2
            assert c.post("/v1/posts/10/ai/summary").json()["basis"] == "insufficient" and len(calls) == 2
            print("V37_PASS: dual_layer_single_call=ok excerpt_short_insufficient=ok")

            # V38: local feedback (AI off ok) + safe regen (feedback never sent outbound)
            c.put("/v1/ai/settings", json={"enabled": False})
            note_secret = "LOCAL-FEEDBACK-ONLY-XYZ"
            fb = c.post("/v1/ai/feedback", json={"post_id": 15, "target_type": "title_translate", "issue_type": "inaccurate", "note": note_secret}).json()
            assert c.post("/v1/posts/15/ai/regenerate", json={"target_type": "title_translate"}).status_code == 409
            c.put("/v1/ai/settings", json={"enabled": True})
            calls.clear()
            assert c.post("/v1/posts/15/ai/regenerate", json={"target_type": "title_translate"}).status_code == 200
            assert not any(note_secret in x["user"] for x in calls)
            assert c.delete(f"/v1/ai/feedback/{fb['id']}").status_code == 200
            print("V38_PASS: local_feedback_ai_off=ok regen_no_leak=ok")
    print("M8_DRILL_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_drill())
