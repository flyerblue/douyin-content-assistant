"""分类器与 Markdown 渲染。"""

from douyin_content_assistant.assets.repository import Asset
from douyin_content_assistant.classifier import ContentKind, analyze_transcript, classify
from douyin_content_assistant.pipeline.renderer import render_markdown

from .conftest import load_fixture

CONTENT = load_fixture("video_text")["data"]["data"]["high_quality_text"]
VISUAL = "\n".join(
    [
        "舞蹈片段",
        "画面中一位舞者在练习室里随音乐起舞。",
        "https://example.com/k1.jpg",
        "镜头切换到全身动作。",
        "https://example.com/k2.jpg",
    ]
)


def test_analyze_transcript_splits_line_kinds():
    stats = analyze_transcript(CONTENT)
    assert stats.url_lines == 2
    assert stats.scene_lines >= 2
    assert stats.spoken_chars > 120


def test_heuristic_classifies_content_and_visual():
    content = classify("heuristic", CONTENT, {"min_spoken_chars": 120})
    assert content.kind is ContentKind.CONTENT
    visual = classify("heuristic", VISUAL, {"min_spoken_chars": 120})
    assert visual.kind is ContentKind.VISUAL
    assert "纯画面" in visual.reason


def test_threshold_is_configurable():
    assert classify("heuristic", VISUAL, {"min_spoken_chars": 0}).kind is ContentKind.CONTENT


def test_empty_and_unknown_strategy():
    assert classify("heuristic", "", {}).kind is ContentKind.UNKNOWN
    assert classify("none", CONTENT, {}).kind is ContentKind.UNKNOWN
    assert classify("mystery", CONTENT, {}).kind is ContentKind.UNKNOWN


def make_asset(**overrides) -> Asset:
    base = dict(
        id=1,
        video_id="7714745161825226019",
        source="favorite",
        title="世界想象史：赛博朋克",
        author_name="示例作者0",
        share_url="https://www.iesdouyin.com/share/video/7714745161825226019/",
        captured_at=1796380000000,
        content_kind="content",
        status="inbox",
        transcript=CONTENT,
        tags=["科技", "历史"],
    )
    base.update(overrides)
    return Asset(**base)


def test_render_markdown_has_frontmatter_and_body():
    text = render_markdown(make_asset(notes="我的笔记"))
    assert text.startswith("---\n")
    assert 'title: "世界想象史：赛博朋克"' in text
    assert 'tags: ["科技", "历史"]' in text
    assert "# 世界想象史：赛博朋克" in text
    assert "## 转写" in text and CONTENT.splitlines()[1] in text
    assert "## 笔记\n\n我的笔记" in text
    assert "## 来源" in text and "iesdouyin.com/share/video" in text


def test_render_without_transcript_shows_placeholder():
    text = render_markdown(make_asset(transcript=""))
    assert "（未取到转写文本）" in text
