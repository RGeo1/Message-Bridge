#!/usr/bin/env python
"""C0 spike：验证飞书自建应用 + 长连接能否收到交互卡片回调。

一次性验证代码，不属于 bridge 实现。验证通过后即可删除或归档。

警告：不要与 bridge 同时运行。同一个飞书应用同时只能有一个长连接客户端，
否则回调会被分发到旧连接，表现为点击无反应。
"""

用法（在项目根目录）：
    .venv/Scripts/python.exe scripts/c0_spike.py chats
    .venv/Scripts/python.exe scripts/c0_spike.py send --chat-id oc_xxx
    .venv/Scripts/python.exe scripts/c0_spike.py listen
    .venv/Scripts/python.exe scripts/c0_spike.py run --chat-id oc_xxx

配置：项目根目录 `.env` 或 `scripts/.env`，字段见 `scripts/.env.example`。
事件落盘：`scripts/out/c0-events.jsonl`（含 open_id，勿提交）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequestBody,
    CreateMessageRequest,
    ListChatRequest,
)
from lark_oapi.event.callback.model.p2_card_action_trigger import (
    P2CardActionTrigger,
    P2CardActionTriggerResponse,
)

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent
OUT_DIR = SCRIPTS_DIR / "out"
EVENTS_PATH = OUT_DIR / "c0-events.jsonl"
LAST_CARD_PATH = OUT_DIR / "last_card.json"


# ---------------------------------------------------------------- env / util

def load_env() -> None:
    """先读项目根 .env，再读 scripts/.env；真实环境变量优先。"""
    for path in (ROOT_DIR / ".env", SCRIPTS_DIR / ".env"):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(
                key.strip(), value.strip().strip('"').strip("'")
            )


def now_ms() -> int:
    return int(time.time() * 1000)


def parse_event_time_ms(raw: str | None) -> int | None:
    """header.create_time 实测为微秒（16 位），兼容毫秒输入。"""
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        return None
    return value // 1000 if value > 10**14 else value


def to_plain(obj):
    """把 lark-oapi 的事件对象转成可 JSON 序列化的 dict。"""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, dict):
        return {k: to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_plain(v) for v in obj]
    data = getattr(obj, "__dict__", None)
    if data:
        return {
            k: to_plain(v)
            for k, v in data.items()
            if not k.startswith("_") and k not in ("http_method", "uri", "token_types")
        }
    return str(obj)


def append_event(record: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with EVENTS_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_last_card() -> dict:
    try:
        return json.loads(LAST_CARD_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_last_card(record: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    LAST_CARD_PATH.write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"缺少环境变量 {name}，请检查 .env（参考 scripts/.env.example）")
    return value


# ------------------------------------------------------------------- client

def rest_client() -> lark.Client:
    return (
        lark.Client.builder()
        .app_id(require("APP_ID"))
        .app_secret(require("APP_SECRET"))
        .build()
    )


def allowed_open_ids() -> set[str]:
    raw = os.environ.get("ALLOWED_OPEN_IDS", "")
    return {item.strip() for item in raw.split(",") if item.strip()}


# --------------------------------------------------------------------- card

def card_payload(text: str) -> dict:
    """卡片 1.0：action 容器 + 两个回调按钮（2.0 已不支持 action 容器）。"""
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "C0 · 飞书卡片回调验证"},
            "template": "blue",
        },
        "elements": [
            {"tag": "markdown", "content": text},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "继续"},
                        "type": "primary",
                        "value": {"choice": "continue", "c0": True},
                    },
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "取消"},
                        "type": "danger",
                        "value": {"choice": "cancel", "c0": True},
                    },
                ],
            },
        ],
    }


def send_card(chat_id: str, text: str = "请点一个按钮，验证回调是否到达本地。") -> None:
    client = rest_client()
    body = (
        CreateMessageRequestBody.builder()
        .receive_id(chat_id)
        .msg_type("interactive")
        .content(json.dumps(card_payload(text), ensure_ascii=False))
        .build()
    )
    request = (
        CreateMessageRequest.builder()
        .receive_id_type("chat_id")
        .request_body(body)
        .build()
    )
    started = now_ms()
    response = client.im.v1.message.create(request)
    elapsed = now_ms() - started
    if not response.success():
        sys.exit(
            f"发送失败 code={response.code} msg={response.msg} "
            f"log_id={response.get_log_id()}"
        )
    message_id = response.data.message_id
    record = {
        "chat_id": chat_id,
        "message_id": message_id,
        "sent_at_ms": started,
        "api_elapsed_ms": elapsed,
    }
    save_last_card(record)
    print(f"已发送 message_id={message_id}，API 耗时 {elapsed}ms")
    print("现在去手机上点按钮；回调会出现在 listen/run 的终端。")


# ----------------------------------------------------------------- listener

