import unittest
from collections import Counter
from tempfile import TemporaryDirectory

from server.library import DAY, rank_recommend, rank_latest, recommendation_context
from server.source import import_catalog
from server.storage import database, migrate

NOW = 1800000000


def article(i, source, topic, hours=0):
    return dict(id=i, source=source, topic=topic, published=NOW - hours * 3600,
                title=f"article {i}", body="text")


class RecommendationTests(unittest.TestCase):
    def test_source_limit_diversity_and_exposure(self):
        posts = [article(i, "busy", "news") for i in range(1, 31)]
        posts += [article(100+i, str(i % 7), str(i % 5), 1) for i in range(30)]
        posts += [article(200, "new", "AI", 48), article(201, "old", "tech", 80)]
        ranked = rank_recommend(posts, now_ts=NOW, new_sources={"new": NOW, "old": NOW, "1": NOW-600})
        self.assertIn(200, [r["id"] for r in ranked[:10]])
        self.assertNotIn(201, [r["id"] for r in ranked[:10]])
        self.assertEqual(sorted(r["id"] for r in posts), sorted(r["id"] for r in ranked))
        for offset in (0, 10):
            page = ranked[offset:offset+10]
            self.assertLessEqual(max(Counter(r["source"] for r in page).values()), 2)
            self.assertGreaterEqual(len(set(r["topic"] for r in page)), 4)
        self.assertEqual([r["id"] for r in rank_latest(posts)[:10]], list(range(30, 20, -1)))

    def test_preferences_and_expiry(self):
        with TemporaryDirectory() as directory:
            migrate(directory, now=lambda: NOW)
            import_catalog(directory, [dict(name="new", url="https://example.org/feed")], now=lambda: NOW)
            with database(directory) as db:
                db.execute("INSERT INTO posts(id,topic,source) VALUES(1,'AI','blog')")
                db.execute("INSERT INTO read_history(post_id,read_at) VALUES(1,?)", (NOW,))
                db.execute("INSERT INTO likes VALUES(1,?)", (NOW,))
                db.execute("INSERT INTO saves(post_id,saved_at) VALUES(1,?)", (NOW,))
                prefs, new = recommendation_context(db, NOW)
                self.assertEqual(prefs[("source","blog")], 8)
                self.assertIn("new", new)
                self.assertNotIn("new", recommendation_context(db, NOW+DAY)[1])
                self.assertFalse(recommendation_context(db, NOW+31*DAY)[0])
                posts = [article(2,"blog","AI",6), article(3,"site","news")]
                self.assertEqual(rank_recommend(posts, now_ts=NOW, interests=prefs)[0]["id"], 2)
                self.assertEqual(rank_latest(posts)[0]["id"], 3)

    def test_ad_filter_and_old_high_score(self):
        posts = [article(1,"A","X",75),article(2,"B","Y"),article(3,"C","Z")]
        posts[2]["title"] = "限时优惠 立即下单"
        scores = {1: {"tier":"top_candidate","total_score":99}}
        ranked = rank_recommend(posts, scores, now_ts=NOW)
        self.assertEqual([p["id"] for p in ranked], [2, 1])
        self.assertEqual(len(rank_latest(posts)), 3)
