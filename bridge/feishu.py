"""Feishu transport: long connection callbacks + card send/update.

The ws client runs in a daemon thread. `on_action` is called from that thread
and must return quickly; card updates are performed on a short-lived worker
thread after the callback response is acked.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Callable

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequestBody,
    CreateMessageRequest,
    ListChatRequest,
    PatchMessageRequestBody,
    PatchMessageRequest,
    P2ImChatMemberBotAddedV1,
    P2ImMessageReceiveV1,
)
from lark_oapi.event.callback.model.p2_card_action_trigger import (
    P2CardActionTrigger,
    P2CardActionTriggerResponse,
)

from .config import Config

ActionHandler = Callable[
    [dict[str, Any], str, str, str, str, dict[str, Any]], dict[str, Any]
]
MessageHandler = Callable[[dict[str, Any]], None]
BotAddedHandler = Callable[[dict[str, Any]], None]


class FeishuTransport:
    def __init__(
        self,
        config: Config,
        on_action: ActionHandler,
        on_message: MessageHandler | None = None,
        on_bot_added: BotAddedHandler | None = None,
    ):
        self.config = config
        self.on_action = on_action
        self.on_message = on_message
        self.on_bot_added = on_bot_added
        self._client = (
            lark.Client.builder()
            .app_id(config.app_id)
            .app_secret(config.app_secret)
            .build()
        )
        self._rest_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._ws_client: lark.ws.Client | None = None
        self._update_lock = threading.Lock()
        self._update_threads: list[threading.Thread] = []

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        handler = (
            lark.EventDispatcherHandler.builder("", "")
            .register_p2_card_action_trigger(self._on_card_action)
            .register_p2_im_message_receive_v1(self._on_message)
            .register_p2_im_chat_member_bot_added_v1(self._on_bot_added)
            .build()
        )
        self._ws_client = lark.ws.Client(
            self.config.app_id,
            self.config.app_secret,
            event_handler=handler,
            log_level=lark.LogLevel.INFO,
        )
        self._ws_client.on_reconnecting = lambda: print("[feishu] reconnecting…", flush=True)
        self._ws_client.on_reconnected = lambda: print("[feishu] reconnected", flush=True)
        self._thread = threading.Thread(
            target=self._ws_client.start, name="feishu-ws", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        # lark-oapi has no clean stop(); the ws daemon thread dies with the
        # process. Wait for in-flight card updates so the final state is sent.
        with self._update_lock:
            pending = list(self._update_threads)
        for thread in pending:
            if thread is not threading.current_thread():
                thread.join(timeout=5)
        self._thread = None

    # -------------------------------------------------------------- callbacks

    def _on_card_action(self, data: P2CardActionTrigger) -> P2CardActionTriggerResponse:
        event = data.event
        operator = event.operator.open_id if event and event.operator else ""
        value = dict(event.action.value or {}) if event and event.action else {}
        context = event.context if event else None
        event_id = data.header.event_id if data.header else ""
        chat_id = context.open_chat_id if context else ""
        message_id = context.open_message_id if context else ""

        print(
            f"[feishu] action ts={time.time():.3f} operator={operator} "
            f"msg={message_id} value={value}",
            flush=True,
        )
        action_payload = {
            "value": value,
            "form_value": dict(event.action.form_value or {}) if event and event.action else {},
            "input_value": event.action.input_value if event and event.action else None,
            "name": event.action.name if event and event.action else None,
        }
        if action_payload.get("form_value") or action_payload.get("input_value"):
            print(
                f"[feishu] form={action_payload.get('form_value')} "
                f"input={action_payload.get('input_value')}",
                flush=True,
            )
        try:
            result = self.on_action(
                value,
                operator or "",
                event_id,
                chat_id or "",
                message_id or "",
                action_payload,
            )
        except Exception as exc:  # never let a bridge bug kill the ws loop
            print(f"[feishu] action handler failed: {exc}", flush=True)
            result = {
                "toast": {"type": "error", "content": "bridge 处理失败"},
                "ok": False,
            }

        toast = result.get("toast") or {"type": "info", "content": "已收到"}
        payload: dict[str, Any] = {"toast": toast}

        # Best-effort in-response card (some clients ignore it for card 1.0).
        update = result.get("update")
        if update:
            payload["card"] = {"type": "raw", "data": update}
            if message_id:
                thread = threading.Thread(
                    target=self._safe_update,
                    args=(message_id, update),
                    name="feishu-card-update",
                    daemon=True,
                )
                with self._update_lock:
                    self._update_threads.append(thread)
                thread.start()

        return P2CardActionTriggerResponse(payload)

    def _on_message(self, data: P2ImMessageReceiveV1) -> None:
        """Normalize a `im.message.receive_v1` event and log it quickly."""
        event = data.event
        message = event.message if event else None
        sender = event.sender if event else None
        sender_id = sender.sender_id if sender else None
        header = data.header if data else None
        payload = {
            "event_id": (header.event_id if header else "") or "",
            "message_id": (message.message_id if message else "") or "",
            "chat_id": (message.chat_id if message else "") or "",
            "chat_type": (message.chat_type if message else "") or "",
            "message_type": (message.message_type if message else "") or "",
            "sender_type": (sender.sender_type if sender else "") or "",
            "sender_open_id": (sender_id.open_id if sender_id else "") or "",
            "content": (message.content if message else "") or "",
            "mentions": [
                {
                    "key": mention.key or "",
                    "name": mention.name or "",
                    "open_id": mention.id.open_id if mention.id else "",
                    "mentioned_type": mention.mentioned_type or "",
                }
                for mention in ((message.mentions if message else None) or [])
            ],
        }
        print(
            f"[feishu] message event={payload['event_id']} chat={payload['chat_id']} "
            f"chat_type={payload['chat_type']} sender={payload['sender_open_id']} "
            f"sender_type={payload['sender_type']} msg={payload['message_id']} "
            f"type={payload['message_type']} len={len(payload['content'])}",
            flush=True,
        )
        if os.environ.get("BRIDGE_DEBUG_EVENTS"):
            print(
                f"[feishu] message content={payload['content']} "
                f"mentions={payload['mentions']}",
                flush=True,
            )
        if self.on_message is None:
            return
        threading.Thread(
            target=self._safe_message,
            args=(payload,),
            name="feishu-message",
            daemon=True,
        ).start()

    def _on_bot_added(self, data: P2ImChatMemberBotAddedV1) -> None:
        event = data.event
        header = data.header if data else None
        payload = {
            "event_id": (header.event_id if header else "") or "",
            "chat_id": (event.chat_id if event else "") or "",
            "operator_open_id": (
                event.operator_id.open_id if event and event.operator_id else ""
            )
            or "",
            "name": (event.name if event else "") or "",
        }
        print(
            f"[feishu] bot_added chat={payload['chat_id']} "
            f"operator={payload['operator_open_id']}",
            flush=True,
        )
        if self.on_bot_added is None:
            return
        threading.Thread(
            target=self._safe_bot_added,
            args=(payload,),
            name="feishu-bot-added",
            daemon=True,
        ).start()

    def _safe_bot_added(self, payload: dict[str, Any]) -> None:
        try:
            assert self.on_bot_added is not None
            self.on_bot_added(payload)
        except Exception as exc:
            print(f"[feishu] bot-added handler failed: {exc}", flush=True)

    def _safe_message(self, payload: dict[str, Any]) -> None:
        try:
            assert self.on_message is not None
            self.on_message(payload)
        except Exception as exc:  # never let a bridge bug kill the ws loop
            print(f"[feishu] message handler failed: {exc}", flush=True)

    def _safe_update(self, message_id: str, card: dict[str, Any]) -> None:
        started = time.time()
        try:
            for attempt in (1, 2):
                try:
                    self.update_card(message_id, card)
                    break
                except Exception as exc:
                    if attempt == 2:
                        raise
                    print(f"[feishu] card update retry: {exc}", flush=True)
                    time.sleep(0.3)
            print(
                f"[feishu] card updated in {int((time.time() - started) * 1000)}ms",
                flush=True,
            )
        except Exception as exc:
            print(f"[feishu] card update failed: {exc}", flush=True)
        finally:
            current = threading.current_thread()
            with self._update_lock:
                if current in self._update_threads:
                    self._update_threads.remove(current)

    # ------------------------------------------------------------------- REST

    def chat_exists(self, chat_id: str) -> bool | None:
        """Whether the bot still gets this group in its chat list.

        Returns None when the lookup itself failed, so callers do not delete a
        binding because of a transient network error.
        """
        try:
            chats = self.list_chats()
        except Exception as exc:
            print(f"[feishu] chat lookup failed: {exc}", flush=True)
            return None
        return any(chat.get("chat_id") == chat_id for chat in chats)

    def list_chats(self, page_size: int = 50) -> list[dict[str, str]]:
        """List groups the bot is currently in (needs im:chat:readonly)."""
        chats: list[dict[str, str]] = []
        page_token: str | None = None
        while True:
            builder = ListChatRequest.builder().page_size(page_size)
            if page_token:
                builder = builder.page_token(page_token)
            request = builder.build()
            response = self._rest_call(
                lambda request=request: self._client.im.v1.chat.list(request),
                "查询群列表",
            )
            data = response.data
            for chat in (data.items or []) if data else []:
                chats.append(
                    {
                        "chat_id": str(chat.chat_id or ""),
                        "name": str(chat.name or ""),
                    }
                )
            if not data or not getattr(data, "has_more", False):
                break
            page_token = getattr(data, "page_token", None)
            if not page_token:
                break
        return chats

    def _rest_call(self, fn: Any, what: str) -> Any:
        """Run a REST call with one retry for transient connection resets."""
        for attempt in (1, 2):
            try:
                with self._rest_lock:
                    response = fn()
            except Exception as exc:
                if attempt == 2:
                    raise
                print(f"[feishu] {what} retry: {exc}", flush=True)
                time.sleep(0.3)
                continue
            if response.success():
                return response
            if attempt == 2:
                raise RuntimeError(
                    f"{what}失败 code={response.code} msg={response.msg} "
                    f"log_id={response.get_log_id()}"
                )
            print(
                f"[feishu] {what} retry: code={response.code} msg={response.msg}",
                flush=True,
            )
            time.sleep(0.3)
        raise RuntimeError(f"{what}失败")

    def send_card(self, chat_id: str, card: dict[str, Any]) -> str:
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(chat_id)
                .msg_type("interactive")
                .content(json.dumps(card, ensure_ascii=False))
                .build()
            )
            .build()
        )
        response = self._rest_call(
            lambda: self._client.im.v1.message.create(request), "发送卡片"
        )
        return response.data.message_id

    def update_card(self, message_id: str, card: dict[str, Any]) -> None:
        request = (
            PatchMessageRequest.builder()
            .message_id(message_id)
            .request_body(
                PatchMessageRequestBody.builder()
                .content(json.dumps(card, ensure_ascii=False))
                .build()
            )
            .build()
        )
        self._rest_call(lambda: self._client.im.v1.message.patch(request), "更新卡片")

    def send_text(self, chat_id: str, text: str) -> None:
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(chat_id)
                .msg_type("text")
                .content(json.dumps({"text": text}, ensure_ascii=False))
                .build()
            )
            .build()
        )
        self._rest_call(lambda: self._client.im.v1.message.create(request), "发送消息")
