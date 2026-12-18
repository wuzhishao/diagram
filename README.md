<div align="center">

# diagram 画图技能

**用中文描述生成几何安全的 SVG 架构图、泳道图、时序图、流程图、数据流图、状态图**

[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-SKILL.md-5C2D91)](https://agentskills.io)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

</div>

**English** | `diagram` is an [Agent Skill](https://agentskills.io) that turns Chinese (or English) descriptions into geometry-safe SVG diagrams: swimlane, sequence, flowchart, architecture, data-flow and state (lifecycle). You describe the diagram; the agent writes a coordinate-free JSON, a deterministic Python renderer (standard library only) produces the SVG, and a single `finalize` command verifies schema, layout and collisions before delivery. It works with any agent that supports the `SKILL.md` format, such as Claude Code, Codex, Cursor and OpenCode. Documentation is in Chinese.

## 这个技能解决什么问题

写需求文档、技术方案时想配几张图,常见两种痛:手拖图形微调太费时;让 AI 直接写 SVG / Mermaid,连线穿框、文字被挡、每次生成都不一样。

`diagram` 的做法:

- **你说需求,不碰坐标**:用中文描述谁在什么阶段做什么,助手只写零坐标的 JSON,布局由确定性渲染器完成。
- **几何安全有机器把关**:`finalize` 一条命令跑完 schema 校验、渲染三层校验、几何契约检查(连线正交、不穿盒、不互相干扰,标签不压节点、不压线、不压标签;时序图的标签可以跨中间生命线,由不透明底板遮住)和构图检查(标签不挡字、不截断),不通过不交付。
- **图是数据,可改可对比**:改图只改 JSON 字段,秒级重渲;`delta` 对比两版图,标出新增 / 删除 / 变更 / 移动。
- **同输入同输出**:渲染全程确定性,同一台机器上归档的图重渲逐字节一致。
- **纯离线零依赖**:只要 Python 3 标准库,不需要 Node、浏览器或网络。

## 效果展示

点击图片可看大图。

| 泳道图(跨角色分工) | 时序图(消息时序) |
|---|---|
| <a href="examples/swimlane-order-fulfillment.svg"><img src="examples/swimlane-order-fulfillment.svg" width="100%"></a> | <a href="examples/seq-login.svg"><img src="examples/seq-login.svg" width="100%"></a> |

| 流程图(回边) | 流程图(并行) |
|---|---|
| <a href="examples/flow-approval-back.svg"><img src="examples/flow-approval-back.svg" width="100%"></a> | <a href="examples/flow-parallel.svg"><img src="examples/flow-parallel.svg" width="100%"></a> |

| 架构图 | 数据流图 |
|---|---|
| <a href="examples/arch-webapp.svg"><img src="examples/arch-webapp.svg" width="100%"></a> | <a href="examples/dataflow-etl.svg"><img src="examples/dataflow-etl.svg" width="100%"></a> |

| 状态图 | 两版对比(delta) |
|---|---|
| <a href="examples/lifecycle-leave.svg"><img src="examples/lifecycle-leave.svg" width="100%"></a> | <a href="examples/delta/approval-delta.svg"><img src="examples/delta/approval-delta.svg" width="100%"></a> |

## 安装

前置条件:Python 3(仅标准库,无需安装任何第三方包)。

**方式一:skills CLI(推荐,自动适配各类助手)**

```bash
npx skills add wuzhishao/diagram
```

**方式二:手动克隆到助手的技能目录**

```bash
# 通用目录(多款助手直接识别,具体路径以各助手文档为准)
git clone https://github.com/wuzhishao/diagram.git ~/.agents/skills/diagram

# Claude Code
git clone https://github.com/wuzhishao/diagram.git ~/.claude/skills/diagram
```

> 在 Windows + Python 3.12 上开发测试,输出用 Edge 目检;其他系统未经系统验证。回归基线是在 Windows 上生成的,在 macOS / Linux 上运行 `python scripts/regression.py` 时逐字节比对会失败,属已知限制,不影响画图。

## 快速上手

装好后,直接对助手说:

> 用 diagram 技能画一张「线上下单履约」的泳道图,角色有用户、订单服务、库存服务、仓储物流。

助手会:判定图型 → 写 `diagram.json`(零坐标)→ 渲染 → 运行 `finalize` 把关 → 交付 SVG 与回执。

JSON 长这样(泳道图节选,完整字段见 [泳道图规范](references/swimlane-spec.md)):

```json
{
  "diagram_type": "swimlane",
  "title": "线上下单履约 · 泳道图",
  "lanes": ["用户", "订单服务", "库存服务", "仓储物流(外部)"],
  "phases": [{ "label": "下单", "rows": [1] }],
  "nodes": [
    { "id": "n1", "label": ["① 提交订单"], "lane": 0, "phase": 0, "row": 0 },
    { "id": "n2", "label": ["创建订单", "状态:待支付"], "lane": 1, "phase": 0, "row": 0 }
  ],
  "edges": [
    { "from": "n1", "to": "n2", "sem": "sync", "kind": "direct" }
  ]
}
```

其他常用操作:

| 想做什么 | 怎么说 |
|---|---|
| 画其他图型 | "画一张登录时序图 / 订单支付状态机 / 系统架构图 / 数据流图" |
| 已有 Mermaid 想换风格 | "把这段 Mermaid 转成 diagram 的图" |
| 对比设计变更 | "对比这两版图,标出差异" |
| 改图 | "把 XX 节点移到 XX 阶段"(改 JSON 后重渲,不手改 SVG) |

## 文档

- [设计文档](docs/DESIGN.md):零坐标 + 三级布局意图 + 机器 pins 的布局体系、验证闭环与诚实性契约,以及与同类方案的逐项对比。
- 图型规范(按需阅读):[泳道图](references/swimlane-spec.md) · [时序图](references/sequence-spec.md) · [流程图](references/flow-spec.md) · [架构图](references/architecture-spec.md) · [数据流图](references/dataflow-spec.md) · [状态图](references/lifecycle-spec.md) · [校验与排错](references/check-tool.md)
- 开发者自检:`python scripts/regression.py` 回归全部示例;`python scripts/fireworks/fireworks.py doctor` 环境自检。

## 许可与致谢

- 本项目以 [Apache-2.0](LICENSE) 许可证开源。
- `scripts/fireworks/` 下的校验器源自开源项目 [fireworks-tech-graph](https://github.com/yizhiyanhua-ai/fireworks-tech-graph)(MIT),详见 [第三方软件声明](THIRD_PARTY_NOTICES.md)。
- 连线与内容纪律参考了 Mermaid 官方泳道原则及 ELK 等开源布局引擎的公开资料,一并致谢。
