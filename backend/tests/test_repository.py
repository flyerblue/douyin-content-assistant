"""资产仓库：幂等 upsert、FTS 搜索、筛选分页、标签、删除。"""

import pytest

from douyin_content_assistant.assets.repository import STATUS_READ, AssetRepository
from douyin_content_assistant.douyin.parsers import VideoRef


def ref(video_id="1", title="视频", **kw) -> VideoRef:
    fields = {"video_id": video_id, "title": title, "author_name": "作者"}
    fields.update(kw)
    return VideoRef(**fields)


def test_upsert_and_search(db):
    repo = AssetRepository(db)
    asset, created = repo.upsert_from_video(ref("1", "赛博朋克想象史"), "favorite")
    assert created is True and asset.id == 1 and asset.status == "inbox"
    repo.update(asset.id, transcript="赛博朋克的核心是权力与技术的关系", content_kind="content", notes="待整理")
    again, created_again = repo.upsert_from_video(ref("1", "赛博朋克想象史（更新）", author_name="新作者"), "like")
    assert created_again is False and again.id == asset.id
    assert again.title.endswith("（更新）") and again.author_name == "新作者"
    assert again.transcript.startswith("赛博朋克")  # 刷新元信息不丢转写

    # 只有 ID 的引用（详情不可用时）不能把已有标题 / 作者抹掉
    sparse, _ = repo.upsert_from_video(VideoRef(video_id="1"), "comment")
    assert sparse.title.endswith("（更新）") and sparse.author_name == "新作者"

    hits, total = repo.search(q="权力")
    assert total == 1 and hits[0].id == asset.id
    hits, total = repo.search(q="权力 不存在词")
    assert total == 0
    hits, total = repo.search(q="待整理")  # 笔记也在索引里
    assert total == 1


def test_filters_pagination_and_tags(db):
    repo = AssetRepository(db)
    for i in range(3):
        asset, _ = repo.upsert_from_video(ref(str(i), f"视频{i}"), "favorite" if i < 2 else "like")
        repo.update(asset.id, content_kind="content" if i == 0 else "visual")
    repo.set_tags(1, ["科技", " 历史 ", "科技", ""])
    assert [a.id for a in repo.search(kind="content")[0]] == [1]
    assert repo.search(kind="visual")[1] == 2
    assert repo.search(source="like")[1] == 1
    assert [a.id for a in repo.search(tag="科技")[0]] == [1]
    items, total = repo.search(page=2, page_size=2)
    assert total == 3 and len(items) == 1
    assert repo.list_tags() == [{"name": "历史", "count": 1}, {"name": "科技", "count": 1}]


def test_update_validation_and_status_flow(db):
    repo = AssetRepository(db)
    asset, _ = repo.upsert_from_video(ref(), "favorite")
    with pytest.raises(ValueError):
        repo.update(asset.id, status="bogus")
    with pytest.raises(ValueError):
        repo.update(asset.id, content_kind="bogus")
    with pytest.raises(ValueError):
        repo.update(asset.id, video_id="hack")
    assert repo.update(asset.id, status=STATUS_READ).status == STATUS_READ
    assert repo.update(999, status=STATUS_READ) is None


def test_delete_removes_asset_and_fts(db):
    repo = AssetRepository(db)
    asset, _ = repo.upsert_from_video(ref("9", "待删除的关键词"), "favorite")
    assert repo.search(q="待删除")[1] == 1
    assert repo.delete(asset.id) is True
    assert repo.get(asset.id) is None
    assert repo.search(q="待删除")[1] == 1 - 1
    assert repo.delete(asset.id) is False
    assert repo.stats()["total"] == 0


def test_export_all_order(db):
    repo = AssetRepository(db)
    a, _ = repo.upsert_from_video(ref("a"), "favorite")
    b, _ = repo.upsert_from_video(ref("b"), "favorite")
    assert [x.video_id for x in repo.export_all()] == ["b", "a"]
