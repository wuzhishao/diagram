---
trigger-when: 架构图渲染/JSON 编写/分层与边界规则查询时
---

# architecture 架构图规范(JSON schema + 布局/校验规则)

## JSON 结构(要点)

```json
{
  "diagram_type": "architecture",
  "layers": [{ "id": "edge", "label": "接入层" }, { "id": "data", "label": "数据层" }],
  "components": [{ "id": "api", "type": "backend", "label": ["API 服务"], "layer": "svc", "sem": "changed", "evidence": [...] }],
  "connections": [{ "from": "api", "to": "mq", "sem": "async", "label": "任务投递", "kind": "back" }],
  "boundaries": [{ "id": "tz", "label": "内网信任区", "kind": "trust-zone|region", "wraps": ["api"] }],
  "constraints": [{ "type": "below|sameRow", "a": "x", "b": "y" }]
}
```

## 字段与类型学

| 项 | 说明 |
|---|---|
| type 七类 | frontend/backend/database(圆柱)/cloud/security(紫)/messagebus(波浪)/external(白虚) |
| layers | **L2 语义分层带**(自上而下,层序=声明序);未声明→拓扑分层兜底(receipt 提示建议声明) |
| constraints | L3 稀疏约束:below(a 移 b 下一层)/sameRow(a 与 b 同层相邻) |
| boundaries | region 灰虚/trust-zone 紫虚包裹框,按 wraps 组件 bbox 自动 sizing;**禁嵌套**(组件不得被多边界包裹) |
| sem | 语义色体系;改动=橙+副行证据 |

## 布局与路由(渲染器自动,零坐标)

- 层内定序:多候选评分选优(输入序 tie-break);回边/跨层边参与者排层内最右
- 下行边:锚点分布(同源按目标序等分出/同目标按源序等分入)+ 行间走廊(升降双序实测交叉数选优)
- 回边/跨层:右缘通道右出右进
- 同层相邻节点之间有带标签的连线时,间距不小于标签宽度 + 12px(为标签让位)
- 连线标签按共享的候选顺序放置(长段优先;沿线取中点 / 1/4 / 3/4 / 两端;先躲容器边线):不压节点、不压线、不压别的标签,放不下报 label-collision
- 边界标签:白底、边界色描边与文字(浅底深字,小字号不发虚)
- 复杂度预算:≤20 组件、≤3 边界、**单源扇出≤3 且建议同向**(超限提示拆总览+详情;宽混向扇出是 NP-hard 区,拆图优于硬排)

## 校验

FAIL:组件/连接/边界/约束 dangling 引用、id 重复、类型不在七类、边界嵌套、超预算、text-fit、标签放不下(label-collision);连线穿节点等几何问题由 finalize 的几何契约门报出。
WARN:未声明 layers、自由层溢出。

## 蒸馏来源

Archify 类型学与 #8(语义网格方向)、Bausteinsicht kind-layered、zindex hierarchical、ELK 复合边界。
