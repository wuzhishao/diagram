---
trigger-when: 数据流图渲染/JSON 编写/血缘管道规则查询时
---

# dataflow 数据流图规范(JSON schema + 布局/校验规则)

## JSON 结构(要点)

```json
{
  "diagram_type": "dataflow",
  "stages": [{ "id": "src", "label": "数据源" }, { "id": "use", "label": "消费" }],
  "nodes": [{ "id": "mysql", "label": ["业务库 MySQL"], "stage": "src", "sem": "existing" }],
  "edges": [{ "from": "mysql", "to": "clean", "label": "增量", "sem": "async" }]
}
```

## 布局(渲染器自动,零坐标)

- stages=纵向阶段带(左→右,序=声明序;源→转换→存储→消费单调)
- 节点带内竖排居中;边水平优先(右出→列间隙走廊→左进)
- 锚点分布:同源出边按目标 y 序等分;同目标入边按源 y 序等分;间隙走廊按 sy 序错开
- 同阶段边=列内垂直直连
- 目标整行在源上方的跨阶段连线改走 L 形:右出→沿源中线到目标正下方→向上从目标底边进(L 形穿过其他节点时退回走廊走法);相邻阶段带之间有带标签的跨阶段连线时,间隙不小于标签宽度 + 12px
- 连线标签按共享的候选顺序放置:不压节点、不压线、不压别的标签,放不下报 label-collision
- 复杂度预算:≤6 阶段、≤18 节点

## 校验

FAIL:阶段/节点引用 dangling、**逆向边**(数据流必须单调左→右;回流语义改用 lifecycle)、超预算、text-fit。
语义色:storage=灰、external=白虚、async=灰虚线、changed=橙。

## 蒸馏来源

staged 管道语义、泳道引擎横向变体、zindex data-flow family。
