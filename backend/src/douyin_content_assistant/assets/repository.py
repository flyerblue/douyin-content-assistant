"""文本资产仓库：唯一的资产读写入口。

资产 = 一条抖音作品在本地的落地（元信息 + 转写 + Markdown 路径 + 蒸馏结果 + 用户的状态/标签/笔记）。
同一作品只存一条（`video_id` 唯一），不同触发来源共用同一条资产。
"""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass, field

from douyin_content_assistant.core.config import LEVEL_RANK
from douyin_content_assistant.core.db import Database
from douyin_content_assistant.douyin.parsers import VideoRef

STATUS_INBOX = "inbox"
STATUS_READ = "read"
STATUS_ARCHIVED = "archived"
STATUSES = (STATUS_INBOX, STATUS_READ, STATUS_ARCHIVED)

_KINDS = ("visual", "content", "unknown")
_UPDATABLE = {
    "title",
    "description",
    "caption",
    "author_name",
    "author_unique_id",
    "cover_url",
    "share_url",
    "published_at",
    "content_kind",
    "status",
    "transcript",
    "markdown_path",
    "distill",
    "distill_status",
    "level",
    "stats_json",
    "notes",
}


@dataclass
class Asset:
    id: int
    video_id: str
    source: str
    title: str
    description: str = ""
    caption: str = ""
    author_name: str = ""
    author_unique_id: str = ""
    cover_url: str = ""
    share_url: str = ""
    published_at: int | None = None
    captured_at: int = 0
    content_kind: str = "unknown"
    status: str = STATUS_INBOX
    transcript: str = ""
    markdown_path: str = ""
    distill: str = ""
    distill_status: str = "none"
    level: str = ""  # 最近一次触发层级：save / parse / distill；收藏触发也可能带
    stats: dict = field(default_factory=dict)
    notes: str = ""
    updated_at: int = 0
    tags: list[str] = field(default_factory=list)


def _now_ms() -> int:
    return int(time.time() * 1000)


_CJK_RANGES = (
    (0x2E80, 0x9FFF),  # CJK 部首 ~ 汉字（含 3000 段标点）
    (0xF900, 0xFAFF),  # 兼容汉字
    (0xFF00, 0xFFEF),  # 全角标点
    (0x3040, 0x30FF),  # 平假名 / 片假名
    (0xAC00, 0xD7AF),  # 谚文
)


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def fts_text(value: str) -> str:
    """给 FTS5 的索引文本：CJK 字符前后各插一个空格，其余保持原样。

    unicode61 分词器把连续汉字当成一个词，"待删除" 永远匹配不到 "待删除的关键词"；
    按字拆开后，短语查询 `"待 删 除"` 就等价于子串匹配。
    """
    return "".join(f" {ch} " if _is_cjk(ch) else ch for ch in value or "")


def _fts_query(q: str) -> str:
    """用户输入按空白切词；每个词按 fts_text 同样规则拆成短语，避免 FTS5 把 `(`、`-` 当语法。"""
    parts: list[str] = []
    for token in q.split():
        if not token:
            continue
        spaced = " ".join(part for part in fts_text(token).split() if part)
        parts.append('"' + spaced.replace('"', '""') + '"')
    return " ".join(parts)


_FTS_COLUMNS = ("title", "description", "transcript", "author_name", "notes")


def _write_fts(conn: sqlite3.Connection, asset_id: int, values: dict) -> None:
    """整行重写 FTS：先删后插，避免 UPDATE 语义在不同 FTS5 版本上的差异。"""
    conn.execute("DELETE FROM assets_fts WHERE rowid = ?", (asset_id,))
    marks = ", ".join(["?"] * len(_FTS_COLUMNS))
    conn.execute(
        f"INSERT INTO assets_fts (rowid, {', '.join(_FTS_COLUMNS)}) VALUES (?, {marks})",
        (asset_id, *(fts_text(str(values.get(col, ""))) for col in _FTS_COLUMNS)),
    )


def _refresh_fts(conn: sqlite3.Connection, asset_id: int) -> None:
    row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
    if row is not None:
        _write_fts(conn, asset_id, dict(row))


def _row_to_asset(row: sqlite3.Row, tags: list[str]) -> Asset:
    data = dict(row)
    stats_raw = data.pop("stats_json", "{}")
    try:
        stats = json.loads(stats_raw) if stats_raw else {}
    except json.JSONDecodeError:
        stats = {}
    return Asset(tags=tags, stats=stats, **data)


