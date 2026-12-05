from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS projects (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          active TEXT NOT NULL DEFAULT '是'
        );
        CREATE TABLE IF NOT EXISTS modules (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          name TEXT NOT NULL,
          path TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS changes (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          path TEXT NOT NULL,
          digest TEXT NOT NULL,
          state TEXT NOT NULL DEFAULT '待编',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS jobs (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          change_id INTEGER,
          kind TEXT NOT NULL,
          state TEXT NOT NULL,
          cache_hit TEXT NOT NULL DEFAULT '否',
          at TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS cache_entries (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          key_digest TEXT NOT NULL,
          artifact_fp TEXT NOT NULL,
          size_kb INTEGER NOT NULL,
          hits INTEGER NOT NULL DEFAULT 0,
          state TEXT NOT NULL DEFAULT '有效',
          at TEXT NOT NULL,
          write_seq INTEGER,
          evicted_at TEXT,
          evict_reason TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS artifacts (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          job_id INTEGER,
          name TEXT NOT NULL,
          fingerprint TEXT NOT NULL,
          size_kb INTEGER NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS policy (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          max_entries INTEGER NOT NULL,
          ttl_min INTEGER NOT NULL,
          auto_invalidate TEXT NOT NULL DEFAULT '是',
          freeze TEXT NOT NULL DEFAULT '否',
          evict_rule TEXT NOT NULL DEFAULT 'write_order'
        );
        CREATE TABLE IF NOT EXISTS inflight (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          target TEXT NOT NULL,
          state TEXT NOT NULL,
          policy_snap TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          detail TEXT NOT NULL DEFAULT '',
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          project_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        """
    )
    _migrate(conn)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate(conn: sqlite3.Connection) -> None:
    """旧库补列：腾位尺子、写入序、驱逐痕迹、编译队任务迹。"""
    policy_cols = _columns(conn, "policy")
    if policy_cols and "evict_rule" not in policy_cols:
        conn.execute(
            "ALTER TABLE policy ADD COLUMN evict_rule TEXT NOT NULL DEFAULT 'write_order'"
        )
    cache_cols = _columns(conn, "cache_entries")
    if cache_cols:
        if "write_seq" not in cache_cols:
            conn.execute("ALTER TABLE cache_entries ADD COLUMN write_seq INTEGER")
        if "evicted_at" not in cache_cols:
            conn.execute("ALTER TABLE cache_entries ADD COLUMN evicted_at TEXT")
        if "evict_reason" not in cache_cols:
            conn.execute("ALTER TABLE cache_entries ADD COLUMN evict_reason TEXT NOT NULL DEFAULT ''")
        # 历史格以 id 作为可核写入序的回退序列，保证旧夹具也能按先后裁决
        conn.execute(
            "UPDATE cache_entries SET write_seq=id WHERE write_seq IS NULL"
        )
    job_cols = _columns(conn, "jobs")
    if job_cols and "detail" not in job_cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
