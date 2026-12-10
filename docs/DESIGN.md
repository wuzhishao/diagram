# diagram v2.0.0 重构设计方案(落地版)

> 状态:已落地(v2.0.0) | 日期:2026-10-10 | 前身:v1.2.0(项目内原型)
> 目标:吸收 Archify v3 方法论精华,全量重构缺陷部分;**跨项目通用、纯离线零依赖、输出 SVG、源头零坐标 JSON 可编译可修改**。

---

## 0. 背景与目标

| 项 | 内容 |
|---|---|
| 现状 | v1.2.0:三图型(泳道/时序/流程窄域),Python 零依赖,fireworks 校验,11 张实战图迭代验证 |
| 重构动因 | ①验证两步手工靠纪律粘合 ②flow 窄域无回边/并行 ③无 schema/receipt/delta/Mermaid ④项目绑定无法跨项目 ⑤~5,800 行遗留死代码 |
| 目标形态 | 六图型 + delta 对比 + Mermaid 迁移;finalize 单命令验证闭环;三级布局意图词汇;机器 pins 锚定;全项目通用 |
| 不变式 | SVG 产物、JSON 单真相、改 JSON 秒级重渲、中文优先、22 字纪律、2160 画布、Edge 目检 |

## 1. 总原则(7 条,全程有效)

1. **零坐标创作不变式**:LLM 永不书写 x/y;布局意图经三级词汇(数组顺序/语义分层/稀疏成对约束)表达;坐标只能由机器产出(pins)
2. **确定性纪律**:渲染全程禁随机(force 类算法排除:Kendo 文档标注 non-deterministic)、迭代全序化、输入顺序为一等定序约束;同输入同输出,pin 后逐字节一致
3. **单一质量门**:`schema → render 三层校验 → fireworks check` 一条命令;退出码 0/1/2;`--draft` 是生命周期状态(DRAFT 水印+禁归档)而非第二质量档
4. **纯离线零依赖**:Python 3 标准库;不引入 Node/浏览器/网络/更新检查
5. **渐进披露**:SKILL.md 主文件 ≤100 行,细节全在 references
6. **零项目绑定**:代码/schema/规则/文档层零项目绑定字样;项目特定归档规则归项目 AGENTS.md
7. **诚实性契约**:非零退出≠成功;机器门结果与人工目检(字体/业务语义)独立报告不得混言;修复 ≤3 轮,超限降级(报告+audit dump+人决策)

---

## 2. 前期分析汇总

### 2.1 Archify v3 vs 前身 v1.2.0 穷举对比

| 维度 | Archify | 前身 v1.2.0 |
|---|---|---|
| 本质 | 通用英文生态"验证驱动交互图工厂":typed JSON→多重自动门(含真实浏览器)→单文件交互 HTML | 中文场景"几何安全 SVG 排版器":中文描述→零坐标 JSON→Python 渲染→静态 SVG 嵌文档 |
| 哲学 | 机器验证闭环消灭谎报 | 渲染器确定性消灭布局错误 + 中文内容纪律消灭文字废话 |
| 图型 | 5 种:architecture/workflow/sequence/dataflow/lifecycle | 3 种:泳道/时序/流程(窄域);**泳道图为独有** |
| 输入 | 英文描述/Mermaid/代码库证据 | 中文描述 |
| IR | typed JSON 每图型独立 schema | diagram.json 规范在 spec.md(无 schema 文件) |
| 坐标 | **含几何**(architecture 需作者写 placement) | **零坐标**全自动 |
| 复杂度控制 | "无上限"(showcase 门事后兜底) | **硬预算**(≤5 泳道/≤18 节点/≤22 汉字,超限拆图) |
| 输出 | 单文件交互 HTML(内嵌 Viewer) | 静态 SVG |
| 校验 | schema+布局规则+确定性检查+**真实浏览器**四道门 | 三层内置校验+fireworks check 六项;无浏览器实证 |
| 诚实契约 | 强制区分 artifact/浏览器证据/截图/人工评审,禁止虚报 | 机器项与人环节检分报;未到退出码级 |
| 内容治理 | 无对应物(泛化措辞) | **量化字数纪律/语义色体系/分级 callout/黑话翻译** |
| 工程化 | 时间戳会话目录,无归档生命周期 | 会话目录+specs 归档+文档嵌入+作废三步(但绑定单一项目) |
| 运行环境 | Node ≥18+浏览器+联网更新检查 | Python 3 纯标准库,全离线 |
| 独有能力 | Delta 对比/grounding 源码证据/deployment-ownership 档/动效导出 | 泳道图/中文 CJK 字宽实证/设计文档嵌入归档 |

### 2.2 六路线融合裁决总表(20 项)

