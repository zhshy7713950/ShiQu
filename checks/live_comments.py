"""Read-only live public comment API verification (HN Algolia + Lobsters JSON; no keys or AI calls)."""

from __future__ import annotations

import json
import sys

from server import ai_comments
from server.net import FetchError, safe_fetch


def run() -> int:
    print("== Live Public Comment Probe (no keys, no paid APIs) ==")
    ok_any = False

    # 1. Hacker News Algolia front-page -> item comments
    try:
        fp = safe_fetch("https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=5", headers={"Accept": "application/json"})
        hits = json.loads(fp.body.decode("utf-8")).get("hits") or []
        story = next((h for h in hits if (h.get("num_comments") or 0) >= 5), None)
        if story:
            sid = str(story["objectID"])
            raw = ai_comments._fetch_hn_comments(sid, safe_fetch, "Hacker News")
            picked = ai_comments.select_representative_comments(raw, signal_mode="local_selected")
            print(f"HN_LIVE_OK: story_id={sid} total_top={len(raw)} selected={len(picked)} likes_hidden={all(c.get('likes') is None for c in picked)}")
            for c in picked[:2]:
                print(f"  - author={c['author']} url={c['url']} chars={len(c['body'])}")
            ok_any = True
        else:
            print("HN_LIVE_SKIP: no front page item with >=5 comments")
    except (FetchError, TimeoutError, OSError, ValueError) as exc:
        print(f"HN_LIVE_FAIL: {exc}")

    # 2. Lobsters hottest -> story comments
    try:
        hot = safe_fetch("https://lobste.rs/hottest.json", headers={"Accept": "application/json"})
        rows = json.loads(hot.body.decode("utf-8"))
        story = next((r for r in rows if (r.get("comment_count") or 0) >= 3 and r.get("short_id")), None)
        if story:
            sid = str(story["short_id"])
            raw = ai_comments._fetch_lobsters_comments(sid, safe_fetch, "Lobsters")
            picked = ai_comments.select_representative_comments(raw, signal_mode="platform_hot")
            print(f"LOBSTERS_LIVE_OK: story_id={sid} total={len(raw)} selected={len(picked)} has_scores={any(c.get('likes') is not None for c in picked)}")
            for c in picked[:2]:
                print(f"  - author={c['author']} likes={c.get('likes')} url={c['url']} chars={len(c['body'])}")
            ok_any = True
        else:
            print("LOBSTERS_LIVE_SKIP: no hottest story with >=3 comments")
    except (FetchError, TimeoutError, OSError, ValueError) as exc:
        print(f"LOBSTERS_LIVE_FAIL: {exc}")

    # 3. V2EX policy check (not fetched without token authorization)
    print("V2EX_POLICY: none (requires personal token & site terms; original discussion link only)")
    return 0 if ok_any else 1


if __name__ == "__main__":
    raise SystemExit(run())
