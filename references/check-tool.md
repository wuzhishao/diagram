---
trigger-when: 校验失败排查/check 命令使用/data-graph-role 契约查询/几何契约诊断(G-* 规则、fixable)解读时
---

# 校验工具与声明契约

## 四道校验(全绿才算完成)

1. **渲染器内置**(输出前自动跑):text-fit 文字超宽 / 悬空引用 / 结构规则(如流程图 fork、join 的入出边数)
2. **几何契约门**(`finalize` 的第 3 道门;`regression.py` 对每张基线也过):
   ```bash
   python scripts/finalize.py <type> diagram.json out.svg
   ```
   从最终 SVG 独立解析并复核连线几何与标签净空。渲染器走线后已先用同一个契约库自查自修(只动连线,每条连线最多 2 次;换出来的走法还得与 fireworks 的碰撞检查兼容——不进入任何节点的外接矩形);这道门只查不修,不过不交付
3. **fireworks check**(几何质量门):
   ```bash
   python scripts/fireworks/fireworks.py check out.svg
   ```
   检查项:collisions(碰撞)/ composition / geometry / markers / xml,各 ok:true 全绿
4. **人环节检**(交付必做,机器查不了):Edge 打开目检字体渲染、乱码、语义正确性、整体美观

## 几何契约诊断解读

`finalize` 因几何契约失败时,诊断逐条打印并写进 receipt 的 `diagnostics`;每条含规则、元素、坐标、建议(`hint`)和 `fixable`。

| 规则 | 含义 | fixable | 该怎么做 |
|---|---|---|---|
| `G-ORTH` | 连线有斜线段,或整条线零长度(图上看不见) | renderer | 渲染器走线缺陷,改图无效,请上报 |
| `G-ANCHOR` | 连线端点没落在自己起点 / 终点节点的轮廓附近 | renderer | 同上 |
| `G-CLEAR` | 连线穿过它自己的起点、终点节点 | renderer | 同上 |
| `G-CLEAR` | 连线穿过别的节点(含便签);`element.node` 是被穿过的那个节点 | json | 挪开这个节点(便签换个位置)、缩短标签或减少节点;调整不了再如实上报 |
| `G-EDGE` | 两条连线共线重叠、箭头落点重合,或箭头搭在别的连线上 | renderer | 同上 |
| `G-NOOVERLAP` | 两个节点外框重叠 | json | 缩短标签、减少节点,或调整 lanes / stages / layers 声明 |
| `W-LANE` | 泳道图节点没有完整落在一条泳道内 | json | 同上(便签豁免) |
| `A-BOUND` | 架构图节点骑在边界上 | json | 调整 boundaries 的 wraps 或 layers |
| `D-STAGE` | 数据流图节点超出阶段带 | json | 调整 stages 声明或节点归属 |
| `S-LIFELINE` / `S-ORDER` | 时序图消息端点不在生命线上 / 消息没有逐条下移 | renderer | 时序图没有走线自由度,请上报 |
| `G-MARK` | 候选 SVG 的几何契约标记不全:节点或连线数少于输入里声明的 | renderer | 渲染器没有按标记契约输出,请上报(缺标记的元素这道门查不到,所以不让它空转通过) |
| `G-PARSE` | 候选 SVG 无法解析,或某条连线的路径解析不出坐标(为空,或用了契约库不认识的命令——只认绝对坐标的 M / L / Q / A / Z) | renderer | 同上 |
| 任何边级规则 | 连线带 `data-entry-side`:输入里显式声明了 `entry_side`,没有参与自动修复 | json | 去掉 `entry_side` 声明,或调整这两个节点的位置(渲染器对这条走法有缺陷) |
| `L-NODE` | 连线标签压住了节点 | renderer | 渲染器放标签时与这道门的判断不一致,或渲染器、时序图自身有缺陷:如实报告并上报 |
| `L-EDGE` | 连线标签压在了某条连线上(包括它自己那条) | renderer | 同上 |
| `L-LABEL` | 两个连线标签重叠 | renderer | 同上 |
| `L-MARK` | 候选 SVG 的标签标记不全:标签数少于输入里带标签的连线数 | renderer | 渲染器没有给连线标签打标记,请上报(缺标记的标签这道门查不到) |