| # | 项 | Archify 优/劣 | 前身 优/劣 | 路线 | 理由 |
|---|---|---|---|---|---|
| 1 | 单命令门编排 | 一条命令=一套真相,无漏步 / 命令重(浏览器门/SHA 冻结) | 步骤轻 / 两步靠纪律粘合,忘跑 check 是真实风险 | ②吸收后调整 | 吸收"单命令=全门+receipt"骨架,砍离线不需要的重量 |
| 2 | typed JSON Schema | 错误第一时间机器暴露,path 定位 / 全封严格,演进成本高 | 灵活+渲染期兜底 / 反馈滞后、散文非机器可断言 | ②吸收后调整 | 吸收 schema+path 诊断;允许扩展字段,单机演进无生态包袱 |
| 3 | receipt 机器回执 | 可追溯/机器断言 / 文件略多 | 零文件 / 回归断言靠人眼 | ①直接吸收 | 无语境冲突参数;回归逐字节比对与归档凭证刚需 |
| 4 | 诚实性契约 | 退出码条款化治谎报 / 依赖模型遵循 | 已有正确价值观+目检域知识 / 未条款化到退出码级 | ③两边混合 | Archify 出条款结构,前身出 CJK 目检域知识,两类结果独立报告 |
| 5 | 修复循环上限 | 防 token 焚烧防整图重写 / 上限武断 | 简单 / 无上限可无限循环 | ①直接吸收 | 参数微调 3 轮;追加降级路径(报告+audit+人决策) |
| 6 | Architecture 图型 | 组件类型学+boundaries 是语义资产 / 坐标 authored 是负期望(Dwyer 2009) | 无此图型 | ②吸收后调整 | 吸收类型学与边界;坐标→零坐标+顺序+pins |
| 7 | Dataflow 图型 | 四元语义一等公民 / 英文域词汇错位 | 无;泳道可横向复用 | ②吸收后调整 | 吸收四元语义,词汇映射通用技术词汇 |
| 8 | Lifecycle 状态图 | 状态语义分类有价值 / 绑定坐标体系 | flow 重构底座可用(前身侧贡献) | ③两边混合 | 前身出布局底座,Archify 出状态语义,UML 语法通用 |
| 9 | flow 通用化 | 完整支持但实现绑坐标哲学不可搬 | v1 窄域假设是布局算法根基,无法增量修补 | ④删除重建 | 唯一"根基缺陷"项;ELK 分层纪律蓝本新建 |
| 10 | Delta 对比 | 五类分类学经 81k star 打磨 / 输出绑 HTML 三视图 | 无 | ②吸收后调整 | 分类学+机器回执直接继承;呈现换 SVG 统一画布 |
| 11 | Mermaid 输入 | 曾计划 parser 实测后砍掉改 prompt / prompt 非确定、烧 token | 无 | ③两边混合 | Archify 砍 parser 的理由(价值=LLM 判断力)对前身(价值=确定性渲染)不成立→parser 翻案作快路,prompt 作慢路兜底 |
| 12 | grounding/evidence | 证据字段化思想 / repo-root 校验绑定 git 场景 ROI 低 | 有内容级证据纪律,无结构化字段 | ②吸收后调整 | 吸收字段化;轻量为通用 kind 枚举+finalize 提醒 |
| 13 | deployment-ownership 档 | fail-closed 契约 / 本项目场景无实证需求 | 无 | ⑥保持 | backlog,YAGNI |
| 14 | 主题化 | CSS 变量一份 JSON 多风格 / 暗色无消费场景(文档白底) | 单一视觉与 specs 一致 / 无层次区分 | ②吸收后调整 | 只吸收 CSS 变量架构+2 预设,不做暗色 |
| 15 | 质量档 showcase/standard | 探索期宽松需求真实 / **双真相自证**(官方 cookbook 警告"4 项检查≠showcase 验收") | 单一"全绿才交付" / 探索期被迫全绿 | ③两边混合 | 单一门为骨架+--draft 生命周期状态;质量定义永远只有一个 |
| 16 | HTML Viewer/动效/WebM | 完整 | Non-Goals 明确排除 | ⑥保持 | 输出 SVG 是环境硬约束 |
| 17 | 更新检查 | finalize 内置 | 离线纪律 | ⑥保持 | 内网离线硬约束 |
| 18 | 布局哲学 | 坐标=编辑稳定 / LLM authored 负期望+纠错栈重 | 零坐标=语义单真相 / 小改全局重排风险(yWorks 实证通病) | ③两边混合 | 零坐标创作+顺序一等约束(ELK model order)+pins 毕业(Archify"坐标在 JSON"形式,语义改机器产物) |
| 19 | 复杂度预算 | 无上限交给事后门 / 门是事后,失控风险 | 硬预算事前防失控,与中文 22 字可读性实证绑定 | ⑥保持 | 语言级约束非项目级;新图型按同纪律扩展 |
| 20 | 目录/归档协议 | 项目无关会话目录 / 无归档生命周期 | specs 归档链深度整合 / **硬编码单一项目结构,换项目即失效** | ②吸收后调整 | 吸收项目无关性;归档细则外移项目 AGENTS.md,技能两层架构 |

**路线分布**:①直接吸收 2 项 | ②吸收后调整 8 项 | ③两边混合 5 项 | ④删除重建 1 项 | ⑤追加并存 0 项 | ⑥保持 4 项。
**⑤零采用**:任何并列通道=分裂真相。**方法论三结论**:吸收前还原对方取舍语境(Mermaid 翻案);"直接吸收"极少成立(2/20),骨架与参数拆开评估;前身优势在内容治理层、Archify 优势在验证工程层,互补不重叠。

