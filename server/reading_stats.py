"""Reading aggregates by Shanghai calendar day, attributed to first valid report."""
from collections import Counter

DAY = 86400
OFFSET = 8 * 3600


def summary(db, now, days):
    today = (now + OFFSET) // DAY
    start = today - days + 1
    calendar = [set() for _ in range(365)]
    current, previous = {}, {}
    times = [0] * days
    missing = False
    # A history marker only supplements visits when no timed visit exists for it.
    rows = db.execute("""
        WITH reads(post_id, ts, ms) AS (
          SELECT post_id, created_at, active_ms FROM reading_sessions WHERE active_ms>0
          UNION ALL
          SELECT h.post_id, coalesce(h.qualified_at,h.read_at), NULL FROM read_history h
          WHERE NOT EXISTS (SELECT 1 FROM reading_sessions r
                            WHERE r.post_id=h.post_id AND r.active_ms>0)
        )
        SELECT r.*, p.topic, p.source, s.post_id IS NOT NULL AS saved
        FROM reads r JOIN posts p ON p.id=r.post_id LEFT JOIN saves s ON s.post_id=r.post_id
        WHERE r.ts BETWEEN ?1 AND ?2 AND r.ts>0
        UNION ALL SELECT -article, ts, ms, topic, source, 0 FROM retired_reads
        WHERE ts BETWEEN ?1 AND ?2""", ((today-364)*DAY-OFFSET, now))
    for row in rows:
        date = (row["ts"] + OFFSET) // DAY
        post = row["post_id"]
        calendar[date - today + 364].add(post)
        if date >= start:
            current[post] = row
            times[date - start] += row["ms"] or 0
            missing |= row["ms"] is None
        elif date >= start - days:
            previous[post] = row

    count = len(current)
    topics = Counter(r["topic"] for r in current.values() if r["topic"])
    prior = Counter(r["topic"] for r in previous.values() if r["topic"])
    unfamiliar = sum(n for name, n in topics.items() if name not in prior)
    totals = list(map(len, calendar))
    return dict(count=count, times=None if missing else times, active_ms=sum(times) if count and not missing else None,
                saved=round(100 * sum(r["saved"] for r in current.values()) / count) if count else None,
                topics=topics, previous=prior, calendar=totals, daily=totals[-days:],
                sources=Counter(r["source"] for r in current.values() if r["source"]),
                unfamiliar=round(100 * unfamiliar / count) if prior and count and sum(topics.values()) == count else None)
