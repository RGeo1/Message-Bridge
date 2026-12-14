# 全量回归测试

- 日期：2026-12-14
- 结论：**PASS**（1 项误操作已单独补测）
- 基线：`b5c4825 fix: single+text uses pick, text, then submit`

## 自动化

| 项 | 结果 |
|---|---|
| `pytest` | 49 passed |
| `feishu-bridge --help` | 正常 |
| `status` | 两个项目映射、白名单 1、pending 0 |
| `autostart status` | enabled=false（默认关闭） |
| lock / control 文件 | 无残留 |

## 人工矩阵（同一会话）

按顺序发 5 张 ask_user 卡 + 2 张权限卡，实际回填值从 `pending.json` 核对：

| # | 卡片 | 回填值 | 卡片更新 |
|---|---|---|---|
| 1 | 单选 | `option:0` | 1148ms |
| 2 | 多选 | `multi:0,1,2`（3 个全选） | toggle 966/1008/1267ms，提交 978ms |
| 3 | 纯文本 | `text:123`（`form_value.answer`） | 943ms |
| 4 | 单选+文本 | `single_text:{"selected":0,"text":"123"}` | pick 959ms，提交 788ms |
| 5 | 多选+文本 | `multi_text:{"selected":[0,1],"text":"123"}` | toggle ~880ms，提交 840ms |
| 6 | 权限 | `allow`，`full_test_allow.txt` 写入 `ALLOW` | 905ms |
| 7 | 权限 | **误点 `allow`**（本应 deny） | 910ms |

第 7 步误操作导致 `full_test_deny.txt` 被创建；随后单独补测：

- 权限卡点「拒绝」→ `deny`，`DENY_TEST_DONE`，`full_test_deny2.txt` **未创建**，卡片 1469ms 更新。

## 计划链路

plan 模式一次会话完成：

| 动作 | 结果 |
|---|---|
| 第一次 ExitPlanMode | `reject`（1320ms） |
| 修订后第二次 ExitPlanMode | `reject`（881ms） |
| 再修订后第三次 ExitPlanMode | `approve`（1244ms） |
| 批准后 Write 权限 | `allow`（1027ms） |
| 结果 | `PLAN_FULL.md` 创建，内容 `ok`，`PLAN_FULL_DONE` |

## 结论

- 所有卡片模式（单选、多选、纯文本、单选+文本、多选+文本）回填值正确。
- 权限允许 / 拒绝、计划拒绝→修订→批准→继续执行均通过。
- 唯一偏差是矩阵第 7 步由人误点，已用独立拒绝测试覆盖，不是代码问题。

## 测试产物清理

已删除 `full_test_allow.txt`、`full_test_deny.txt`、`PLAN_FULL.md`；`pending.json` 保留本地测试记录（状态目录，不入库）。
