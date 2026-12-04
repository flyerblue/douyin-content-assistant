"""抖音开放 CLI 的原始返回 → 规范模型。

CLI 约定：外层 `{"ok": bool, "data": {...}, "error": {...}?}`，业务数据在 `data.data.*`。
本模块只做字段搬运与容错，不认识"资产"或"触发"。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 作品 ID 来自外部 JSON，会拼进文件名：只放行安全字符
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass(frozen=True)
class VideoRef:
    """一条作品的最小元信息（来自收藏 / 喜欢列表或作品详情）。"""

    video_id: str
    title: str = ""
    description: str = ""
    caption: str = ""
    author_name: str = ""
    author_unique_id: str = ""
    cover_url: str = ""
    share_url: str = ""
    published_at: int | None = None  # 作品发布时间，Unix 秒
    stats: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class EngagementItem:
    video: VideoRef
    collected: bool = False
    digged: bool = False


@dataclass(frozen=True)
class CommentRecord:
    """我在某条作品下发的评论（来自 `history comment`）。"""

    cid: str
    text: str
    video_id: str
    created_at: int  # Unix 秒
    reply_to_cid: str = ""


class DouyinPayloadError(ValueError):
    """返回结构不符合约定（不是业务错误，是字段缺失）。"""


def _nested(payload: object, *keys: str) -> dict:
    node: object = payload
    for key in keys:
        if not isinstance(node, dict):
            return {}
        node = node.get(key)
    return node if isinstance(node, dict) else {}


def _str(value: object) -> str:
    return "" if value is None else str(value)


def _int_or_none(value: object) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _author_from_related(related: dict, video_id: str) -> tuple[str, str]:
    """`RelatedUserInfo` 以 `<作品ID>.<序号>` 为键；取第一条的昵称与抖音号。"""
    for info in related.values():
        base = info.get("BaseInfo") if isinstance(info, dict) else None
        if isinstance(base, dict):
            return _str(base.get("Nickname")), _str(base.get("UniqueId"))
    return "", ""


def _cover_url(video_info: dict) -> str:
    cover = video_info.get("Cover")
    if not isinstance(cover, dict):
        return ""
    urls = cover.get("UrlList")
    if isinstance(urls, list):
        for item in urls:
            if isinstance(item, str) and item.startswith(("http://", "https://")):
                return item
            if isinstance(item, dict) and str(item.get("URL", "")).startswith(("http://", "https://")):
                return str(item["URL"])
    return ""


def _clean_share_url(url: str) -> str:
    """分享链接带 did / iid 等设备追踪参数，落盘前只保留到路径；非 http(s) 一律丢弃。"""
    if not url.startswith(("http://", "https://")):
        return ""
    return url.split("?", 1)[0]


def _video_from_item_info(item_info: dict, related: dict | None) -> VideoRef:
    base = item_info.get("BaseInfo")
    if not isinstance(base, dict) or base.get("Id") is None:
        raise DouyinPayloadError("ItemInfo.BaseInfo.Id 缺失")
    video_id = str(base["Id"])
    if not _VIDEO_ID_RE.match(video_id):
        raise DouyinPayloadError(f"非法作品 ID: {video_id[:40]!r}")
    author_name, author_unique = _author_from_related(related or {}, video_id)
    share = item_info.get("ShareInfo") if isinstance(item_info.get("ShareInfo"), dict) else {}
    stats_raw = item_info.get("StatisticsInfo") if isinstance(item_info.get("StatisticsInfo"), dict) else {}
    stats = {
        key: value
        for key, value in (
            ("digg", _int_or_none(stats_raw.get("DiggCountI64"))),
            ("comment", _int_or_none(stats_raw.get("CommentCountI64"))),
            ("share", _int_or_none(stats_raw.get("ShareCountI64"))),
            ("collect", _int_or_none(stats_raw.get("CollectCount"))),
        )
        if value is not None
    }
    video_info = item_info.get("VideoInfo") if isinstance(item_info.get("VideoInfo"), dict) else {}
    return VideoRef(
        video_id=video_id,
        title=_str(base.get("ItemTitle")) or _str(base.get("Desc")).split(" #")[0].strip(),
        description=_str(base.get("Desc")),
        caption=_str(base.get("Caption")),
        author_name=author_name,
        author_unique_id=author_unique,
        cover_url=_cover_url(video_info),
        share_url=_clean_share_url(_str(share.get("Url"))),
        published_at=_int_or_none(base.get("CreateTime")),
        stats=stats,
    )


def parse_engagement_list(payload: dict) -> list[EngagementItem]:
    """解析 `user favorites` / `user likes`：`data.data.Items[]`（兼容 `AwemeList`）。单条畸形不拖垮整页。"""
    data = _nested(payload, "data", "data")
    items = data.get("Items") or data.get("AwemeList") or []
    if not isinstance(items, list):
        raise DouyinPayloadError("作品列表字段不是数组")
    result: list[EngagementItem] = []
    for raw in items:
        if not isinstance(raw, dict) or not isinstance(raw.get("ItemInfo"), dict):
            continue
        if not isinstance(raw.get("RelatedUserInfo", {}), dict):
            raw["RelatedUserInfo"] = {}
        marker = raw["ItemInfo"].get("MarkerInfo")
        marker = marker if isinstance(marker, dict) else {}
        status = raw["ItemInfo"].get("StatusInfo")
        status = status if isinstance(status, dict) else {}
        try:
            video = _video_from_item_info(raw["ItemInfo"], raw.get("RelatedUserInfo"))
        except DouyinPayloadError:
            continue  # 一条坏数据不该让整个来源失败
        result.append(
            EngagementItem(
                video=video,
                collected=bool(marker.get("IsCollected")),
                digged=bool(status.get("IsUserDigged")),
            )
        )
    return result


def parse_comment_history(payload: dict) -> list[CommentRecord]:
    """解析 `history comment`：`data.data.comments[]`。"""
    data = _nested(payload, "data", "data")
    comments = data.get("comments") or []
    result: list[CommentRecord] = []
    for raw in comments:
        if not isinstance(raw, dict) or raw.get("cid") is None:
            continue
        result.append(
            CommentRecord(
                cid=str(raw["cid"]),
                text=_str(raw.get("text")),
                video_id=_str(raw.get("aweme_id")),
                created_at=_int_or_none(raw.get("create_time")) or 0,
                reply_to_cid=_str(raw.get("reply_to_reply_id")),
            )
        )
    return result


def parse_video_text(payload: dict) -> str:
    """解析 `video text`：`data.data.high_quality_text`。"""
    return _str(_nested(payload, "data", "data").get("high_quality_text"))


def parse_video_get(payload: dict, video_id: str) -> VideoRef | None:
    """解析 `video get`：`data.data.VideoInfo[作品ID]`；不存在时返回 None。"""
    data = _nested(payload, "data", "data")
    video_info = data.get("VideoInfo")
    if not isinstance(video_info, dict):
        return None
    entry = video_info.get(video_id) or video_info.get(str(video_id))
    if not isinstance(entry, dict):
        return None
    item_info = entry.get("ItemInfo")
    if not isinstance(item_info, dict):
        return None
    return _video_from_item_info(item_info, entry.get("RelatedUserInfo"))
