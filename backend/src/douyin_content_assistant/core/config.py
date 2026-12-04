"""设置模型与持久化。

设置是运行时唯一可变的全局配置：默认值写在模型里，用户改动落在 `<data_dir>/settings.json`，
加载时与默认值合并（缺键补默认、未知键忽略），避免版本升级后旧配置把程序卡死。
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AgentName = Literal["claude", "codex"]
SkillName = Literal["none", "cangjie", "nuwa", "agent"]


class TriggerSettings(BaseModel):
    """触发来源与评论规则。收藏默认开，点赞 / 评论默认关。"""

    favorite: bool = True
    like: bool = False
    comment: bool = False
    comment_prefixes: list[str] = Field(default_factory=lambda: ["解析", "jx", "T"])
    agent_prefix: str = "jx"
    comment_lookback_hours: int = Field(default=72, ge=1, le=24 * 30)
    poll_page_size: int = Field(default=20, ge=1, le=30)

    @field_validator("comment_prefixes")
    @classmethod
    def _strip_prefixes(cls, value: list[str]) -> list[str]:
        """去空白、去重并保持顺序；空串丢弃，否则任何评论都会命中。"""
        seen: list[str] = []
        for item in value:
            text = item.strip()
            if text and text not in seen:
                seen.append(text)
        return seen


class ClassifySettings(BaseModel):
    strategy: Literal["heuristic", "none"] = "heuristic"
    # 口播字符数低于该值视为纯画面视频（跳舞、风景等）
    min_spoken_chars: int = Field(default=120, ge=0)


class StructureSettings(BaseModel):
    enabled: bool = True


class DistillSettings(BaseModel):
    """蒸馏步骤：none 跳过；cangjie / nuwa 走 skill 步骤；agent 直接送提示词。"""

    skill: SkillName = "none"
    agent: str = "claude"
    params: dict[str, Any] = Field(default_factory=dict)


class NotifySettings(BaseModel):
    provider: Literal["none", "wecom"] = "none"
    webhook: str = ""
    on_new_asset: bool = True
    on_job_failed: bool = False


class PipelineSettings(BaseModel):
    classify: ClassifySettings = Field(default_factory=ClassifySettings)
    structure: StructureSettings = Field(default_factory=StructureSettings)
    distill: DistillSettings = Field(default_factory=DistillSettings)
    notify: NotifySettings = Field(default_factory=NotifySettings)


class SkillsSettings(BaseModel):
    """仓颉 / 女娲 skill 的 SKILL.md 位置；蒸馏时读取说明并连同参数交给 agent。"""

    cangjie_path: str = "~/.agents/skills/cangjie-skill/SKILL.md"
    nuwa_path: str = "~/.agents/skills/nuwa-skill/SKILL.md"


class AgentsSettings(BaseModel):
    """agent 命令模板：prompt 固定走 stdin；`{output}` 会替换成临时文件，优先读它作为结果。"""

    commands: dict[str, list[str]] = Field(
        default_factory=lambda: {
            "claude": ["claude", "-p"],
            "codex": ["codex", "exec", "--output-last-message", "{output}", "-"],
        }
    )
    timeout_seconds: int = Field(default=900, ge=10)


class Settings(BaseModel):
    # 留空表示自动探测（PATH → %LOCALAPPDATA%\douyin-open-cli\bin）
    cli_path: str = ""
    poll_interval_minutes: float = Field(default=5, ge=0.5)
    poll_on_startup: bool = True
    triggers: TriggerSettings = Field(default_factory=TriggerSettings)
    pipeline: PipelineSettings = Field(default_factory=PipelineSettings)
    skills: SkillsSettings = Field(default_factory=SkillsSettings)
    agents: AgentsSettings = Field(default_factory=AgentsSettings)
    host: str = "127.0.0.1"
    port: int = Field(default=18790, ge=1024, le=65535)


def default_data_dir() -> Path:
    """数据目录：Windows 放 %LOCALAPPDATA%，其他系统放 XDG 数据目录。"""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "douyin-content-assistant"


class SettingsStore:
    """线程安全的设置仓库：内存中的当前值 + JSON 文件落盘。"""

    def __init__(self, data_dir: Path):
        self._path = data_dir / "settings.json"
        self._lock = threading.RLock()
        self._settings = self._load()

    def _load(self) -> Settings:
        if self._path.is_file():
            raw = json.loads(self._path.read_text("utf-8"))
            return Settings.model_validate(raw)
        return Settings()

    def get(self) -> Settings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def update(self, changes: dict[str, Any]) -> Settings:
        with self._lock:
            merged = self._settings.model_dump(mode="json")
            for key, value in changes.items():
                if isinstance(value, dict) and isinstance(merged.get(key), dict):
                    merged[key] = {**merged[key], **value}
                else:
                    merged[key] = value
            self._settings = Settings.model_validate(merged)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(self._settings.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return self._settings.model_copy(deep=True)
