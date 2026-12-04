"""企微通知：群机器人 webhook、错误码、设置切换。"""

import httpx
import pytest

from douyin_content_assistant.core.config import NotifySettings
from douyin_content_assistant.notify.wecom import (
    DynamicNotifier,
    SilentNotifier,
    WeComBotNotifier,
    build_notifier,
)

WEBHOOK = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=abc"


def test_wecom_success_and_errcode():
    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        assert body["msgtype"] == "text" and "新资产" in body["text"]["content"]
        return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})

    notifier = WeComBotNotifier(WEBHOOK, client=httpx.Client(transport=httpx.MockTransport(handler)))
    result = notifier.send("抖音内容助手 · 新资产", "标题\n链接")
    assert result.ok and result.provider == "wecom"

    failing = WeComBotNotifier(
        WEBHOOK, client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"errcode": 93000, "errmsg": "invalid webhook"})))
    )
    result = failing.send("t", "b")
    assert not result.ok and "93000" in result.detail and "invalid webhook" in result.detail


def test_wecom_network_error_and_bad_webhook():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    notifier = WeComBotNotifier(WEBHOOK, client=httpx.Client(transport=httpx.MockTransport(handler)))
    result = notifier.send("t", "b")
    assert not result.ok and "请求失败" in result.detail
    with pytest.raises(ValueError):
        WeComBotNotifier("https://evil.example.com/webhook")


def test_build_notifier_defaults_to_silent():
    assert isinstance(build_notifier(NotifySettings()), SilentNotifier)
    assert isinstance(build_notifier(NotifySettings(provider="wecom")), SilentNotifier)
    assert isinstance(build_notifier(NotifySettings(provider="wecom", webhook=WEBHOOK)), WeComBotNotifier)


def test_dynamic_notifier_follows_settings(data_dir):
    from douyin_content_assistant.core.config import SettingsStore

    store = SettingsStore(data_dir)
    notifier = DynamicNotifier(store)
    assert notifier.send("t", "b").ok is True  # 静默也算成功送达本地

    store.update({"pipeline": {"notify": {"provider": "wecom", "webhook": "https://bad.example.com"}}})
    result = notifier.send("t", "b")
    assert result.ok is False and "webhook" in result.detail