def build_event_handler():
    whitelist = allowed_open_ids()

    def on_card_action(data: P2CardActionTrigger) -> P2CardActionTriggerResponse:
        received_at = now_ms()
        event = data.event
        operator = event.operator.open_id if event and event.operator else None
        action_value = event.action.value if event and event.action else None
        context = event.context if event else None
        created_at = parse_event_time_ms(
            data.header.create_time if data.header else None
        )

        discovery_mode = not whitelist
        whitelisted = discovery_mode or (operator in whitelist)

        last_card = load_last_card()
        same_message = (
            context is not None
            and context.open_message_id is not None
            and context.open_message_id == last_card.get("message_id")
        )
        roundtrip_ms = (
            received_at - last_card["sent_at_ms"]
            if same_message and "sent_at_ms" in last_card
            else None
        )

        record = {
            "received_at_ms": received_at,
            "event_created_at_ms": created_at,
            "click_to_local_ms": (received_at - created_at) if created_at else None,
            "roundtrip_ms": roundtrip_ms,
            "operator_open_id": operator,
            "operator": to_plain(event.operator) if event else None,
            "action": to_plain(event.action) if event else None,
            "action_value": action_value,
            "chat_id": context.open_chat_id if context else None,
            "message_id": context.open_message_id if context else None,
            "delivery_type": event.delivery_type if event else None,
            "token": event.token if event else None,
            "discovery_mode": discovery_mode,
            "whitelisted": whitelisted,
            "raw_event": to_plain(data),
        }
        append_event(record)

        print("\n=== 收到 card.action.trigger ===")
        print(f"operator.open_id : {operator}")
        print(f"action.value     : {json.dumps(action_value, ensure_ascii=False)}")
        print(f"chat_id          : {record['chat_id']}")
        print(f"message_id       : {record['message_id']}")
        print(f"点击→本地         : {record['click_to_local_ms']} ms")
        print(f"发送→点击(往返)   : {record['roundtrip_ms']} ms")
        if discovery_mode:
            print("发现模式：白名单为空，已记录 open_id；请把它填进 ALLOWED_OPEN_IDS。")
        elif not whitelisted:
            print("拒绝：操作人不在 ALLOWED_OPEN_IDS。")
        print(f"事件已落盘：{EVENTS_PATH}")

        if whitelisted:
            return P2CardActionTriggerResponse(
                {"toast": {"type": "success", "content": "已收到"}}
            )
        return P2CardActionTriggerResponse(
            {"toast": {"type": "error", "content": "操作人不在白名单"}}
        )

    return (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_card_action_trigger(on_card_action)
        .build()
    )


def ws_client() -> lark.ws.Client:
    handler = build_event_handler()
    client = lark.ws.Client(
        require("APP_ID"),
        require("APP_SECRET"),
        event_handler=handler,
        log_level=lark.LogLevel.INFO,
    )
    client.on_reconnecting = lambda: print("长连接断开，正在重连…")
    client.on_reconnected = lambda: print("长连接已重连。")
    return client


def listen() -> None:
    print("启动长连接，等待卡片回调…（Ctrl+C 退出）")
    ws_client().start()


# -------------------------------------------------------------------- chats

def list_chats(limit: int = 50) -> None:
    client = rest_client()
    request = ListChatRequest.builder().page_size(limit).build()
    response = client.im.v1.chat.list(request)
    if not response.success():
        sys.exit(
            f"查询失败 code={response.code} msg={response.msg} "
            f"（需要 im:chat:readonly 权限）"
        )
    items = response.data.items or []
    if not items:
        print("机器人当前不在任何群里。请先把机器人拉进测试群。")
        return
    for chat in items:
        print(f"{chat.chat_id}\t{chat.name or '(无名)'}")


# --------------------------------------------------------------------- main

def main() -> None:
    load_env()
    parser = argparse.ArgumentParser(description="C0 飞书卡片回调可行性 spike")
    sub = parser.add_subparsers(dest="command", required=True)

    p_chats = sub.add_parser("chats", help="列出机器人所在的群")
    p_chats.add_argument("--limit", type=int, default=50)

    p_send = sub.add_parser("send", help="发送一张测试卡片")
    p_send.add_argument("--chat-id", default=os.environ.get("CHAT_ID", ""))
    p_send.add_argument("--text", default="请点一个按钮，验证回调是否到达本地。")

    sub.add_parser("listen", help="启动长连接，等待卡片回调")

    p_run = sub.add_parser("run", help="启动长连接，3 秒后自动发一张卡片")
    p_run.add_argument("--chat-id", default=os.environ.get("CHAT_ID", ""))
    p_run.add_argument("--text", default="请点一个按钮，验证回调是否到达本地。")

    args = parser.parse_args()

    if args.command == "chats":
        list_chats(args.limit)
    elif args.command == "send":
        if not args.chat_id:
            sys.exit("缺少 chat_id：传 --chat-id 或在 .env 里设 CHAT_ID")
        send_card(args.chat_id, args.text)
    elif args.command == "listen":
        listen()
    elif args.command == "run":
        if not args.chat_id:
            sys.exit("缺少 chat_id：传 --chat-id 或在 .env 里设 CHAT_ID")
        timer = threading.Timer(3.0, send_card, args=(args.chat_id, args.text))
        timer.daemon = True
        timer.start()
        listen()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已退出。")
