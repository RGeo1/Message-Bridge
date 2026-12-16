"""Interactive installer/initializer.

`feishu-bridge init` walks a new user through:
1. creating the Feishu app (with hints),
2. entering App ID/Secret (verified against Feishu),
3. writing the local `.env`,
4. starting serve + setup mode,
5. waiting for the first group binding,
6. printing the usage guide.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .config import default_state_dir, load_config
from .control import request as control_request
from .serve_utils import ensure_serve, serve_healthy, wait_stopped
from .setup import SetupState

FEISHU_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"

APP_GUIDE = """
第一步：创建飞书自建应用（只需一次）
  1. 打开 https://open.feishu.cn/app → 创建企业自建应用
  2. 添加应用能力 → 机器人
  3. 权限管理：发送消息、群聊 @机器人 消息、群列表（im:chat:readonly）
     以及控制台提示的群信息/群成员读取权限
  4. 事件与回调（长连接）：
     - 回调 card.action.trigger
     - 事件 im.message.receive_v1
     - 建议 im.chat.member.bot.added_v1
  5. 版本管理与发布 → 创建版本并发布（企业可能需要审核）
  6. 凭证与基础信息 → 复制 App ID / App Secret
"""

USAGE_GUIDE = """
配置完成，可以开始使用了。

常用命令（项目群里 @机器人）：
  /help                 查看全部命令
  /run 实现 X           开新任务
  /sessions             查看会话
  /progress             查看/调整进度
  /stop <短 id>         停止会话

本地 Claude Code 会话接入（可选）：
  feishu-bridge remote on    离开电脑前
  claude --continue         重启/继续会话
  feishu-bridge remote off   回来后
  claude --continue          恢复原生弹窗

其他：
  feishu-bridge status      查看配置与待决
  feishu-bridge events      查看最近事件
  feishu-bridge autostart on --project <目录>   开机自启

注意：离开电脑时请保持电脑开机、不休眠、联网。
"""


def verify_credentials(
    app_id: str, app_secret: str, timeout: float = 10.0
) -> tuple[bool, str]:
    payload = json.dumps(
        {"app_id": app_id, "app_secret": app_secret}
    ).encode("utf-8")
    request = urllib.request.Request(
        FEISHU_URL,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, str(exc)
    if data.get("code") == 0:
        return True, "ok"
    return False, str(data.get("msg") or data.get("code") or "凭证无效")


def write_env(
    path: Path, app_id: str, app_secret: str
) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    updates = {
        "FEISHU_APP_ID": app_id,
        "FEISHU_APP_SECRET": app_secret,
    }
    lines: list[str] = []
    seen: set[str] = set()
    if path.is_file():
        for raw in path.read_text(encoding="utf-8").splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key in updates:
                    lines.append(f"{key}={updates[key]}")
                    seen.add(key)
                    continue
            lines.append(raw)
    for key, value in updates.items():
        if key not in seen:
            lines.append(f"{key}={value}")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{prompt}{suffix}: ").strip()
    return value or default


def run_init(
    project_dir: Path,
    *,
    input_fn: Callable[[str], str] = _ask,
    secret_fn: Callable[[str], str] = getpass.getpass,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> int:
    if not sys.stdin.isatty():
        print("init 需要交互式终端；请在 PowerShell/终端中运行。", file=sys.stderr)
        return 1

    print(APP_GUIDE)
    try:
        input("完成后按 Enter 继续…")
    except EOFError:
        print("init 需要交互式终端。", file=sys.stderr)
        return 1

    state = default_state_dir()
    existing = load_config(project_dir)
    try:
        app_id = input_fn("App ID", existing.app_id)
        app_secret = secret_fn("App Secret: ").strip() or existing.app_secret
    except EOFError:
        print("init 需要交互式终端。", file=sys.stderr)
        return 1
    if not app_id or not app_secret:
        print("App ID / App Secret 不能为空。", file=sys.stderr)
        return 1

    print("正在校验凭证…", flush=True)
    ok, message = verify_credentials(app_id, app_secret)
    if not ok:
        print(f"凭证校验失败：{message}", file=sys.stderr)
        print("请确认 App ID/Secret、应用已发布、网络可访问飞书。", file=sys.stderr)
        return 1

    write_env(state / ".env", app_id, app_secret)
    os.environ["FEISHU_APP_ID"] = app_id
    os.environ["FEISHU_APP_SECRET"] = app_secret
    print(f"凭证已保存：{state / '.env'}", flush=True)

    project = Path(
        _ask("项目根目录（绝对路径）", str(project_dir.resolve()))
    ).expanduser()
    project = project.resolve()
    if not project.is_dir():
        print(f"目录不存在：{project}", file=sys.stderr)
        return 1

    config = load_config(project)
    if serve_healthy(config):
        try:
            confirm = input(
                "检测到 bridge 正在运行，初始化会重启它（进行中的会话会停止）。"
                "继续? [y/N]: "
            ).strip().lower()
        except EOFError:
            print("init 需要交互式终端。", file=sys.stderr)
            return 1
        if confirm not in {"y", "yes"}:
            print("已取消初始化。", file=sys.stderr)
            return 1
    # Restart an existing serve so it picks up the credentials just written.
    try:
        control_request(config.state_dir, "POST", "/shutdown", {}, timeout=5)
    except SystemExit:
        pass
    except Exception:
        pass
    if not wait_stopped(config):
        print(
            "旧的 bridge serve 尚未退出，请稍后重试或手动 `feishu-bridge stop`。",
            file=sys.stderr,
        )
        return 1
    setup = SetupState(config.state_dir / "setup-state.json")
    setup.start(900)
    if not ensure_serve(config):
        print(
            "bridge serve 启动失败，请检查凭证后运行 `feishu-bridge serve`。",
            file=sys.stderr,
        )
        return 1

    print()
    print("第二步：绑定飞书群")
    print("  1. 新建项目群，把机器人拉进群")
    print(f"  2. @机器人 发送项目路径：{project}")
    print("  首个发送者会自动加入白名单，绑定成功后本步骤自动完成。")
    print("等待中（最多 15 分钟，Ctrl+C 可退出）…", flush=True)

    deadline = time.time() + 900
    last_note = 0.0
    try:
        while time.time() < deadline:
            info = setup.describe()
            if not info.get("active") and info.get("project"):
                print(f"绑定成功：{info.get('project')}", flush=True)
                print(USAGE_GUIDE)
                return 0
            now = time.time()
            if info.get("active") and now - last_note >= 15:
                operator = info.get("operator_open_id") or ""
                if operator:
                    print(f"已识别操作人 {operator}，等待发送项目路径…", flush=True)
                else:
                    print("等待你在群里 @机器人 发送项目路径…", flush=True)
                last_note = now
            sleep_fn(2.0)
    except KeyboardInterrupt:
        print("\n已取消初始化；可稍后运行 `feishu-bridge setup` 继续。", file=sys.stderr)
        return 130

    print(
        "等待超时。请检查事件/权限是否已发布，或运行 `feishu-bridge setup-status` 查看。",
        file=sys.stderr,
    )
    return 1
