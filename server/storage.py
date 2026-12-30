import sqlite3
from contextlib import contextmanager
from pathlib import Path
from time import time

DEFAULT_NASA_URL = "https://www.nasa.gov/news-release/feed/"


@contextmanager
def database(directory, *, check_same_thread=True):
    Path(directory).mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(Path(directory) / "reader.sqlite", timeout=10.0, check_same_thread=check_same_thread)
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


def migrate(directory, *, now=time, _on_m6_step=None, _on_m7_step=None, _on_m8_step=None, _on_m9_step=None, _on_m10_step=None):
    with database(directory) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        db.execute("""CREATE TABLE IF NOT EXISTS briefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT UNIQUE NOT NULL, created INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS brief_items (
            issue INTEGER REFERENCES briefs(id) ON DELETE CASCADE, position INTEGER,
            section TEXT NOT NULL, post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
            PRIMARY KEY(issue,position), UNIQUE(post_id))""")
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
        db.execute("CREATE INDEX IF NOT EXISTS entries_by_post ON entries(post,source_id)")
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

        _ensure_column(db, "sources", "subscribed_at", "INTEGER")
        _ensure_column(db, "sources", "rounds", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(db, "sources", "link_only", "INTEGER NOT NULL DEFAULT 0")
        # Legacy subscriptions have no creation time. Freeze the earliest known
        # collection once so later retention cannot make an old feed look new.
        db.execute("""UPDATE sources SET subscribed_at = coalesce((
            SELECT min(p.collected) FROM entries e JOIN posts p ON p.id=e.post
            WHERE e.source_id=sources.id
        ), 0) WHERE subscribed_at IS NULL""")

    _migrate_m6(directory, now=now, _on_m6_step=_on_m6_step)
    _migrate_m7(directory, now=now, _on_m7_step=_on_m7_step)
    _migrate_m8(directory, now=now, _on_m8_step=_on_m8_step)
    _migrate_m9(directory, now=now, _on_m9_step=_on_m9_step)
    _migrate_m10(directory, now=now, _on_m10_step=_on_m10_step)
    _migrate_m11(directory, now)
    _migrate_m12(directory, now)
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        # NULL preserves legacy clients' read_at. Zero denotes a preview with no valid read yet.
        _ensure_column(db, "read_history", "qualified_at", "INTEGER")
        db.execute("""CREATE TABLE IF NOT EXISTS reading_sessions (
            visit_id TEXT PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            scene TEXT NOT NULL, progress INTEGER NOT NULL, shared INTEGER NOT NULL,
            active_ms INTEGER NOT NULL, created_at INTEGER NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS ignored_visits (visit_id TEXT PRIMARY KEY) WITHOUT ROWID")
        db.execute("CREATE INDEX IF NOT EXISTS idx_reading_post ON reading_sessions(post_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS interest_settings (
            dimension TEXT NOT NULL, name TEXT NOT NULL, strength INTEGER,
            PRIMARY KEY(dimension,name))""")
        _ensure_column(db, "reading_sessions", "learnable", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(db, "learning_choice", "mode", "TEXT NOT NULL DEFAULT 'active'")
        _ensure_column(db, "feed_snapshots", "reasons", "BLOB")
        _ensure_column(db, "learning_choice", "baseline", "INTEGER NOT NULL DEFAULT 0")
        db.execute("""CREATE TABLE IF NOT EXISTS recommendation_feedback(
            id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, target TEXT NOT NULL,
            label TEXT NOT NULL, ts INTEGER NOT NULL, UNIQUE(action,target))""")
        db.execute("""CREATE TABLE IF NOT EXISTS recommendation_samples(
            token TEXT PRIMARY KEY, created INTEGER NOT NULL, payload TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS recommendation_style(id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS watches(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL,
            normalized TEXT UNIQUE NOT NULL, aliases TEXT NOT NULL, paused INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS watch_skips(
            watch_id INTEGER REFERENCES watches(id) ON DELETE CASCADE,
            post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
            PRIMARY KEY(watch_id,post_id))""")
        db.execute("CREATE INDEX IF NOT EXISTS skips_by_post ON watch_skips(post_id)")
        db.execute("""CREATE TRIGGER IF NOT EXISTS skip_paused AFTER INSERT ON posts BEGIN
            INSERT INTO watch_skips SELECT id,new.id FROM watches WHERE paused;
        END""")
        db.execute("""CREATE TABLE IF NOT EXISTS watch_hits(
            watch_id INTEGER REFERENCES watches(id) ON DELETE CASCADE,
            post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
            reasons TEXT NOT NULL, PRIMARY KEY(watch_id,post_id))""")
        db.execute("CREATE INDEX IF NOT EXISTS hits_by_post ON watch_hits(post_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS discovery_draws(
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            ts INTEGER NOT NULL, mode TEXT NOT NULL, position INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS recommendation_seen(
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE, ts INTEGER NOT NULL)""")
        _ensure_column(db, "interest_settings", "cutoff", "INTEGER NOT NULL DEFAULT 0")
        db.execute("""CREATE TABLE IF NOT EXISTS retired_reads (
            article INTEGER, ts INTEGER, ms INTEGER, topic TEXT, source TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS retired_signals (
            seq INTEGER PRIMARY KEY, article INTEGER, occurred_at INTEGER, kind TEXT, dimensions TEXT)""")
        initial = not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='learning_signals'").fetchone()
        db.execute("""CREATE TABLE IF NOT EXISTS learning_signals (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            kind TEXT NOT NULL, occurred_at INTEGER NOT NULL, UNIQUE(post_id,kind))""")
        for table in ("learning_signals", "retired_signals"):
            _ensure_column(db, table, "prior_read", "INTEGER")
            _ensure_column(db, table, "multiplier", "REAL NOT NULL DEFAULT 1")
        _ensure_column(db,"saves","tags","TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(db,"saves","note","TEXT NOT NULL DEFAULT ''")
        db.execute("""CREATE TABLE IF NOT EXISTS reading_position(
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            progress INTEGER DEFAULT 0, generation INTEGER DEFAULT 0)""")
        db.execute("""INSERT OR IGNORE INTO reading_position(post_id,progress)
            SELECT post_id,max(progress) FROM reading_sessions WHERE active_ms>0 GROUP BY post_id""")
        db.execute("""CREATE TABLE IF NOT EXISTS state_versions(
            post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
            liked_version INTEGER DEFAULT 0, saved_version INTEGER DEFAULT 0)""")
        for table,field in (("likes","liked_version"),("saves","saved_version")):
            for action,ref in (("INSERT","NEW"),("DELETE","OLD"),("UPDATE","NEW")):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_{action}_version AFTER {action} ON {table}
                    WHEN EXISTS(SELECT 1 FROM posts WHERE id={ref}.post_id)
                    BEGIN
                      INSERT INTO state_versions(post_id,{field}) VALUES({ref}.post_id,1)
                      ON CONFLICT(post_id) DO UPDATE SET {field}={field}+1;
                    END""")
        from . import archives, saved_search
        archives.install(db)
        saved_search.install(db)
        if initial:
            _seed_learning(db)
    with database(directory) as db:
        db.execute("""CREATE INDEX IF NOT EXISTS idx_shared_score
            ON post_scores(content_hash, rule_version, updated_at DESC) WHERE source_kind='ai'""")


def _seed_learning(db):
    # V54–55 already persisted consent. Seed once, in the table creation transaction.
    choice = db.execute("SELECT confirmed_at FROM learning_choice").fetchone()
    if not choice:
        return
    # Old state has only second precision. Do not infer consent for same-second actions.
    db.execute("""INSERT INTO learning_signals(post_id,kind,occurred_at)
        SELECT post_id,kind,occurred_at FROM imported_signals WHERE kind='read'
        UNION ALL SELECT post_id,'saved',saved_at FROM saves
            WHERE saved_at>? OR post_id IN (SELECT post_id FROM imported_signals WHERE kind='saved')
        UNION ALL SELECT post_id,'liked',liked_at FROM likes
            WHERE liked_at>? OR post_id IN (SELECT post_id FROM imported_signals WHERE kind='liked')
    """, (choice[0], choice[0]))
    db.execute("""INSERT OR REPLACE INTO learning_signals(post_id,kind,occurred_at)
        SELECT post_id,'read',max(created_at) FROM reading_sessions WHERE active_ms>0 GROUP BY post_id
        UNION ALL SELECT post_id,'shared',max(created_at) FROM reading_sessions WHERE shared GROUP BY post_id
        UNION ALL SELECT post_id,'progress',max(created_at) FROM reading_sessions WHERE active_ms>0 AND progress>80 GROUP BY post_id
        UNION ALL SELECT post_id,'duration',max(created_at) FROM reading_sessions WHERE active_ms>30000 GROUP BY post_id
        UNION ALL SELECT post_id,'reread',max(created_at) FROM reading_sessions WHERE active_ms>0 GROUP BY post_id HAVING count(*)>1""")
    db.execute("DELETE FROM feed_snapshots WHERE mode='recommend'")


def _migrate_m6(directory, *, now=time, _on_m6_step=None):
    db_path = Path(directory) / "reader.sqlite"
    # isolation_level=None lets BEGIN IMMEDIATE / COMMIT / ROLLBACK wrap SQLite DDL atomically.
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version='m6_v1'"
        ).fetchone():
            return

        ts = int(now())
        conn.execute("BEGIN IMMEDIATE")
        try:
            source_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(sources)")
            }
            if "allow_ai" not in source_cols:
                conn.execute(
                    "ALTER TABLE sources ADD COLUMN allow_ai INTEGER NOT NULL DEFAULT 1"
                )

            conn.execute("""CREATE TABLE IF NOT EXISTS ai_settings (
                id INTEGER PRIMARY KEY CHECK(id=1),
                enabled INTEGER NOT NULL DEFAULT 0,
                paid_enabled INTEGER NOT NULL DEFAULT 0,
                monthly_budget_micro_yuan INTEGER NOT NULL DEFAULT 10000000,
                daily_request_limit INTEGER,
                daily_token_limit INTEGER,
                alert_threshold_pct INTEGER NOT NULL DEFAULT 80,
                updated_at INTEGER NOT NULL DEFAULT 0
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_providers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL,
                base_url TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 100,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES ai_providers(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                secret_ciphertext BLOB,
                secret_nonce BLOB,
                secret_tag BLOB,
                secret_key_id TEXT NOT NULL DEFAULT '',
                secret_fingerprint TEXT NOT NULL DEFAULT '',
                key_version INTEGER NOT NULL DEFAULT 1,
                quota_group TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 100,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(provider_id, name)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_models (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER NOT NULL REFERENCES ai_providers(id) ON DELETE CASCADE,
                model_id TEXT NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                is_endpoint INTEGER NOT NULL DEFAULT 0,
                capabilities TEXT NOT NULL DEFAULT '["title_translate"]',
                pricing_tier TEXT NOT NULL DEFAULT 'unknown',
                input_price_micro_per_1k INTEGER,
                output_price_micro_per_1k INTEGER,
                reasoning_price_micro_per_1k INTEGER,
                max_context_tokens INTEGER NOT NULL DEFAULT 8192,
                max_output_tokens INTEGER NOT NULL DEFAULT 1024,
                thinking_supported INTEGER NOT NULL DEFAULT 0,
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 100,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(provider_id, model_id)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_key_models (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_id INTEGER NOT NULL REFERENCES ai_keys(id) ON DELETE CASCADE,
                model_id INTEGER NOT NULL REFERENCES ai_models(id) ON DELETE CASCADE,
                enabled INTEGER NOT NULL DEFAULT 1,
                priority INTEGER NOT NULL DEFAULT 100,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                UNIQUE(key_id, model_id)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL UNIQUE,
                post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
                task_type TEXT NOT NULL,
                provider_id INTEGER,
                key_id INTEGER,
                model_row_id INTEGER,
                model_id TEXT NOT NULL DEFAULT '',
                binding_id INTEGER,
                pricing_tier TEXT NOT NULL,
                is_billable INTEGER NOT NULL,
                status TEXT NOT NULL,
                day_key TEXT NOT NULL,
                month_key TEXT NOT NULL,
                reserved_micro_yuan INTEGER NOT NULL DEFAULT 0,
                actual_micro_yuan INTEGER,
                reserved_tokens INTEGER NOT NULL DEFAULT 0,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                reasoning_tokens INTEGER NOT NULL DEFAULT 0,
                settlement_id TEXT,
                error_code TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month_key TEXT NOT NULL,
                alert_type TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                acknowledged_at INTEGER,
                UNIQUE(month_key, alert_type)
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                task_type TEXT NOT NULL,
                target_lang TEXT NOT NULL DEFAULT 'zh-Hans',
                content_hash TEXT NOT NULL,
                source_text TEXT NOT NULL,
                result_text TEXT NOT NULL,
                provider_name TEXT NOT NULL DEFAULT '',
                model_id TEXT NOT NULL DEFAULT '',
                ledger_id INTEGER REFERENCES ai_ledger(id) ON DELETE SET NULL,
                created_at INTEGER NOT NULL
            )""")
            conn.execute("""CREATE TABLE IF NOT EXISTS ai_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER REFERENCES posts(id) ON DELETE CASCADE,
                task_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_ledger_day ON ai_ledger(day_key, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_ledger_month ON ai_ledger(month_key, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_results_post ON ai_results(post_id, task_type, target_lang, created_at DESC)"
            )
            conn.execute(
                """INSERT OR IGNORE INTO ai_settings(
                    id, enabled, paid_enabled, monthly_budget_micro_yuan,
                    daily_request_limit, daily_token_limit, alert_threshold_pct, updated_at
                ) VALUES(1, 0, 0, 10000000, NULL, NULL, 80, ?)""",
                (ts,),
            )
            if _on_m6_step is not None:
                _on_m6_step(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES('m6_v1', ?)",
                (ts,),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


M7_DEFAULT_FEATURES = ("translate", "summary", "score", "comments", "events", "edition")


def _migrate_m7(directory, *, now=time, _on_m7_step=None):
    db_path = Path(directory) / "reader.sqlite"
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version='m7_v1'"
        ).fetchone():
            return

        ts = int(now())
        conn.execute("BEGIN IMMEDIATE")
        try:
            settings_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(ai_settings)")
            }
            if "background_paused" not in settings_cols:
                conn.execute(
                    "ALTER TABLE ai_settings ADD COLUMN background_paused INTEGER NOT NULL DEFAULT 0"
                )

            job_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(ai_jobs)")
            }
            m7_job_columns = [
                ("dedupe_key", "TEXT NOT NULL DEFAULT ''"),
                ("target_lang", "TEXT NOT NULL DEFAULT 'zh-Hans'"),
                ("input_hash", "TEXT NOT NULL DEFAULT ''"),
                ("priority", "INTEGER NOT NULL DEFAULT 50"),
                ("is_interactive", "INTEGER NOT NULL DEFAULT 0"),
                ("attempts", "INTEGER NOT NULL DEFAULT 0"),
                ("max_attempts", "INTEGER NOT NULL DEFAULT 3"),
                ("total_segments", "INTEGER NOT NULL DEFAULT 1"),
                ("completed_segments", "INTEGER NOT NULL DEFAULT 0"),
                ("last_provider_id", "INTEGER"),
                ("last_provider_name", "TEXT NOT NULL DEFAULT ''"),
                ("last_key_id", "INTEGER"),
                ("last_model_id", "TEXT NOT NULL DEFAULT ''"),
                ("last_binding_id", "INTEGER"),
                ("last_ledger_id", "INTEGER"),
                ("error_code", "TEXT NOT NULL DEFAULT ''"),
                ("error_message", "TEXT NOT NULL DEFAULT ''"),
                ("safe_to_retry", "INTEGER NOT NULL DEFAULT 0"),
                ("payload_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("result_id", "INTEGER"),
                ("started_at", "INTEGER"),
                ("finished_at", "INTEGER"),
                ("next_retry_at", "INTEGER"),
            ]
            for col_name, col_def in m7_job_columns:
                if col_name not in job_cols:
                    conn.execute(f"ALTER TABLE ai_jobs ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_jobs_active_dedupe
                ON ai_jobs(dedupe_key)
                WHERE dedupe_key != '' AND status IN ('queued', 'running')"""
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_jobs_queue ON ai_jobs(status, is_interactive DESC, priority ASC, id ASC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_jobs_dedupe ON ai_jobs(dedupe_key, status)"
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS ai_task_policies (
                feature TEXT PRIMARY KEY,
                mode TEXT NOT NULL DEFAULT 'auto',
                primary_binding_id INTEGER REFERENCES ai_key_models(id) ON DELETE SET NULL,
                fallback_binding_ids TEXT NOT NULL DEFAULT '[]',
                updated_at INTEGER NOT NULL DEFAULT 0
            )""")
            for feat in M7_DEFAULT_FEATURES:
                conn.execute(
                    """INSERT OR IGNORE INTO ai_task_policies(
                        feature, mode, primary_binding_id, fallback_binding_ids, updated_at
                    ) VALUES(?, 'auto', NULL, '[]', ?)""",
                    (feat, ts),
                )

            conn.execute("""CREATE TABLE IF NOT EXISTS ai_health_state (
                scope_type TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'healthy',
                cooldown_until INTEGER,
                reason_code TEXT NOT NULL DEFAULT '',
                reason_message TEXT NOT NULL DEFAULT '',
                half_open_in_flight INTEGER NOT NULL DEFAULT 0,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                updated_at INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(scope_type, scope_id)
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS ai_routing_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER REFERENCES ai_jobs(id) ON DELETE SET NULL,
                task_type TEXT NOT NULL,
                attempt_no INTEGER NOT NULL DEFAULT 1,
                from_binding_id INTEGER,
                from_label TEXT NOT NULL DEFAULT '',
                to_binding_id INTEGER,
                to_label TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL,
                reason_code TEXT NOT NULL DEFAULT '',
                reason_message TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_routing_events_created ON ai_routing_events(created_at DESC, id DESC)"
            )

            if _on_m7_step is not None:
                _on_m7_step(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES('m7_v1', ?)",
                (ts,),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _migrate_m8(directory, *, now=time, _on_m8_step=None):
    db_path = Path(directory) / "reader.sqlite"
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version='m8_v1'"
        ).fetchone():
            return

        ts = int(now())
        conn.execute("BEGIN IMMEDIATE")
        try:
            settings_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(ai_settings)")
            }
            if "ai_enabled_at" not in settings_cols:
                conn.execute("ALTER TABLE ai_settings ADD COLUMN ai_enabled_at INTEGER")

            result_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(ai_results)")
            }
            m8_result_columns = [
                ("rule_version", "TEXT NOT NULL DEFAULT 'v1'"),
                ("result_json", "TEXT"),
                ("status", "TEXT NOT NULL DEFAULT 'ready'"),
                ("total_segments", "INTEGER NOT NULL DEFAULT 1"),
                ("completed_segments", "INTEGER NOT NULL DEFAULT 1"),
                ("input_basis", "TEXT NOT NULL DEFAULT ''"),
                ("updated_at", "INTEGER NOT NULL DEFAULT 0"),
            ]
            for col_name, col_def in m8_result_columns:
                if col_name not in result_cols:
                    conn.execute(f"ALTER TABLE ai_results ADD COLUMN {col_name} {col_def}")

            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_results_lookup ON ai_results(post_id, task_type, target_lang, content_hash, rule_version, id DESC)"
            )

            # Upgrade legacy default-only capability rows so existing configs can serve M8 translation & summary.
            conn.execute(
                """UPDATE ai_models
                SET capabilities = '["full_translate","summary","title_translate","translate"]'
                WHERE capabilities = '["title_translate"]'"""
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS ai_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                result_id INTEGER REFERENCES ai_results(id) ON DELETE SET NULL,
                target_type TEXT NOT NULL,
                issue_type TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                result_model_id TEXT NOT NULL DEFAULT '',
                result_content_hash TEXT NOT NULL DEFAULT '',
                result_rule_version TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_ai_feedback_post ON ai_feedback(post_id, created_at DESC)"
            )

            if _on_m8_step is not None:
                _on_m8_step(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES('m8_v1', ?)",
                (ts,),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _migrate_m9(directory, *, now=time, _on_m9_step=None):
    db_path = Path(directory) / "reader.sqlite"
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version='m9_v1'"
        ).fetchone():
            return

        ts = int(now())
        conn.execute("BEGIN IMMEDIATE")
        try:
            source_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(sources)")
            }
            if "comment_policy" not in source_cols:
                conn.execute(
                    "ALTER TABLE sources ADD COLUMN comment_policy TEXT NOT NULL DEFAULT 'none'"
                )
            if "comment_policy_note" not in source_cols:
                conn.execute(
                    "ALTER TABLE sources ADD COLUMN comment_policy_note TEXT NOT NULL DEFAULT ''"
                )

            conn.execute(
                """UPDATE sources
                SET comment_policy='read_and_ai',
                    comment_policy_note='HN 官方公开 Algolia API（无需密钥），保留作者与原讨论链接，允许个人阅读与按需翻译总结'
                WHERE (lower(url) LIKE '%hn.algolia.com%' OR lower(url) LIKE '%news.ycombinator.com%')
                    AND comment_policy='none' AND comment_policy_note=''"""
            )
            conn.execute(
                """UPDATE sources
                SET comment_policy='read_only',
                    comment_policy_note='Lobsters 官方公开 JSON 接口（无需密钥），允许展示带出处原评论并回链原帖，默认不发送至第三方 AI'
                WHERE lower(url) LIKE '%lobste.rs%'
                    AND comment_policy='none' AND comment_policy_note=''"""
            )
            conn.execute(
                """UPDATE sources
                SET comment_policy='none',
                    comment_policy_note='V2EX 回复接口需个人令牌且受站方条款限制，未获免密评论授权，仅保留原讨论入口'
                WHERE lower(url) LIKE '%v2ex.com%'
                    AND comment_policy_note=''"""
            )

            conn.execute(
                """UPDATE ai_models
                SET capabilities = '["comments","events","full_translate","score","summary","title_translate","translate"]'
                WHERE capabilities IN (
                    '["title_translate"]',
                    '["full_translate","summary","title_translate","translate"]'
                )"""
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS post_scores (
                post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
                content_hash TEXT NOT NULL,
                rule_version TEXT NOT NULL DEFAULT 'score_v1',
                screen_status TEXT NOT NULL DEFAULT 'candidate',
                screen_reason TEXT NOT NULL DEFAULT '',
                is_candidate INTEGER NOT NULL DEFAULT 1,
                source_kind TEXT NOT NULL DEFAULT 'local',
                total_score INTEGER,
                tier TEXT NOT NULL DEFAULT 'normal',
                dim_info_value INTEGER,
                dim_depth INTEGER,
                dim_credibility INTEGER,
                dim_novelty INTEGER,
                dim_utility INTEGER,
                dim_expression INTEGER,
                tags_json TEXT NOT NULL DEFAULT '[]',
                reason TEXT NOT NULL DEFAULT '',
                evidence_note TEXT NOT NULL DEFAULT '',
                provider_name TEXT NOT NULL DEFAULT '',
                model_id TEXT NOT NULL DEFAULT '',
                result_id INTEGER REFERENCES ai_results(id) ON DELETE SET NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_post_scores_tier ON post_scores(tier, total_score DESC, post_id DESC)"
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS feed_snapshots (
                token TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT '',
                post_snapshot INTEGER NOT NULL,
                ordered_ids_json TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS post_comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                source_platform TEXT NOT NULL,
                source_name TEXT NOT NULL,
                external_id TEXT NOT NULL,
                author TEXT NOT NULL,
                body TEXT NOT NULL,
                url TEXT NOT NULL,
                published INTEGER,
                likes INTEGER,
                signal_kind TEXT NOT NULL DEFAULT 'local_selected',
                selection_reason TEXT NOT NULL DEFAULT '',
                fetched_at INTEGER NOT NULL,
                UNIQUE(post_id, source_platform, external_id)
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_post_comments_post ON post_comments(post_id, id ASC)"
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS post_comment_sync (
                post_id INTEGER PRIMARY KEY REFERENCES posts(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'empty',
                policy TEXT NOT NULL DEFAULT 'none',
                policy_note TEXT NOT NULL DEFAULT '',
                source_platform TEXT NOT NULL DEFAULT '',
                discussion_url TEXT NOT NULL DEFAULT '',
                total_sampled INTEGER NOT NULL DEFAULT 0,
                displayed_count INTEGER NOT NULL DEFAULT 0,
                signal_mode TEXT NOT NULL DEFAULT 'local_selected',
                error_message TEXT NOT NULL DEFAULT '',
                fetched_at INTEGER NOT NULL
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS event_clusters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                lead_post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
                method TEXT NOT NULL DEFAULT 'local',
                window_hours INTEGER NOT NULL DEFAULT 72,
                rule_version TEXT NOT NULL DEFAULT 'event_v1',
                content_hash TEXT NOT NULL DEFAULT '',
                provider_name TEXT NOT NULL DEFAULT '',
                model_id TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS event_cluster_members (
                cluster_id INTEGER NOT NULL REFERENCES event_clusters(id) ON DELETE CASCADE,
                post_id INTEGER NOT NULL UNIQUE REFERENCES posts(id) ON DELETE CASCADE,
                angle TEXT NOT NULL DEFAULT '报道',
                position INTEGER NOT NULL DEFAULT 0,
                added_at INTEGER NOT NULL,
                PRIMARY KEY(cluster_id, post_id)
            )""")

            conn.execute("""CREATE TABLE IF NOT EXISTS event_split_overrides (
                post_a INTEGER NOT NULL,
                post_b INTEGER NOT NULL,
                reason TEXT NOT NULL DEFAULT 'user_split',
                created_at INTEGER NOT NULL,
                PRIMARY KEY(post_a, post_b)
            )""")

            if _on_m9_step is not None:
                _on_m9_step(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES('m9_v1', ?)",
                (ts,),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _migrate_m10(directory, *, now=time, _on_m10_step=None):
    db_path = Path(directory) / "reader.sqlite"
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at INTEGER NOT NULL)"
        )
        if conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version='m10_v1'"
        ).fetchone():
            return

        ts = int(now())
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(
                """UPDATE ai_models
                SET capabilities = '["comments","edition","events","full_translate","score","summary","title_translate","translate"]'
                WHERE capabilities IN (
                    '["title_translate"]',
                    '["full_translate","summary","title_translate","translate"]',
                    '["comments","events","full_translate","score","summary","title_translate","translate"]'
                )"""
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS daily_editions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'preparing',
                generation_mode TEXT NOT NULL DEFAULT 'local_rule',
                fallback_note TEXT NOT NULL DEFAULT '',
                empty_reason TEXT NOT NULL DEFAULT '',
                window_hours INTEGER NOT NULL DEFAULT 24,
                backfilled INTEGER NOT NULL DEFAULT 0,
                rule_version TEXT NOT NULL DEFAULT 'edition_v1',
                provider_name TEXT NOT NULL DEFAULT '',
                model_id TEXT NOT NULL DEFAULT '',
                selection_stats_json TEXT NOT NULL DEFAULT '{}',
                candidates_json TEXT NOT NULL DEFAULT '[]',
                published_at INTEGER,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_daily_editions_date ON daily_editions(date_key DESC)"
            )

            conn.execute("""CREATE TABLE IF NOT EXISTS daily_edition_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                edition_id INTEGER NOT NULL REFERENCES daily_editions(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
                original_post_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                translated_title TEXT,
                source TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                link TEXT,
                discussion_url TEXT,
                image TEXT,
                published INTEGER,
                estimated_minutes INTEGER NOT NULL DEFAULT 1,
                reason TEXT NOT NULL DEFAULT '',
                reason_source TEXT NOT NULL DEFAULT 'local_rule',
                score_snapshot INTEGER,
                tier_snapshot TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                UNIQUE(edition_id, position),
                UNIQUE(edition_id, original_post_id)
            )""")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_daily_edition_items_edition ON daily_edition_items(edition_id, position ASC)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_daily_edition_items_orig_post ON daily_edition_items(original_post_id)"
            )

            if _on_m10_step is not None:
                _on_m10_step(conn)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES('m10_v1', ?)",
                (ts,),
            )
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _migrate_m11(directory, now):
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM schema_migrations WHERE version='m11_v1'").fetchone():
            return
        db.execute("""CREATE TABLE ai_monthly_archive (
            month_key TEXT PRIMARY KEY, requests INTEGER NOT NULL,
            settled_micro INTEGER NOT NULL, tokens INTEGER NOT NULL)""")
        # Feedback outlives posts. Never associate an orphan with a reused post id.
        db.execute("ALTER TABLE ai_feedback RENAME TO old_feedback")
        db.execute("""CREATE TABLE ai_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            post_id INTEGER REFERENCES posts(id) ON DELETE SET NULL,
            result_id INTEGER REFERENCES ai_results(id) ON DELETE SET NULL,
            target_type TEXT NOT NULL, issue_type TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '', result_model_id TEXT NOT NULL DEFAULT '',
            result_content_hash TEXT NOT NULL DEFAULT '', result_rule_version TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL)""")
        db.execute("INSERT INTO ai_feedback SELECT * FROM old_feedback")
        db.execute("DROP TABLE old_feedback")
        db.execute("CREATE INDEX idx_ai_feedback_post ON ai_feedback(post_id, created_at DESC)")
        db.execute("INSERT INTO schema_migrations VALUES('m11_v1', ?)", (int(now()),))


def _migrate_m12(directory, now):
    with database(directory) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM schema_migrations WHERE version='m12_v1'").fetchone():
            return
        db.execute("""CREATE TABLE learning_choice (
            id INTEGER PRIMARY KEY CHECK(id=1),
            choice TEXT NOT NULL,
            confirmed_at INTEGER NOT NULL
        )""")
        db.execute("""CREATE TABLE imported_signals (
            post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            occurred_at INTEGER NOT NULL,
            PRIMARY KEY(post_id, kind)
        )""")
        db.execute("INSERT INTO schema_migrations VALUES('m12_v1', ?)", (int(now()),))
