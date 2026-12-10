---
trigger-when: 状态图/生命周期图渲染/JSON 编写/状态机布局与校验规则查询时
---

# lifecycle 状态图规范(JSON schema + 布局/校验规则)

## JSON 结构

```json
{
  "diagram_type": "lifecycle",
  "title": "订单支付状态机", "subtitle": "双圆=终态;虚线框=等待;⟲=重试",
  "states": [
    { "id": "s0", "label": ["提交"], "kind": "initial" },
    { "id": "s1", "label": ["待支付"], "kind": "normal" },
    { "id": "sw", "label": ["等待回调", "超时 2h"], "kind": "wait" },
    { "id": "sr", "label": ["支付重试"], "kind": "retry" },
    { "id": "sF", "label": ["已支付"], "kind": "final" },
    { "id": "se", "label": ["已关单"], "kind": "error" }
  ],
  "transitions": [
    { "from": "s0", "to": "s1", "label": "创建" },
    { "from": "sw", "to": "sr", "label": "失败" },
    { "from": "sr", "to": "sw", "label": "重试", "kind": "back" }
  ],
  "notes": [{ "level": "warn", "text": "重试上限 3 次,超限进入已关单" }]
}
```

## 字段说明

| 字段 | 值 | 说明 |
|---|---|---|
| states[].kind | initial/normal/wait/retry/final/error | **形状承 kind**:实心圆=初始/圆角矩形=普通/虚线框=等待/⟲徽章=重试/双圆=终态;error 由 sem 承色 |
| transitions[].kind | back | 显式回边声明(渲染器也会按分层自动识别向边) |
| transitions[].label | 事件/条件 | 悬于转移线上方;建议动词+条件(如"支付成功") |
| states[].sem | 语义色枚举 | 默认 existing;终态常用 success;异常态 error |

## 布局规则(渲染器自动,零坐标)

- 分层:从 initial BFS 深度(向下=推进方向);回边走右侧通道
- 层内定序:**多候选美学评分选优**(identity 输入序/barycenter/median;候选与得分入 receipt)
- 转移正交路由(直下/Z 走廊);自环右挂 hook
- 画布 1180 宽;复杂度预算 **≤12 状态**(超限拆总览+详情)

## 差异化校验(渲染器内置 semantic 层)

- FAIL:状态 id 重复 / dangling 转移引用 / 初始状态数 ≠1 / 状态数超 12 / text-fit / 线穿盒
- WARN(不阻断,stdout 提示):无终态 / 不可达状态

## 图型原则边界(反例)

- ❌ 时序图"消息行"套状态图——状态图转移是边不是行;循环/重试用回边表达
- ❌ 流程图"菱形判定"套状态转移——状态转移的条件写在 label,不新增判定节点
- ❌ 通用"美观"重排状态层——层=距初始的推进深度,语义不可变

## 蒸馏来源

UML statechart(实心圆/双圆语法)、Diagrammix(状态机=Sugiyama 共识)、zindex lifecycle family、candidate_scorer(多候选确定性选优)。
