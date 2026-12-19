# 2026-12-19 破坏性命令远程确认：bridge 接管 gstack 守卫

- 分支：`feat/destructive-remote` → PR #34 → main `03813e2`（已合并，CI green）

## 背景

gstack 的 `destructive-guard-hook` 会在 PreToolUse 阶段拦截破坏性命令并弹本地确认。
用户希望人在外面时，这类确认能到飞书。但钩子机制决定了：gstack 返回 ask 后
Claude Code 一定弹本地框，bridge 无法替换；bridge 再发卡只会形成两处确认。

## 方案（用户确认）

- **remote 模式**：关闭 gstack 的 `destructive_guard`，由 bridge 接管确认（飞书卡）
- **local 模式**：自动把 `destructive_guard` 打开，恢复本地保护

## 改动

- `bridge/gstack.py`：读写 `~/.gstack/config.yaml` 的 `destructive_guard`
  键；gstack 未安装时静默跳过。
- `feishu-bridge remote on` / `mode remote` / 绑定完成卡的一键开启：
  切 remote 后关闭守卫；`remote off` / `mode local`：恢复守卫。
- `hooks_service._pretooluse`：在权限模式判断之前检查命令，匹配
  `git push --force/--force-with-lease/--delete`、`git reset --hard`、
  `git clean -f`、`git branch -D`、`rm -rf/-fr`、`Remove-Item -Recurse -Force`、
  `rmdir /s`、`del /s|/q`；命中则发权限卡（命令摘要）并等待飞书选择。
  该检查在 auto 模式也生效。
- 测试：gstack 配置读写 round-trip、未安装时 no-op、破坏性模式正/负例；
  `pytest -q` → 261 passed。

## 验证

- `remote on` 后 `gstack-config get destructive_guard` → `off`；serve 正常。
- 切回 `remote off` 会写回 `on`（未在本次执行，逻辑同源）。

## 边界

- 只覆盖已列出的命令模式；新模式需要补充正则。
- 若用户手动把守卫打开，会同时出现本地弹窗与飞书卡（不影响安全，但重复）。
- 关闭守卫期间，非 bridge 覆盖的破坏性命令不会被 gstack 拦截。