- `fixable=renderer`:自动修复试过仍不过(诊断里写明"已尝试 N 种走法仍未通过")——优先当作渲染器问题:如实报告并上报,不要为它反复改 JSON。同一张图里若还有 `fixable=json` 的诊断,先按它们改图,改完它可能随之消失
- `fixable=json`:靠改图能解决,按"该怎么做"一列处理后重跑;计入修改 JSON 的修复轮次
- 标签放不下走不到这道门:渲染器在渲染门就报 `label-collision`(点名标签、连线、最挡路的东西),那是改图能解决的——缩短标签,或调整布局让出空间
- 软指标写进 receipt 的 `soft`(`crossings` 交叉数、`bends` 折点总数、`max_bends_per_edge`、`labels_on_border` 跨了容器边线的标签个数——泳道线不算),只报告、不拦截
- receipt 的 `repair` 记录渲染器这次修了什么:`attempted` 尝试的连线数,`applied` 每条接受的走法(`attempt` 1 贴身 / 2 外围);基线应恒为 0。自环和显式 `entry_side` 的连线不参与自动修复,不计入

## data-graph-role 声明契约(fireworks check 零误报的关键)

fireworks 的碰撞检测把一切 rect 当节点;泳道背景、阶段条、图例必须声明角色排除,否则 10 条全假阳:

| 元素 | 必须加的属性 |
|---|---|
| 泳道背景 rect | data-graph-role="container" data-container-id |
| 泳道阶段条 rect | data-graph-role="decoration" |
| 数据流阶段带 rect | data-graph-role="container" data-container-id |
| 图例组 g | data-graph-role="legend" |
| 页面头部背景 | data-graph-role="background" |
| 节点 | data-graph-role="node" data-node-id data-shape(rect / bar / diamond / circle / cylinder) |
| 连线(架构、数据流、状态、时序) | data-graph-role="edge" data-edge-id data-source data-target |
| 连线(流程图、泳道图) | **不带角色**,只有 data-edge-id data-source data-target(fireworks 会把带角色连线的交叉判为失败,而这两个图型的交叉只作软指标) |
| 泳道图里带显式 `entry_side` 的连线 | 在上一行的基础上另加 data-entry-side="right"(几何契约门据此说明"这条线没有参与自动修复") |
| 连线标签(流程图、泳道图、架构图、数据流图、状态图) | data-graph-role="label" data-graph-bounds="左 上 右 下" data-label-of="<连线 id>"(两道门都按 data-graph-bounds 查净空;时序图的消息标签早已带前两项) |
| 泳道便签 | data-graph-role="decoration" data-node-id data-shape="note"(照常当障碍物,豁免泳道归属) |
| 架构图边界 rect | data-graph-role="container" data-container-id |
| 时序图生命线 | data-graph-role="decoration" data-lifeline-of |
| 时序图消息标签的底板 rect(只在标签压到中间生命线时输出) | data-graph-role="decoration" data-mask-of=<消息 id> |
| 节点上的徽章小块 | data-graph-role="decoration" |

节点与连线标记由渲染器自动输出;几何契约门**只认标记**,没有标记的元素不进模型。直出 SVG 时人工必加,漏加即误报洪水。

## check 报错解读

- `path intersects rect`:先看 rect 是不是未声明的背景(加 role 属性);是真节点则说明连线穿过了节点——经 finalize 出图时这类问题先由几何契约门报出(`G-CLEAR`),按它的诊断处理;直出 SVG 时才会直接看到本条,那就改路由,禁止移节点硬凑
- `markers`:marker-end 引用未定义,检查 defs
- `canvas_clip: text[...] exceeds viewBox`:连线标签伸到画布外。经 finalize 出图时,渲染器放标签已经避开画布边界,出现本条说明渲染器有缺陷:如实报告并上报;直出 SVG 时手工摆的标签则挪回画布内。同一行节点的总宽超过画布时报的是节点(`canvas_clip: rect[...] exceeds viewBox`),那要缩短节点文字或减少同行的节点
- `label_overlap: text[...] intersects ...` / `composition_label_clearance: text[...] is too close to ...`:连线标签压住了节点、连线或别的标签,或净空不足 2px。经 finalize 出图时几何契约门会先按 `L-NODE` / `L-EDGE` / `L-LABEL` 报出,按上表那几行的"该怎么做"处理;直出 SVG 时才会直接看到本条——挪开或缩短标签
- 对外来 SVG 不查文字截断:截断靠 renderer 内置 text-fit + 目检

## audit.py 布局审计

```bash
python scripts/audit.py diagram.json
```

dump 全部节点坐标与每条边折点,用于人工核对布局走向(判断直连/顶进/走廊是否合理、有无贴边线)。
