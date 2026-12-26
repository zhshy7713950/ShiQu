import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_NASA_URL = "https://www.nasa.gov/news-release/feed/"


@contextmanager
def database(directory):
    Path(directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(Path(directory) / "reader.sqlite", timeout=10.0)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA busy_timeout=5000")
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def _ensure_column(db, table, column, definition):
    existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def migrate(directory):
    with database(directory) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS account (
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT, salt BLOB, verifier BLOB)""")
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, digest BLOB UNIQUE,
            device TEXT, created INTEGER, expires INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY, title TEXT, body TEXT, author TEXT,
            source TEXT, topic TEXT, published INTEGER, image TEXT, link TEXT)""")
        _ensure_column(db, "posts", "canonical_url", "TEXT")
        _ensure_column(db, "posts", "excerpt", "TEXT")
        _ensure_column(db, "posts", "content_kind", "TEXT NOT NULL DEFAULT 'summary'")
        _ensure_column(db, "posts", "content_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(db, "posts", "blocks", "TEXT")
        _ensure_column(db, "posts", "collected", "INTEGER")
        _ensure_column(db, "posts", "post_kind", "TEXT NOT NULL DEFAULT 'article'")
        _ensure_column(db, "posts", "discussion_url", "TEXT")
        _ensure_column(db, "posts", "reply_count", "INTEGER")
        _ensure_column(db, "posts", "score", "INTEGER")
        db.execute("UPDATE posts SET collected=published WHERE collected IS NULL")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_posts_canonical ON posts(canonical_url)"
        )

        db.execute("""CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            url TEXT NOT NULL UNIQUE,
            canonical_url TEXT NOT NULL UNIQUE,
            topic TEXT NOT NULL DEFAULT '未分类',
            interval_sec INTEGER NOT NULL DEFAULT 7200,
            allow_extract INTEGER NOT NULL DEFAULT 0,
            enabled INTEGER NOT NULL DEFAULT 1,
            next_due INTEGER NOT NULL DEFAULT 0,
            failures INTEGER NOT NULL DEFAULT 0,
            last_success INTEGER,
            last_attempt INTEGER,
            last_error TEXT NOT NULL DEFAULT '',
            last_added INTEGER NOT NULL DEFAULT 0,
            etag TEXT NOT NULL DEFAULT '',
            last_modified TEXT NOT NULL DEFAULT ''
        )""")

        db.execute("""CREATE TABLE IF NOT EXISTS entries (
            source TEXT, guid TEXT, post INTEGER REFERENCES posts(id),
            PRIMARY KEY(source, guid))""")
        _ensure_column(db, "entries", "source_id", "INTEGER")
        db.execute("CREATE INDEX IF NOT EXISTS entries_by_source ON entries(source_id, post)")
        _ensure_column(db, "entries", "source_name", "TEXT")
        _ensure_column(db, "entries", "discussion_url", "TEXT")
        _ensure_column(db, "entries", "item_url", "TEXT")
        _ensure_column(db, "entries", "reply_count", "INTEGER")
        _ensure_column(db, "entries", "score", "INTEGER")

        db.execute("""CREATE TABLE IF NOT EXISTS read_history (
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            read_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS likes (
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            liked_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            created_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS saves (
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            saved_at INTEGER NOT NULL,
            folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS hidden_topics (
            topic TEXT PRIMARY KEY,
            hidden_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS media_cache (
            key TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            post_id INTEGER,
            content_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            accessed_at INTEGER NOT NULL
        )""")

        if not db.execute(
            "SELECT 1 FROM meta WHERE key='default_source_seeded'"
        ).fetchone():
            db.execute(
                """INSERT OR IGNORE INTO sources(name, url, canonical_url, topic, interval_sec, allow_extract, enabled)
                VALUES('NASA', ?, ?, '太空', 7200, 0, 1)""",
                (DEFAULT_NASA_URL, "https://nasa.gov/news-release/feed"),
            )
            db.execute(
                "INSERT INTO meta(key, value) VALUES('default_source_seeded', '1')"
            )
