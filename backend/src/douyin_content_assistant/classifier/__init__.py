"""内容分类：判断一条视频是"纯画面"还是"内容视频"。

默认启发式基于 `high_quality_text` 的行结构：该文本按行交错着 标题 / 口播转写 / 画面描述 / 关键帧 URL。
口播字符数低于阈值的（跳舞、风景、纯音乐）视为纯画面，跳过结构化与蒸馏，只登记元信息。
策略可换：注册表里新增一个 `strategy` 即可，参数由设置的 `pipeline.classify` 透传。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

SCENE_PREFIXES = ("画面", "图中", "视频中出现", "镜头")


class ContentKind(StrEnum):
    VISUAL = "visual"
    CONTENT = "content"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TranscriptStats:
    spoken_chars: int
    scene_lines: int
    url_lines: int
    total_lines: int


@dataclass(frozen=True)
class Classification:
    kind: ContentKind
    reason: str
    spoken_chars: int = 0


def analyze_transcript(text: str) -> TranscriptStats:
    spoken = scenes = urls = total = 0
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        total += 1
        if line.startswith(("http://", "https://")):
            urls += 1
        elif line.startswith(SCENE_PREFIXES):
            scenes += 1
        elif line.startswith("#"):
            continue  # 话题标签不是口播
        else:
            spoken += sum(1 for ch in line if ch.isalnum())
    return TranscriptStats(spoken, scenes, urls, total)


def classify_heuristic(transcript: str, min_spoken_chars: int) -> Classification:
    stats = analyze_transcript(transcript)
    if stats.total_lines == 0:
        return Classification(ContentKind.UNKNOWN, "没有取到转写文本", 0)
    if stats.spoken_chars < min_spoken_chars:
        reason = (
            f"口播仅 {stats.spoken_chars} 字（阈值 {min_spoken_chars}），"
            f"画面描述 {stats.scene_lines} 行，判为纯画面"
        )
        return Classification(ContentKind.VISUAL, reason, stats.spoken_chars)
    reason = f"口播 {stats.spoken_chars} 字，判为内容视频"
    return Classification(ContentKind.CONTENT, reason, stats.spoken_chars)


Classifier = Callable[[str, dict], Classification]


def _none(transcript: str, params: dict) -> Classification:
    return Classification(ContentKind.UNKNOWN, "分类策略为 none，未分类")


CLASSIFIERS: dict[str, Classifier] = {
    "heuristic": lambda text, params: classify_heuristic(
        text, int(params.get("min_spoken_chars", 120))
    ),
    "none": _none,
}


def classify(strategy: str, transcript: str, params: dict) -> Classification:
    classifier = CLASSIFIERS.get(strategy)
    if classifier is None:
        return Classification(ContentKind.UNKNOWN, f"未知分类策略 {strategy}，未分类")
    return classifier(transcript, params)
