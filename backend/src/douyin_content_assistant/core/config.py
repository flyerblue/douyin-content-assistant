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

from pydantic import BaseModel, Field, field_validator, model_validator

AgentName = Literal["claude", "codex"]
SkillName = Literal["none", "cangjie", "nuwa", "agent"]
LevelName = Literal["save", "parse", "distill"]

# 层级的中文含义：前端徽章、日志、通知都用这一份
LEVEL_LABELS: dict[str, str] = {"save": "保存", "parse": "解析", "distill": "蒸馏"}
# 同一作品被多次触发时层级只升不降：save < parse < distill
LEVEL_RANK: dict[str, int] = {"save": 0, "parse": 1, "distill": 2}


class TriggerLevel(BaseModel):
    """一个评论前缀对应的处理层级。

    prefix 是评论开头（ASCII 不区分大小写），后面跟的文本作为提示词：
    save 层级写进笔记；parse / distill 层级交给 agent。
    """

    prefix: str = Field(min_length=1, max_length=20)
    level: LevelName
    label: str = ""

    @field_validator("prefix")
    @classmethod
    def _clean_prefix(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("触发前缀不能为空")
        if any(ch.isspace() for ch in text):
            raise ValueError("触发前缀不能包含空白")
        return text

    @model_validator(mode="after")
    def _default_label(self) -> TriggerLevel:
        if not self.label.strip():
            self.label = LEVEL_LABELS.get(self.level, self.level)
        return self


class TriggerSettings(BaseModel):
    """触发来源与层级。收藏默认开，点赞 / 评论默认关。

    - 评论触发：按 `levels` 的前缀匹配，前缀后面是提示词；
    - 收藏 / 点赞触发：没有评论，落在 `favorite_level`。
    """

    favorite: bool = True
    like: bool = False
    comment: bool = False
    levels: list[TriggerLevel] = Field(
        default_factory=lambda: [
            TriggerLevel(prefix="bc", level="save"),
            TriggerLevel(prefix="jx", level="parse"),
            TriggerLevel(prefix="zl", level="distill"),
            TriggerLevel(prefix="解析", level="parse"),
        ]
    )
    favorite_level: LevelName = "parse"
    like_level: LevelName = "parse"
    comment_lookback_hours: int = Field(default=72, ge=1, le=24 * 30)
    poll_page_size: int = Field(default=20, ge=1, le=30)

    @field_validator("levels")
    @classmethod
    def _unique_prefixes(cls, value: list[TriggerLevel]) -> list[TriggerLevel]:
        seen: set[str] = set()
        for item in value:
            key = item.prefix.lower()
            if key in seen:
                raise ValueError(f"触发前缀重复：{item.prefix}")
            seen.add(key)
        if not value:
            raise ValueError("至少需要一个触发前缀")
        return value

    def rules(self) -> list[tuple[str, str, str]]:
        """给规则引擎用的 (前缀, 层级, 标签) 列表。"""
        return [(item.prefix, item.level, item.label) for item in self.levels]


class ClassifySettings(BaseModel):
    strategy: Literal["heuristic", "none"] = "heuristic"
    # 口播字符数低于该值视为纯画面视频（跳舞、风景等）
    min_spoken_chars: int = Field(default=120, ge=0)


class StructureSettings(BaseModel):
    enabled: bool = True


class DistillSettings(BaseModel):
    """蒸馏步骤：none 跳过；cangjie / nuwa 走 skill 步骤；agent 直接送提示词。

    `min_spoken_chars` 只作用于解析层级（jx）的"选择性蒸馏"：口播太少的内容视频不值得花一次 agent 调用。
    """

    skill: SkillName = "none"
    agent: str = "claude"
    params: dict[str, Any] = Field(default_factory=dict)
    min_spoken_chars: int = Field(default=300, ge=0)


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
    """agent 命令模板：prompt 固定走 stdin；`{output}` 会替换成临时文件，优先读它作为结果。

    `max_prompt_chars` 限制送进 agent 的总字符数（含 SKILL.md），超出部分从视频正文末尾截断并记日志。
    

    claude 默认禁掉写盘 / 联网 / 子代理工具：仓颉、女娲的 SKILL.md 会诱导 agent 建目录、开子代理，
    无人值守下这些既慢又会污染工作区；禁工具后它只能把产出合并成一篇 Markdown 输出。
    """

    commands: dict[str, list[str]] = Field(
        default_factory=lambda: {
            "claude": [
                "claude",
                "-p",
                "--disallowedTools",
                "Bash,Write,Edit,MultiEdit,NotebookEdit,WebFetch,WebSearch,Task",
            ],
            "codex": ["codex", "exec", "--output-last-message", "{output}", "-"],
        }
    )
    timeout_seconds: int = Field(default=900, ge=10)
    max_prompt_chars: int = Field(default=60_000, ge=5_000)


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


def _deep_merge(base: dict, changes: dict) -> dict:
    """嵌套字典递归合并；列表与标量按新值替换。只改 notify.on_new_asset 不会清掉 webhook。"""
    merged = dict(base)
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def validate_wecom_webhook(url: str) -> str | None:
    """返回错误说明；合法返回 None。只接受企微官方域名下的 webhook/send 且带 key。"""
    from urllib.parse import urlsplit

    parts = urlsplit(url.strip())
    if parts.scheme != "https" or parts.hostname != "qyapi.weixin.qq.com":
        return "webhook 必须是 https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=…"
    if parts.path != "/cgi-bin/webhook/send" or not parts.query.startswith("key="):
        return "webhook 路径或 key 不正确"
    return None


_LEGACY_CLAUDE_COMMAND = ["claude", "-p"]
_LEGACY_TRIGGER_KEYS = ("comment_prefixes", "agent_prefix")


def _migrate(raw: dict) -> dict:
    """旧版 settings.json 的就地迁移：删掉弃用键，把旧的无防护 claude 命令升到带禁工具的新默认。"""
    if not isinstance(raw, dict):
        return raw
    triggers = raw.get("triggers")
    if isinstance(triggers, dict):
        for key in _LEGACY_TRIGGER_KEYS:
            triggers.pop(key, None)
    agents = raw.get("agents")
    if isinstance(agents, dict) and agents.get("commands", {}).get("claude") == _LEGACY_CLAUDE_COMMAND:
        agents["commands"]["claude"] = AgentsSettings().commands["claude"]
    return raw


class SettingsStore:
    """线程安全的设置仓库：内存中的当前值 + JSON 文件落盘。"""

    def __init__(self, data_dir: Path):
        self._path = data_dir / "settings.json"
        self._lock = threading.RLock()
        self._settings = self._load()

    def _load(self) -> Settings:
        if self._path.is_file():
            raw = json.loads(self._path.read_text("utf-8"))
            raw = _migrate(raw)
            return Settings.model_validate(raw)
        return Settings()

    def get(self) -> Settings:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def update(self, changes: dict[str, Any]) -> Settings:
        with self._lock:
            merged = _deep_merge(self._settings.model_dump(mode="json"), changes)
            self._settings = Settings.model_validate(merged)
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(self._settings.model_dump(mode="json"), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return self._settings.model_copy(deep=True)
