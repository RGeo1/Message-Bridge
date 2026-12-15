"""Send Card 2.0 probe cards to verify rendering and callback shapes.

Usage:
    python scripts/card2_probe.py

The probe is interactive: click the button and submit the form on your phone,
then inspect the bridge logs for `[feishu] action ... value=` and
`[feishu] form=...`.
"""

from __future__ import annotations

from pathlib import Path

from bridge.config import load_config
from bridge.feishu import FeishuTransport


def button_probe() -> dict:
    return {
        "schema": "2.0",
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "Card 2.0 按钮探针"},
            "subtitle": {"tag": "plain_text", "content": "点击按钮验证回调"},
            "template": "blue",
        },
        "body": {
            "elements": [
                {"tag": "markdown", "content": "如果这张卡排版正常，请点击下面的按钮。"},
                {
                    "tag": "button",
                    "text": {"tag": "plain_text", "content": "整宽按钮"},
                    "type": "primary",
                    "width": "fill",
                    "value": {"probe": "button"},
                },
            ]
        },
    }


def form_probe() -> dict:
    return {
        "schema": "2.0",
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "Card 2.0 表单探针"},
            "subtitle": {"tag": "plain_text", "content": "提交验证 form_value"},
            "template": "turquoise",
        },
        "body": {
            "elements": [
                {"tag": "markdown", "content": "填写后点提交，验证表单字段是否回传。"},
                {
                    "tag": "form",
                    "name": "probe_form",
                    "elements": [
                        {
                            "tag": "input",
                            "name": "answer_0",
                            "placeholder": {
                                "tag": "plain_text",
                                "content": "输入测试文本",
                            },
                            "max_length": 200,
                        },
                        {
                            "tag": "select_static",
                            "name": "choice_0",
                            "placeholder": {
                                "tag": "plain_text",
                                "content": "单选探针",
                            },
                            "options": [
                                {
                                    "text": {"tag": "plain_text", "content": "选项 A"},
                                    "value": "0",
                                },
                                {
                                    "text": {"tag": "plain_text", "content": "选项 B"},
                                    "value": "1",
                                },
                            ],
                        },
                        {
                            "tag": "multi_select_static",
                            "name": "choice_1",
                            "placeholder": {
                                "tag": "plain_text",
                                "content": "多选探针",
                            },
                            "options": [
                                {
                                    "text": {"tag": "plain_text", "content": "X"},
                                    "value": "0",
                                },
                                {
                                    "text": {"tag": "plain_text", "content": "Y"},
                                    "value": "1",
                                },
                            ],
                        },
                        {
                            "tag": "button",
                            "name": "submit",
                            "text": {"tag": "plain_text", "content": "提交探针"},
                            "type": "primary",
                            "width": "fill",
                            "form_action_type": "submit",
                            "value": {"probe": "form"},
                        },
                    ],
                },
            ]
        },
    }


def main() -> None:
    project = Path(__file__).resolve().parent.parent
    config = load_config(project)
    config.require_feishu()
    chat_id = config.chat_id_for(project)
    if not chat_id:
        raise SystemExit("没有配置项目群 chat_id")
    transport = FeishuTransport(config, lambda *args: {})
    transport.send_text(chat_id, "Card 2.0 探针：请点击按钮并提交表单，然后看日志。")
    print("button:", transport.send_card(chat_id, button_probe()))
    print("form:", transport.send_card(chat_id, form_probe()))


if __name__ == "__main__":
    main()
