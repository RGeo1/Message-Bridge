# 手动全量回归测试

- 日期：2026-12-15
- 结论：**PASS**（无代码缺陷；1 项为人工点选偏差）
- 基线：`main` @ `adc1e09`（0.1.0 + Unreleased 多问题卡）
- 模型：`deepseek-v4-1-flash-261017[1m]`

## 自动化

| 项 | 结果 |
|---|---|
| `pytest -q` | 72 passed（9.83s） |
| `status` | 两个项目映射、白名单 1、pending 0 |
| `autostart status` | enabled=false（默认关闭） |
| lock / control 文件 | serve 运行期间存在，`stop` 后清理 |
| 测试产物 | `manual_test_allow.txt`、`manual_test_plan.md` 已删除；`manual_test_deny.txt` 未创建 |

## 人工矩阵

### 第 1 组：ask_user 五种模式 + 多问题卡（同一会话 `0bcf0289`）

| # | 卡片 | 操作 | `pending.json` 回填 | 判定 |
|---|---|---|---|---|
| 1 | 单选 | 点 B（预期 A） | `option:1` | ✅ 单选生效；点选与预期不同，人工偏差 |
| 2 | 多选 | A、B、C 全选后提交 | `multi:0,1,2` | ✅ |
| 3 | 纯文本 | 输入 `hello` | `text:hello` | ✅ |
| 4 | 单选+文本 | 选 A + 补充 `123` | `selected:null, text:123` | ✅ 文本优先、与选项互斥 |
| 5 | 多选+文本 | 选 A、B + 补充 `456` | `selected:[], text:456` | ✅ 同上 |
| 6 | 多问题卡（4 题） | Q1=X；Q2=P,Q；Q3 下拉 M + `text3`；Q4 下拉 S,T + `text4` | Q1 `[0]`、Q2 `[0,1]`、Q3 `text3`、Q4 `text4` | ✅ 一次提交、文本优先 |

模型回显：`MANUAL1_DONE`，逐条与上表一致。

### 第 2 组：权限卡（会话 `9eeabd11`）

| # | 请求 | 操作 | 结果 |
|---|---|---|---|
| 1 | Write `manual_test_allow.txt` | 允许 | `allow`，文件创建，内容 `ALLOW` |
| 2 | Write `manual_test_deny.txt` | 拒绝 | `deny`，文件未创建 |

模型报告：第 1 步成功，第 2 步被拒绝（`MANUAL2_DONE`）。

### 第 3 组：计划审阅（会话 `d41db7b3`，`--permission-mode plan`）

| 动作 | 结果 |
|---|---|
| 第 1 次 ExitPlanMode | `reject` |
| 修订后第 2 次 | `reject` |
| 修订后第 3 次 | `approve` |
| 批准后 Write 权限 | `allow` |
| 文件 | `manual_test_plan.md` 创建成功，内容 `ok` |

模型输出 `MANUAL3_DONE`。

### 第 4 组：双群路由（会话 `e3f047d1`）

| 项 | 结果 |
|---|---|
| 项目 | `E:\项目\Python项目\feishu-bridge-second` |
| 卡片群 | `oc_0cb75dcff55a7747f8d2978f49648d78`（第二个群） |
| 回填 | `option:0` |
| 模型收到 | `ROUTE_DONE 回答原文：OK` |

## 耗时（卡片送达 → 下一步，含人工阅读/点击）

| 交互 | 间隔 |
|---|---|
| T1 单选 | 约 14s |
| T2 多选 | 约 15s |
| T3 纯文本 | 约 7s |
| T4 单选+文本 | 约 18s |
| T5 多选+文本 | 约 21s |
| T6 多问题（4 题） | 约 47s |
| 权限允许 / 拒绝 | 22s / 9s |
| 计划三次审阅 | 7s / 11s / 7s |
| 路由卡 | 正常 |

以上包含人工操作时间，不作为 KILL 线计时依据；KILL 线 10 连测结论仍以 `2026-12-14-kill-line-10x.md` 为准。

## 环境

- bridge 以 `serve` 常驻，飞书长连接启动即连上（16:07:47）。
- 未发现 SDK 初始化超时或回调丢失。
- 测试后已停止 serve，`bridge.lock` 与 `control.json` 已清理。

## 结论

- 单选、多选、纯文本、单选+文本、多选+文本、多问题卡（含每题自由补充）全部回填正确。
- 权限允许/拒绝、计划拒绝→修订→批准→执行、双群路由均通过。
- 唯一偏差是第 1 题人工点了 B 而非 A，属操作偏差，不是代码问题。
