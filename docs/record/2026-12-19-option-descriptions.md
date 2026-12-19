# 2026-12-19 选项说明：ask_user 新增 option_descriptions

- 分支：`feat/option-descriptions` → PR #31 → main `765f8fe`（已合并，CI green）

## 背景

用户在飞书选择时只有选项文字，不知道每个选项的代价/影响，仍需回终端看上下文。
要求「不要只给选择，每个选项的补充信息也要一并发送」。

## 改动

- MCP `ask_user` 新增 `option_descriptions`（与 `options` 下标对齐）。
- 卡片渲染：问题下方新增编号「选项说明」块，每项 `N. 说明`（上限 60 字符）；
  按钮/下拉选项同步加编号，保证说明与选项一一对应。
- 多问题卡：每题支持 `descriptions` 数组；自由填写题的下拉选项同样编号。
- 重渲染路径（多选 toggle、表单校验失败）从 pending payload 读取说明，不会丢失。
- 远程模式 hook 指令与 MCP instructions 要求每次提问都带选项说明。
- 卡片预算：说明行会额外占元素开销，多问题预算为其预留 1000 字符；
  最坏卡片 28,779 bytes，仍低于飞书 30KB。
- 测试：说明渲染与顺序、多问题每题说明、最坏尺寸；`pytest -q` → 250 passed。

## 边界

- 说明是纯文本，仍经过 `redact_text`（代码块省略、密钥脱敏）。
- 本会话 MCP server 仍是旧 schema，重启会话后 `option_descriptions` 才生效。
