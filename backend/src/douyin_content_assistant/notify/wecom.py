"""企业微信群机器人通知。

群机器人是成本最低的企微推送方式：不需要企业应用、审批和 corpid，只要一个 webhook。
`errcode != 0` 一律视为失败并带上 errmsg；webhook 未配置时由 `build_notifier` 回退到静默实现。
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from douyin_content_assistant.core.config import NotifySettings

WECOM_WEBHOOK_PREFIX = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send"


@dataclass(frozen=True)
class NotifyResult:
    ok: bool
    provider: str
    detail: str


class Notifier:
    name = "none"

    def send(self, title: str, body: str) -> NotifyResult:  # pragma: no cover - 协议声明
        raise NotImplementedError


class SilentNotifier(Notifier):
    name = "none"

    def send(self, title: str, body: str) -> NotifyResult:
        return NotifyResult(True, self.name, "未启用通知")


class WeComBotNotifier(Notifier):
    name = "wecom"

    def __init__(self, webhook: str, client: httpx.Client | None = None):
        if not webhook.startswith(WECOM_WEBHOOK_PREFIX):
            raise ValueError("企微 webhook 必须以 https://qyapi.weixin.qq.com/cgi-bin/webhook/send 开头")
        self.webhook = webhook
        self._client = client

    def send(self, title: str, body: str) -> NotifyResult:
        payload = {"msgtype": "text", "text": {"content": f"{title}\n\n{body}".strip()}}
        client = self._client or httpx.Client(timeout=10)
        try:
            response = client.post(self.webhook, json=payload)
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            return NotifyResult(False, self.name, f"请求失败：{exc}")
        finally:
            if self._client is None:
                client.close()
        errcode = int(data.get("errcode", -1))
        if errcode != 0:
            return NotifyResult(False, self.name, f"errcode={errcode} {data.get('errmsg', '')}")
        return NotifyResult(True, self.name, "已推送")


def build_notifier(settings: NotifySettings, client: httpx.Client | None = None) -> Notifier:
    if settings.provider == "wecom" and settings.webhook:
        return WeComBotNotifier(settings.webhook, client)
    return SilentNotifier()


class DynamicNotifier(Notifier):
    """每次发送时按当前设置重建通知器，设置页改 webhook 后无需重启。"""

    name = "dynamic"

    def __init__(self, store):
        self._store = store

    def send(self, title: str, body: str) -> NotifyResult:
        settings = self._store.get().pipeline.notify
        try:
            return build_notifier(settings).send(title, body)
        except ValueError as exc:
            return NotifyResult(False, "wecom", str(exc))