### 2.3 布局意图表达模型穷尽对比(8 种可行方案)

| 方案 | 意图表达 | 代表与实证 | 布局合理 | 输出稳定 | LLM 适配 | 纯 Python 可行 |
|---|---|---|---|---|---|---|
| A 纯自动零坐标 | 什么都不写 | Mermaid/dagre 默认 | 中(NP-hard 天花板,意图全丢) | 差(Mermaid #2833/#6166 每次渲染不同) | 好 | ✅ |
| B 手写坐标 | 每节点 x/y | Archify v1、draw.io | 上限高下限低 | 好 | **差:Archify #8 自认"LLM 第一痛处"** | ✅ |
| C 零坐标+顺序+机器 pins | 数组顺序+定版锚定 | **zindex(2026 agent 专用)完全同构** | 中上 | 好(pin 后) | 好 | ✅ |
| D 声明式约束 DSL | 集合+约束 | SetCoLa(EuroVis 2018) | 上 | 中(力求解) | 中 | ❌ 需 WebCoLa+VPSC |
| E 语义分层/网格 | tier/layer/row/col | Archify #8 官方修复、Bausteinsicht、block-beta | 上 | 好 | 好 | ✅ 纯排序 |
| F 稀疏成对约束 | above/below/leftOf/rightOf/sameRow | zindex order 约束、PlantUML Rel_Down | 上 | 好 | 好(五词表) | ✅ 拓扑排序 |
| G from-sketch/增量 | 已有坐标当提示 | yWorks 增量布局(商业旗舰) | 上 | 好 | — | ✅(=pins 语义) |
| H 全局策略参数 | direction/spacing | d2/Kendo/现 CFG | 辅助 | 好 | 好 | ✅ 已有 |

**三条铁证**:①ELK 官方拒绝做泳道(elkjs #92)——通用引擎做不好泳道;②KIELER 论文:时序图无已发表通用算法,全部专用管线;③zindex 按图族分派算法(architecture→hierarchical、sequence→专用时序解析器)——与"每图型渲染器"同构。

### 2.4 布局路线三维裁决

| 要求 | 纯零坐标 | 坐标 placement | 混合(C+) |
|---|---|---|---|
| 布局合理 | 小图域可用(交叉 NP-hard 但 ≤20 节点可近优) | LLM 手摆负期望(Dwyer 2009:最好手工才追平物理自动) | 小图域自动+语义约束提升上限 |
| 输出稳定 | 可复现需主动工程(ELK 去随机化教训;elkjs #368 同输入异输出 bug);编辑稳定性弱(加一条边图剧变——yWorks 文档原话) | 坐标是数据天然稳定 | 可复现=确定性纪律;编辑稳定=顺序约束+pins |
| 内容清晰 | 标签 ELP NP-hard,靠域规则(标签悬线上+4px+CJK 字宽) | 靠作者,放错无人纠(除非建纠错栈) | 域规则+碰撞门拦截 |

**裁决:C+ 方案**(零坐标创作 + 三级意图 + 机器 pins)——学界(KIELER model order)与工业界(ELK/yWorks 增量/C4 pinning)十年收敛的共同终点。

---

## 3. 布局体系:C+ 架构(专用外壳 + 共享内核)

### 3.1 三级意图阶梯(输入侧,全图型通用)

| 级 | 词汇 | 说明 | 来源实证 |
|---|---|---|---|
| L1 | 数组顺序 | 免费;声明序=交叉最小化近优初始解 | arc-kit/Mermaid |
| L2 | `layers: [{id, label}]` | 语义分层声明,节点引用 layer,渲染为横向分层带(架构/数据流用) | Archify #8/Bausteinsicht/block-beta |
| L3 | 稀疏成对约束 | 五词表 above/below/leftOf/rightOf/sameRow,每图限量 | zindex/PlantUML |

### 3.2 共享内核(scripts/lib/)

| 组件 | 职责 |
|---|---|
| candidate_scorer | 多候选生成(顺序保持/barycenter/median/L2 分层主导/参数变体,全确定性来源)+ 美学评分(硬项:穿盒/重叠零容忍;软项:交叉>弯折>边长方差>标签净空)选优,候选得分入 receipt |
| ortho_router | 正交路由(泳道/流程/状态/架构共用,routing_common 扩展) |
| text_metrics | CJK 字宽标定(既有:CJK 1em/大写 0.68em/小写 0.56em/窄标点 0.34em,全角区间 0x2000-22FF) |
| geometry / theme / receipt | 几何/主题/回执公共库 |

### 3.3 六图型专用算法:候选穷举分析与最终矩阵

> 求解侧与意图侧的关系:C+ = 意图侧 E+F+G+H(三级阶梯+全局参数+pins),求解侧按图型分派专用算法(§2.3 三铁证:ELK 拒做泳道/KIELER 时序无通用算法/zindex per-family)。
> **统一评估维度(7 项)**:①布局合理(交叉/弯折/回流) ②结构语义正确(图型语法) ③内容清晰(标签净空/CJK) ④确定性 ⑤意图融合(L1/L2/L3 承接) ⑥实现成本(资产复用) ⑦窄域质量(≤20 节点)。

#### 泳道(3 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| A1 lane 约束分层(现状:行序=时序+顶进走廊+轨道分配器) | 确定性已实证;泳道=职责语义满分;CJK 已处理;代码资产现成 | 跨道邻居不对齐(长链蛇形风险) | **基座** |
| A2 BPMN 2026 三点(全局垂直索引+泳道边界 cap/Anchor-Run 修漂浮/Compressor) | 跨道对齐显著降交叉;修"直线变波浪" | 实现增量中等;Compressor 与走廊轨道需调和 | P2 后增强(取前两点) |
| A3 泳道序自动优化(yWorks arrangeSwimlanes) | 减道间穿越 | **破坏 L1 声明序**(泳道序=职责主次);编辑不稳定 | 仅可选 `--optimize-lanes` |
| A4 通用分层(dagre/ELK) | — | elkjs #92 官方实证不可行 | **排除** |

#### 时序(3 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| B1 专用管线(现状:声明序生命线+标签驱动列距+净空 80) | d2/KIELER/mermaid 三生态同构;已达标实证 | 交互跨度大时来回长线 | **不动** |
| B2 KIELER 生命线自动排序 | 缩短长线 | 破坏 L1(参与者序=调用链叙事) | backlog 可选 |
| B3 垂直压缩+标签管理 | 紧凑 | 压行距伤可读性(画布垂直不紧张) | 不做 |

#### 流程(P2 重建,4 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| C1 分层 Sugiyama 变体+**回边侧走廊** | 回边显式(走廊资产复用);并行网关自然;多候选评分;Graphviz/zindex 同路 | 实现量最大 | **采纳** |
| C2 通用分层+feedbackEdges | 实现最简 | 回边穿层视觉差,与主链混流 | 排除 |
| C3 Reingold-Tilford 树 | 树场景最优 | 不支持汇合(流程是 DAG 非树) | 排除 |
| C4 力导向/放射 | — | 非确定/无流向语义 | 排除 |

#### 状态(P2,2 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| D1 flow v2 底座+状态语义+正交路由 | 复用 P2 全部成果;状态机=Sugiyama 共识;自环 hook/终态双圈语法清晰 | 嵌套复合状态本期不支持(schema 明禁,超限拆图) | **采纳** |
| D2 Harel 正交专用(复合状态) | 学术正统 | 成本高;业务域罕见嵌套需求 | backlog |

#### 架构(P3,4 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| E1 **L2 语义分层带**+层内 barycenter | 分层=架构语义事实;Bausteinsicht/Archify #8/block-beta 三实证;层序=声明确定性强 | 必须声明 layers | **主算法** |
| E2 通用拓扑分层 | 零声明可用;zindex 同路 | 自动分层按依赖不按语义,可能违背架构直觉 | **兜底**(receipt 提示补 layers) |
| E3 row/col 网格 | 实现最简 | 纯网格无架构语义;尺寸不均浪费空间 | 不采用(E1 已吸收其确定性优点) |
| E4 力导向 | — | 非确定+无方向语义 | 排除 |

#### 数据流(P3,3 候选)

| 候选 | 优 | 劣 | 裁决 |
|---|---|---|---|
| F1 泳道横向变体(阶段=纵向带) | 复用泳道引擎;阶段语义清晰;≤6 阶段预算适配 | 分叉汇合密集时带内拥挤 | **采纳** |
| F2 通用 LR 分层 | 零声明自动 | 阶段语义弱(自动分层≠业务阶段) | 兜底 |
| F3 Sankey 桑基 | 流量比例表达 | 宽度编码非目标;复杂 | 排除 |

#### 最终算法矩阵

| 图型 | 主算法 | 兜底 | backlog 增强 | 明确排除 |
|---|---|---|---|---|
| 泳道 | A1 lane 约束分层(现状) | — | A2 前两点;A3 可选开关 | A4 通用分层 |
| 时序 | B1 专用管线(现状不动) | — | B2/B3 可选 | — |
| 流程 | C1 分层+回边侧走廊+多候选(P2) | — | — | C2/C3/C4 |
| 状态 | D1 flow v2 底座+状态语法(P2) | — | D2 复合状态 | — |
| 架构 | E1 语义分层带+层内 barycenter(P3) | E2 拓扑分层+提示 | — | E3/E4 |
| 数据流 | F1 泳道横向变体(P3) | F2 LR 分层 | — | F3 |

**共性规则**:全类型共享 ortho_router 正交路由(时序例外:直线消息+自环 hook);全部走 candidate_scorer 多候选评分(时序例外:布局由消息序唯一确定,单候选);全部接受 L1/L3 意图,E1/F1 额外接受 L2。

### 3.4 pins 机制(输出侧锚定)

- 形态:顶层 `"pins": {nodeId: {x, y}}`,**机器写入**(`finalize --pin` 全门通过后回写)
- 元数据:携带**源语义 hash + 渲染器版本**;hash 不匹配→自动降级为顺序提示(未受影响节点保留参考位,受影响/新节点自动排——zindex"新节点放邻居旁"模式);渲染版本不匹配→提示一键 re-pin,禁止静默沿用
- receipt 报告 pins 状态(pinned / partial / degraded);删除 pins 字段即回全自动
- 归档图与 specs 基线默认 pin(重渲逐字节一致)

### 3.5 明确排除项

| 排除 | 理由 |
|---|---|
| force/力导向类 | 非确定性(Kendo 文档明确 non-deterministic/not reproducible),违反确定性纪律 |
| SetCoLa 式约束求解器 | 需力导向+VPSC,纯标准库移植成本过高;circle/hull/padding 在 ≤20 节点业务域无用武之地;L2+L3 覆盖其本域 95% 实用价值 |
| LLM 手写坐标通道 | Archify #8 官方自认"LLM 第一痛处";Dwyer 2009 实证负期望 |
| 小规模精确穷举(分支定界) | 理论可行(C-IGDP),首版过度工程,列 backlog |

---

## 4. 验证与交付体系

```
finalize.py:
  门1 schema(path 定位诊断,如 /nodes/3 (id:router))
  门2 render + 三层内置校验(syntactic/structural/semantic)
  门3 fireworks check 六项(xml/markers/collisions/geometry/composition/+)
  交付:渲染到同目录候选文件 → 全门通过 → os.replace 原子替换(失败不动旧成品)
  receipt(*.receipt.json):门状态/源 JSON hash/渲染器版本/pins 状态/候选得分/时间戳
  退出码:0=全绿 | 1=门失败(receipt 指明 gate+条目) | 2=用法错误
  修复:≤3 轮且只修被点名对象;超限→降级报告+audit dump+人决策
  --draft:跳过构图优化轮只跑硬门,产物 DRAFT 水印,禁归档
  --pin:成功后回写 pins(含元数据)
```

诚实性契约条款:退出码 0 + receipt 在=机器全绿;字体渲染/业务语义=人工 Edge 目检必做;两类结果独立报告不得混言;禁止声称未执行的检查。

## 5. Delta 对比设计

### 5.1 配色三候选方案对比

| 方案 | 配色 | 出处 | 优点 | 缺点 | 裁决 |
|---|---|---|---|---|---|
| 甲 | 绿=新增/红灰幽灵=删除/琥珀=变更/紫=移动/未变灰化 | EMF Compare/RCVDiff/KIELER/diagrams-js/git --color-moved | git 先验最强;"删除=幽灵虚线+更浅"亮度分层黑白打印可辨 | 绿-红是色盲重灾区对(8% 男性),必须配冗余编码 | **✅ 采纳** |
| 乙 | 蓝=新增/橙=删除 | hermes 色盲模式/欧盟数据门户 | 红绿色盲下完全可分 | 违背 git 先验;与语义色跨文档反转(蓝=既有→新增?橙=改动→删除?) | ✗ |
| 丙 | 纯中性+形状 | WCAG 极端保守 | 零色盲问题 | 零色彩扫视定位差异效率暴跌;Kelter 2003 实证彩虹图无用,零色更糟 | ✗ |

### 5.2 定稿配色表(方案甲)

| diff 状态 | 色 | 冗余编码(主载体,WCAG 1.4.1) |
|---|---|---|
| 新增 | 绿 | 实线框+左上角「新增」徽章 |
| 删除 | 去饱和红灰+更浅(亮度分层) | **虚线幽灵框**(不存在感)+「删除」徽章 |
| 变更 | 琥珀(与语义橙=改动同向,跨文档一致) | 双层描边+「变更」徽章 |
| 移动/重路由 | 紫(git moved 先例) | 「移动」徽章+起止虚线痕迹 |
| 未变 | 灰化降透明 | — |
| 硬约束 | 图例必带(底部条带);删除节点文字保留可读(不删除线——Kelter:被删内容常需细读) | — |

### 5.3 机制

- 分类学(直接继承 Archify):**added / removed / changed / moved / rerouted**;moved 独立检测(git --color-moved 先例:防"挪位置"被误报为"删+加"产生巨大 diff)
- 布局基准:**v2 布局为基,v1-only 节点以幽灵样式插入其原相对位置**
- 呈现:统一画布 SVG 为主(嵌文档最友好);变更 >40% 元素→提示 Before/After 并排双联
- 输出:`*.delta-receipt.json` 变更摘要(五类计数+逐项明细)

## 6. 质量档裁决

| 维度 | 双质量档(Archify showcase/standard) | 单一门+draft(定稿) |
|---|---|---|
| 回归基线 | 每张基线标注档位,矩阵 ×2 | 一套基线,pin 后逐字节比对 |
| LLM 决策面 | 档位选择=可静默选错的决策点 | 无档位;draft 是显式用户指令 |
| 输出方差 | standard 允许 warn→质量随档位漂移 | 唯一目标态,方差最小 |
| 探索速度 | 降档实现 | `--draft`:只跑硬门+水印+禁归档 |
| 认知税 | **Archify 自证**:官方 cookbook 需专门警告"4 项检查回执≠showcase 验收" | 质量定义永远只有一个 |

## 7. Mermaid 双路

- **翻案依据**:Archify 曾计划 parser,实测后砍掉改 prompt(README_ZH 原话:"auto-layout+archify CSS 并不比原生 Mermaid 好看多少")。其砍 parser 的理由建立在"价值=LLM 布局判断力"上;前身价值=确定性渲染,parser 输出恰好喂给确定性引擎——语义保真、可测试、可回归、零 token。同一决策相反结论。
- **快路**:`mermaid2json.py` 窄域确定性 parser

| 语法 | 支持范围 |
|---|---|
| flowchart | 节点/边/subgraph/菱形判定 |
| sequenceDiagram | participant/message/alt/else/loop/note |
| stateDiagram-v2 | state/transition/fork/join/[*] |

- 不支持语法**显式报错不静默丢弃**;**慢路**:SKILL.md prompt 指引(LLM 读 Mermaid 手写 JSON)兜底长尾

## 8. 遗留代码处置(五组件群解剖)

| 组件群 | 文件(行数) | 功能 | 现状 | 处置 |
|---|---|---|---|---|
| ① 校验核心(活代码) | validate_svg(855)/fireworks_geometry(279)/composition_quality(233)/semantic_contracts(629)/diagram_ir(180)/svg_canvas(64)/style_quality(52) | check 六项 | 每次画图在用 | **留原位** |
| ② 14 图型渲染器 | generate-from-template.py(3,415) | 14 图型模板生成(含 architecture/data-flow/state-machine) | 依赖 templates/ 目录**已缺失**,不可运行 | 移 `legacy/`,P3 评估门读透后定回收/自研 |
| ③ GIF 动画引擎 | motion.py(2,381) | SVG→GIF,12 预设 | 依赖 svg2gif.js **不存在**,不可运行;GIF 是 Non-Goal | 移 `legacy/` |
| ④ 交互 HTML 导出 | interactive_html.py(336)/export-interactive-html.py(8) | SVG 安全化+交互 HTML | 可运行但 Non-Goal;sanitize_svg 被 ③⑤ 引用 | 移 `legacy/` |
| ⑤ PNG 导出 | png_export.py(55) | SVG→PNG | 未被主工作流使用 | 移 `legacy/` |

- 前置:**fireworks.py 顶层 import 改子命令内惰性加载**,check 链与遗留物断开后才能安全隔离
- legacy/ 内部依赖处理:惰性加载时将 legacy/ 目录加入 sys.path(其内部相互引用 + 对校验核心的引用均可解析);不可用命令诚实报错

## 9. 通用化设计(零项目绑定)

### 9.1 两层架构

- **Skill 层(通用,任何项目行为一致)**:会话目录=`<项目根或 cwd>\画图\<yyyyMMdd-主题>\`(项目根探测 AGENTS.md/.git,cwd 兜底);终版默认留会话目录,项目有约定则从其 AGENTS.md;**不探测绑定单一项目结构、不预设 specs**
- **项目层**:原项目归档细则(specs 归档/文档嵌入/作废确认)外移到该项目工作区的 AGENTS.md(~4 行条目);未来其他项目各写各的 AGENTS.md 条目

### 9.2 七处去绑定清单

| # | 位置 | 痕迹 | 动作 |
|---|---|---|---|
| 1 | 技能名 | 项目前缀 | 改名 `diagram`(P0) |
| 2 | 输出目录协议 | AGENTS.md 根探测+superpowers\specs 硬编码 | 通用化前移 P1;细则 P5 外移 |
| 3 | 语义色命名 | "项目名+语义色" | 去名化为"语义色体系"(通用业务评审语义) |
| 4 | dataflow 词汇表 | 电商域词汇 | 通用技术词汇(数据表/API/消息队列/文件/对象存储/批处理) |
| 5 | evidence 字段 | 电商示例 | 通用 kind 枚举 doc/code/table/api |
| 6 | examples 基线 | 全电商场景 | 每图型 ≥2 基线中 ≥1 非电商域;支付类样例保留(中文复杂度压力样例) |
| 7 | 内容纪律示例 | 表/接口版本写死 | 通用表述+开放举例 |

语言级保留:中文优先、22 字纪律、2160 画布、Edge 目检(中文项目通用,非项目绑定)。

## 10. 数据契约

- `diagram_type` 必填枚举(六图型),JSON 自描述(delta/回归/归档依赖)
- schema v1:六图型独立 schema+common 共享段;允许扩展字段(evidence/pins/L2/L3);**向后兼容承诺**(v1 JSON 永可读)
- evidence 可选:`[{kind: doc|code|table|api, path, note}]`;finalize 提醒未标注节点
- 版本单真相 `skill-release.json`(修 frontmatter 失真:1.1.4 vs v1.2.0 不一致)

| 图型 | 复杂度预算 |
|---|---|
| 泳道 | ≤5 道、≤18 节点、单行 ≤22 汉字(既有) |
| 时序/流程 | 沿用既有纪律 |
| 架构 | ≤20 节点、≤3 层边界 |
| 数据流 | ≤6 阶段、≤18 节点 |
| 状态 | ≤12 状态 |

超限→拆总览+详情两张图(延续既有纪律)。

## 11. 阶段实施计划

### P0 固化与清障(零行为变化)
| 任务 | 状态 |
|---|---|
| 整目录快照(62 文件) | ✅ |
| 捕获基线:三 SVG check 全绿(exit 0)、泳道基线重渲与基线**逐字节一致** | ✅ |
| 本地 git 仓初始化提交锁定 v1.2.0(52 文件) | ✅ |
| 改名 `diagram`(目录+SKILL.md name/标题) | 待执行 |
| fireworks.py 惰性 import 解耦 + legacy/ 隔离五遗留物 | 待执行 |
| skill-release.json + frontmatter 版本修正 | 待执行 |
| regression.py 一键回归器 + .gitignore | 待执行 |

**验收**:解耦前后 check 六项全绿一致;regression 一键全绿;git 提交留存。

### P1 验证闭环+通用目录
lib/ 共享内核六组件;三图型 schema+diagram_type;finalize 全契约(门序/原子交付/receipt/退出码/--pin 含元数据失效策略/--draft);**目录通用化改写**;SKILL.md 增量(诚实契约/修复上限)。
**验收**:坏 JSON path 定位截住;超 3 轮触发降级;pins 语义变更降级实验通过;**三基线与 P0 快照逐字节一致**;测试图走通用目录。

### P2 flow 重建+lifecycle
flow v2 通用 DAG(确定性分层定序+回边侧走廊+并行网关+多候选选优+L3 约束);lifecycle 复用底座+状态语义;旧 v1 `--legacy` 兜底。
**验收**:回边审批流/并行网关/状态机各 2 张基线(含非电商)全绿+pin 字节稳定;旧三基线零回归。

### P3 architecture+dataflow(前置评估门)
**评估门**:读透 legacy/generate-from-template.py 布局算法 → 回收/自研决策报告 → **用户拍板后开工**;architecture(layers 语义分层+boundaries 自动 sizing+7 类组件类型学);dataflow(横向变体+通用词汇);语义色并入。
**验收**:含信任边界架构图+ETL 数据流各 ≥2 基线(≥1 非电商)全绿;pin 字节稳定。

### P4 delta+Mermaid
delta.py(五类+方案甲+v2 基准幽灵插入+delta-receipt);mermaid2json.py 三语法子集+慢路指引。
**验收**:两版图 diff 五类正确含 moved;Mermaid 三语法样例转 JSON 过全门。

### P5 通用化收尾+定稿
AGENTS.md 外移条目(_bat 备份);theme CSS 变量化+2 预设;SKILL.md 全面重写(finalize 工作流/六图型路由/契约/draft/pins/evidence/Mermaid 双路/复杂度预算/非六图型明确拒答策略/触发词中文锚定+英文尾巴);examples 扩充(每图型 ≥2 含非电商+delta+Mermaid,全部 --pin 定版);**grep 通用审计**。
**验收**:regression 一键全绿(逐字节);模拟其他项目目录行为一致;SKILL.md ≤100 行;grep 零项目绑定字样(规则文档层);AGENTS.md 条目生效。

## 12. 风险矩阵

| 风险 | 缓解 |
|---|---|
| 架构图布局算法(P3 最大) | 前置评估门双路可切;≤20 节点窄域;失败降级提示拆图 |
| flow 重建动主链 | P0 regression 先立基线;v1 --legacy 共存至 P2 验收 |
| pins 失效场景 | 语义 hash+渲染版本双校验,降级策略已定义(P1 实验) |
| 解耦隔离误伤 check | P0 验收比对解耦前后输出 |
| 大重构回归 | 每阶段 git 提交=回滚点;验收通过才进下一阶段 |
| SKILL.md 膨胀 | ≤100 行硬预算,溢出强制下放 references |
| 通用化不彻底 | P5 grep 审计硬门 |

## 13. 执行纪律

- 每阶段:开工提交 → 任务 → regression 全绿 → **验收点向用户报告** → 合并提交 → 下一阶段
- 配置文件(SKILL.md/AGENTS.md)改动:`_bat` 备份 + git 双保险
- P3 评估门产出独立报告,不默走
- 全部完成验收后:spec/plan 蒸馏入库(kb-write 流程)

## 14. 闭环审查记录(9 缺口全部闭合)

| # | 缺口 | 严重度 | 闭合方案 | 落点 |
|---|---|---|---|---|
| 1 | pins 与语义变更冲突(残留孤儿 pin/新节点无 pin/pin 位置重叠) | 🔴 | pins 元数据携带源语义 hash+渲染器版本;hash 不匹配→降级为顺序提示(未受影响节点保留参考位);receipt 报告 pinned/partial/degraded | §3.4,P1 |
| 2 | pins 与渲染器版本耦合(升级后绝对坐标失效) | 🔴 | 版本校验,不匹配→提示一键 re-pin,禁止静默沿用 | §3.4,P1 |
| 3 | delta 图布局基准未定义 | 🟡 | v2 布局为基,v1-only 节点幽灵插入 | §5.3,P4 |
| 4 | 原子交付缺失(中途失败留半成品) | 🟡 | 候选文件+os.replace 原子替换 | §4,P1 |
| 5 | JSON 无图型自描述字段 | 🟢 | diagram_type 必填枚举 | §10,P1 |
| 6 | examples 基线与 pins 关系未定 | 🟢 | 基线全 --pin;回归验收逐字节 | §3.4,P5 |
| 7 | 非六图型请求处理未定义 | 🟢 | SKILL.md 明确拒答+推荐最近图型,禁硬套 | P5 |
| 8 | P1 抽 lib 行为不变验收不够硬 | 🟢 | 三基线与 P0 快照逐字节一致 | P1 |
| 9 | 计划本身归档缺失 | 流程 | 完成后 kb-write 蒸馏入库 | §13 |

---

## 附录 A:研究证据来源

**学术**:Dwyer et al. 2009(用户 vs 自动布局,TVCG)| Kobourov et al. 2014(交叉对小图显著)| Garey&Johnson 1983(交叉最小化 NP 完全)| Eades&Wormald(OSCM NP-hard)| Kakoulis&Tollis 2001(边标签 ELP NP-hard)| Kelter/Ohst 2003(UML 统一 diff 文档)| KIELER Schipper 2009(图模型可视对比:绿/红/蓝)| UMLDiff(Xing)| C-IGDP(增量绘图位置约束)| KIELER Schulze 2018(时序布局+标签管理)| SetCoLa(Hoffswell/Borning/Heer,EuroVis 2018)| ELK 论文(arxiv 2311.00533:去随机化演进)| Model Order(KIELER 2022-2024 三篇)| Misue/Eades(Sugiyama mental map)

**工业**:yWorks 增量/from-sketch/hints 分类 | ELK options(layerConstraint/partition/INTERACTIVE/semiInteractive)| elkjs #368(同输入异输出)/#92(官方拒做泳道)| dagre #359(无输入序支持)| Mermaid #2833/#6166(渲染不稳定)/#7267 | Structurizr #97/#98(autolayout 投诉)| workspec-studio(ELK 确定性+`.layout` pinning"毕业路径")| **zindex 布局引擎(2026,agent 专用:per-family 算法/零坐标契约/order 约束/positions kept/5 候选美学评分)** | **Archify issue #8(P0:坐标是 LLM 第一痛处→row/col 语义网格修复,明确拒绝通用自动布局)** | BPMN 泳道自动布局(2026,LaneCrossMinimizer)| Bausteinsicht ADR-005(Go 零依赖确定性语义分层)| d2 sequence 专用管线 | Mermaid block-beta(columns 即布局)| arc-kit C4 布局科学(声明序=tier 初始定序)| LucidFlow(泳道几何是 BPMN 最难问题,3-6 道最佳)| Kendo(force 明确 non-deterministic)| Review Board/Zed/forem(diff 色盲冗余编码)| hermes 色盲模式(蓝/橙)| WCAG 1.4.1/1.4.3/1.4.11 | Section 508(12 分之 1 男性色盲)

## 附录 B:执行完成记录(2026-10-10,P0-P5 全部落地,按用户要求未做 git 提交)

**P0**:双备份(62+64 文件)→ fireworks 惰性 import 解耦 + legacy/ 隔离五遗留物(check 前后逐字节一致)→ 改名 `diagram` + skill-release.json → regression.py → **意外收获:修复三渲染器 set 迭代序非确定 bug(marker 顺序每次渲染随机)**,基线按纪律重生成(旧基线留存备查)。

**P1**:lib 共享内核六件(text_metrics/geometry/theme/receipt/candidate_scorer/ortho_router)→ 六 schema + path 定位校验器 → finalize.py 全契约(五场景实测:正常/--pin 字节稳定/语义变更 pins 自动 degraded/--draft 水印/坏 JSON path 定位截获)→ SKILL.md 增量 + 目录通用化。

**P2**:执行期重大发现——**flow v2 已支持回边(kind:back)与并行(fork/join)**,spec 领先于旧 SKILL.md,重建范围缩小为验证+补基线;修复回边同高退化(顶进变体);lifecycle 渲染器全新(BFS 分层+多候选选优+UML 语法);四新基线(请假审批回边/内容发布并行/请假单状态/订单支付状态,非电商场景过半)。

**P3**:评估门结论=自研(legacy 14 图型缺 templates/ 不可运行且 960 宽西文体系);architecture 渲染器(L2 分层带+boundaries 自动 sizing+七类组件类型学+圆柱/波浪形状)+ dataflow 渲染器(阶段纵向带+横向锚点分布路由);**路由器五轮迭代收敛**:升降双走廊序实测交叉数选优(确定性多候选下沉到路由层)、走廊间距钳制、回边右缘通道、同层受阻绕行;四基线全绿。

**P4**:delta.py(五类分类学+方案甲配色+v2 布局基准+幽灵带+delta-receipt;实测 新增1/删除1/变更1/边增2/边删3 全对)+ mermaid2json.py(三语法子集:CJK id/标签可选/上行边源自动标 branch;子集外显式报错)+ flow_renderer 上行边自动回边(fork/join 豁免)。

**P5**:seq 双基线补齐(支付回调/用户登录)→ AGENTS.md 画图归档条目外移(_bat 备份先行)→ SKILL.md 全面重写(61 行,预算内)→ **通用审计 0 处项目绑定残留**。

**最终验收**:regression 13 项 ALL GREEN(六图型 11 JSON 基线+2 存量 SVG,全部字节稳定);delta/mermaid/诚实契约五场景全过。
