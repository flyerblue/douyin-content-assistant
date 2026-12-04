"""SQLite 存储层：连接、建表迁移、线程安全的写事务。

所有模块只通过 `Database` 拿连接；写操作走 `transaction()`（进程内互斥锁 + BEGIN IMMEDIATE），
保证 Worker、调度线程和 API 并发写时不出现 "database is locked"。
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    author_name TEXT NOT NULL DEFAULT '',
    author_unique_id TEXT NOT NULL DEFAULT '',
    cover_url TEXT NOT NULL DEFAULT '',
    share_url TEXT NOT NULL DEFAULT '',
    published_at INTEGER,
    captured_at INTEGER NOT NULL,
    content_kind TEXT NOT NULL DEFAULT 'unknown',
    status TEXT NOT NULL DEFAULT 'inbox',
    transcript TEXT NOT NULL DEFAULT '',
    markdown_path TEXT NOT NULL DEFAULT '',
    distill TEXT NOT NULL DEFAULT '',
    distill_status TEXT NOT NULL DEFAULT 'none',
    level TEXT NOT NULL DEFAULT '',
    stats_json TEXT NOT NULL DEFAULT '{}',
    notes TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assets_status ON assets(status);
CREATE INDEX IF NOT EXISTS idx_assets_captured ON assets(captured_at DESC);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS asset_tags (
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (asset_id, tag_id)
);

CREATE TABLE IF NOT EXISTS trigger_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    video_id TEXT NOT NULL,
    comment_cid TEXT NOT NULL DEFAULT '',
    comment_text TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL DEFAULT '',
    level TEXT NOT NULL DEFAULT 'parse',
    occurred_at INTEGER NOT NULL,
    processed_at INTEGER,
    job_id INTEGER,
    UNIQUE(source, video_id, comment_cid)
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    asset_id INTEGER REFERENCES assets(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    log_json TEXT NOT NULL DEFAULT '[]',
    params_json TEXT NOT NULL DEFAULT '{}',
    created_at INTEGER NOT NULL,
    started_at INTEGER,
    finished_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, id);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at INTEGER NOT NULL,
    finished_at INTEGER,
    status TEXT NOT NULL,
    found INTEGER NOT NULL DEFAULT 0,
    created INTEGER NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT ''
);

-- 全文索引由 AssetRepository 手动维护（中文按字拆开写入，unicode61 才能匹配子串），不用触发器。
CREATE VIRTUAL TABLE IF NOT EXISTS assets_fts USING fts5(
    title, description, transcript, author_name, notes
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self.migrate()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def migrate(self) -> None:
        conn = self.connect()
        try:
            # WAL 是持久化设置，只在迁移时设一次；每次建连都设会多做一次锁检查
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.execute("DROP TABLE IF EXISTS settings")  # 早期遗留，设置一直走 settings.json
            # 旧库补列：CREATE IF NOT EXISTS 不会给已存在的表加新列
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
            if "params_json" not in columns:
                conn.execute("ALTER TABLE jobs ADD COLUMN params_json TEXT NOT NULL DEFAULT '{}'")
            # v0.2：触发层级。旧事件按 parse 处理，旧资产没有层级
            event_cols = conn.execute("PRAGMA table_info(trigger_events)").fetchall()
            event_columns = {row["name"] for row in event_cols}
            if "level" not in event_columns:
                conn.execute("ALTER TABLE trigger_events ADD COLUMN level TEXT NOT NULL DEFAULT 'parse'")
            asset_columns = {row["name"] for row in conn.execute("PRAGMA table_info(assets)").fetchall()}
            if "level" not in asset_columns:
                conn.execute("ALTER TABLE assets ADD COLUMN level TEXT NOT NULL DEFAULT ''")
            # 早期版本的 FTS 是 external-content 表（content='assets'），仓库现在手动维护它，必须重建
            fts = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'assets_fts'").fetchone()
            if fts and "content=" in (fts["sql"] or ""):
                conn.execute("DROP TABLE assets_fts")
                conn.executescript(
                    "CREATE VIRTUAL TABLE assets_fts USING fts5("
                    "title, description, transcript, author_name, notes)"
                )
                conn.execute("PRAGMA user_version = 2")
            if conn.execute("PRAGMA user_version").fetchone()[0] < 2:
                conn.execute("PRAGMA user_version = 2")
            # 早期版本用外部内容表 + 触发器维护 FTS；现改为仓库手动维护，旧触发器必须删掉
            for name in ("assets_fts_ai", "assets_fts_ad", "assets_fts_au"):
                conn.execute(f"DROP TRIGGER IF EXISTS {name}")
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """串行化写事务：锁 → BEGIN IMMEDIATE → 提交 / 回滚 → 释放锁。"""
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                conn.close()

    def read(self) -> sqlite3.Connection:
        """读连接；调用方负责 close。"""
        return self.connect()

    def scalar(self, sql: str, params: tuple = ()) -> object:
        conn = self.read()
        try:
            row = conn.execute(sql, params).fetchone()
        finally:
            conn.close()
        return row[0] if row else None
