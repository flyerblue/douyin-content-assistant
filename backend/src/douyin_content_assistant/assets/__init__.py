"""文本资产仓库。"""

from douyin_content_assistant.assets.repository import (
    STATUS_ARCHIVED,
    STATUS_INBOX,
    STATUS_READ,
    STATUSES,
    Asset,
    AssetRepository,
)

__all__ = ["Asset", "AssetRepository", "STATUSES", "STATUS_ARCHIVED", "STATUS_INBOX", "STATUS_READ"]