class AssetRepository:
    def __init__(self, db: Database, clock=_now_ms):
        self.db = db
        self.clock = clock

    # ---- 写 ----

    def upsert_from_video(self, video: VideoRef, source: str, level: str = "") -> tuple[Asset, bool]:
        """按 video_id 插入或刷新元信息；返回 (资产, 是否新建)。level 为空时不覆盖已有层级。"""
        ts = self.clock()
        with self.db.transaction() as conn:
            row = conn.execute("SELECT id FROM assets WHERE video_id = ?", (video.video_id,)).fetchone()
            if row is None:
                cur = conn.execute(
                    """INSERT INTO assets (video_id, source, title, description, caption, author_name,
                           author_unique_id, cover_url, share_url, published_at, captured_at,
                           stats_json, level, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        video.video_id,
                        source,
                        video.title,
                        video.description,
                        video.caption,
                        video.author_name,
                        video.author_unique_id,
                        video.cover_url,
                        video.share_url,
                        video.published_at,
                        ts,
                        json.dumps(video.stats, ensure_ascii=False),
                        level,
                        ts,
                    ),
                )
                _refresh_fts(conn, int(cur.lastrowid))
                return self._get_conn(conn, int(cur.lastrowid)), True
            asset_id = int(row["id"])
            # 刷新元信息时不用空值覆盖：列表里拿到的标题 / 作者，不能被只有 ID 的详情引用抹掉
            conn.execute(
                """UPDATE assets SET
                       title = COALESCE(NULLIF(?, ''), title),
                       description = COALESCE(NULLIF(?, ''), description),
                       caption = COALESCE(NULLIF(?, ''), caption),
                       author_name = COALESCE(NULLIF(?, ''), author_name),
                       author_unique_id = COALESCE(NULLIF(?, ''), author_unique_id),
                       cover_url = COALESCE(NULLIF(?, ''), cover_url),
                       share_url = COALESCE(NULLIF(?, ''), share_url),
                       published_at = COALESCE(?, published_at),
                       stats_json = CASE WHEN ? != '{}' THEN ? ELSE stats_json END,
                       level = CASE
                           WHEN ? >= CASE level WHEN 'save' THEN 0 WHEN 'parse' THEN 1
                                              WHEN 'distill' THEN 2 ELSE -1 END THEN ?
                           ELSE level END,
                       updated_at = ?
                   WHERE id = ?""",
                (
                    video.title,
                    video.description,
                    video.caption,
                    video.author_name,
                    video.author_unique_id,
                    video.cover_url,
                    video.share_url,
                    video.published_at,
                    json.dumps(video.stats, ensure_ascii=False),
                    json.dumps(video.stats, ensure_ascii=False),
                    LEVEL_RANK.get(level, 0) if level else -1,
                    level,
                    ts,
                    asset_id,
                ),
            )
            _refresh_fts(conn, asset_id)
            return self._get_conn(conn, asset_id), False

    def update(self, asset_id: int, **fields) -> Asset | None:
        """更新允许的字段；content_kind / status 不合法时抛 ValueError。"""
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"不可更新字段: {sorted(unknown)}")
        if "status" in fields and fields["status"] not in STATUSES:
            raise ValueError(f"非法状态: {fields['status']}")
        if "content_kind" in fields and fields["content_kind"] not in _KINDS:
            raise ValueError(f"非法内容类型: {fields['content_kind']}")
        if not fields:
            return self.get(asset_id)
        fields["updated_at"] = self.clock()
        if "stats" in fields:
            fields["stats_json"] = json.dumps(fields.pop("stats"), ensure_ascii=False)
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with self.db.transaction() as conn:
            cur = conn.execute(f"UPDATE assets SET {assignments} WHERE id = ?", (*fields.values(), asset_id))
            if cur.rowcount == 0:
                return None
            if any(key in _FTS_COLUMNS for key in fields):
                _refresh_fts(conn, asset_id)
            return self._get_conn(conn, asset_id)

    def set_tags(self, asset_id: int, names: list[str]) -> list[str]:
        cleaned: list[str] = []
        for name in names:
            text = (name or "").strip()
            if text and text not in cleaned:
                cleaned.append(text)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM asset_tags WHERE asset_id = ?", (asset_id,))
            for name in cleaned:
                conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
                conn.execute(
                    """INSERT OR IGNORE INTO asset_tags (asset_id, tag_id)
                       SELECT ?, id FROM tags WHERE name = ?""",
                    (asset_id, name),
                )
            conn.execute("UPDATE assets SET updated_at = ? WHERE id = ?", (self.clock(), asset_id))
        return cleaned

    def delete(self, asset_id: int) -> bool:
        with self.db.transaction() as conn:
            cur = conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            if cur.rowcount == 1:
                conn.execute("DELETE FROM assets_fts WHERE rowid = ?", (asset_id,))
            return cur.rowcount == 1

    # ---- 读 ----

    def get(self, asset_id: int) -> Asset | None:
        conn = self.db.read()
        try:
            return self._get_conn(conn, asset_id)
        finally:
            conn.close()

    def get_by_video_id(self, video_id: str) -> Asset | None:
        conn = self.db.read()
        try:
            row = conn.execute("SELECT * FROM assets WHERE video_id = ?", (video_id,)).fetchone()
            return self._to_asset(conn, row) if row else None
        finally:
            conn.close()

    def search(
        self,
        q: str = "",
        kind: str = "",
        status: str = "",
        tag: str = "",
        source: str = "",
        level: str = "",
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[Asset], int]:
        """组合筛选 + 分页；q 走 FTS5（标题/简介/转写/作者/笔记），空格分词为 AND。"""
        where: list[str] = []
        params: list[object] = []
        joins = ""
        if q.strip():
            where.append("assets.id IN (SELECT rowid FROM assets_fts WHERE assets_fts MATCH ?)")
            params.append(_fts_query(q))
        if kind:
            where.append("assets.content_kind = ?")
            params.append(kind)
        if status:
            where.append("assets.status = ?")
            params.append(status)
        if source:
            where.append("assets.source = ?")
            params.append(source)
        if level:
            where.append("assets.level = ?")
            params.append(level)
        if tag:
            joins = """ JOIN asset_tags ON asset_tags.asset_id = assets.id
                       JOIN tags ON tags.id = asset_tags.tag_id"""
            where.append("tags.name = ?")
            params.append(tag)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        page = max(1, page)
        page_size = max(1, min(page_size, 200))
        conn = self.db.read()
        try:
            count_sql = f"SELECT COUNT(DISTINCT assets.id) FROM assets{joins}{clause}"
            total = conn.execute(count_sql, params).fetchone()[0]
            rows = conn.execute(
                f"""SELECT DISTINCT assets.* FROM assets{joins}{clause}
                    ORDER BY assets.captured_at DESC, assets.id DESC LIMIT ? OFFSET ?""",
                (*params, page_size, (page - 1) * page_size),
            ).fetchall()
            return [self._to_asset(conn, row) for row in rows], int(total)
        finally:
            conn.close()

    def list_tags(self) -> list[dict]:
        conn = self.db.read()
        try:
            rows = conn.execute(
                """SELECT tags.name, COUNT(asset_tags.asset_id) AS count
                   FROM tags LEFT JOIN asset_tags ON asset_tags.tag_id = tags.id
                   GROUP BY tags.id ORDER BY count DESC, tags.name"""
            ).fetchall()
        finally:
            conn.close()
        return [{"name": row["name"], "count": int(row["count"])} for row in rows]

    def export_all(self) -> list[Asset]:
        conn = self.db.read()
        try:
            rows = conn.execute("SELECT * FROM assets ORDER BY captured_at DESC, id DESC").fetchall()
            return [self._to_asset(conn, row) for row in rows]
        finally:
            conn.close()

    def stats(self) -> dict:
        conn = self.db.read()
        try:
            total = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
            by_status = "SELECT COUNT(*) FROM assets WHERE status = ?"
            inbox = conn.execute(by_status, (STATUS_INBOX,)).fetchone()[0]
            by_kind = "SELECT COUNT(*) FROM assets WHERE content_kind = ?"
            content = conn.execute(by_kind, ("content",)).fetchone()[0]
            visual = conn.execute(by_kind, ("visual",)).fetchone()[0]
        finally:
            conn.close()
        return {"total": total, "inbox": inbox, "content": content, "visual": visual}

    # ---- 内部 ----

    def _get_conn(self, conn: sqlite3.Connection, asset_id: int) -> Asset | None:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
        return self._to_asset(conn, row) if row else None

    @staticmethod
    def _to_asset(conn: sqlite3.Connection, row: sqlite3.Row) -> Asset:
        tags = [
            r["name"]
            for r in conn.execute(
                """SELECT tags.name FROM tags JOIN asset_tags ON asset_tags.tag_id = tags.id
                   WHERE asset_tags.asset_id = ? ORDER BY tags.name""",
                (row["id"],),
            ).fetchall()
        ]
        return _row_to_asset(row, tags)
