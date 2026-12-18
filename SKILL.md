---
name: diagram
description: 当用户要用中文描述画泳道图/时序图/流程图/架构图/数据流图/状态图(生命周期)、对比两版图的变更、把 Mermaid 转成本技能的图、或修改本技能生成的图时加载。六图型全部 JSON 数据驱动渲染,finalize 单命令验证闭环(schema→渲染三层校验→几何契约→fireworks check),输出几何安全 SVG(连线正交、不穿盒、不互相干扰,标签不挡字、不截断),支持 pins 字节级稳定重渲与 delta 五类变更对比。Use when drawing swimlane, sequence, flowchart, architecture, data-flow, or state diagrams, diagram diff, or Mermaid conversion from Chinese descriptions.
license: Apache-2.0
compatibility: "Requires Python 3 (standard library only). Developed and tested on Windows with Python 3.12."
metadata:
  version: 2.2.1
disable-model-invocation: false
---

# diagram 画图

> **版本**: v2.2.1(单真相:`skill-release.json`,含 `-dev` 后缀) | 设计:`docs/DESIGN.md`

中文描述 → 零坐标 JSON → Python 渲染器 → 几何安全 SVG。**源头是 JSON,永不手改 SVG;LLM 永不书写坐标,坐标只能由机器产出(pins)。**

## 工作流

1. **判定图型**(渐进披露:只读当前图型的 spec,禁止预载未用图型):

   | 图型 | diagram_type | 渲染器 | 规范 |
   |---|---|---|---|
   | 泳道图(跨角色分工) | swimlane | renderer.py | swimlane-spec |
   | 时序图(消息时序) | sequence | seq_renderer.py | sequence-spec |
   | 流程图(分支/回边/并行) | flow | flow_renderer.py | flow-spec |
   | 状态图/生命周期 | lifecycle | lifecycle_renderer.py | lifecycle-spec |
   | 架构图(分层/边界) | architecture | architecture_renderer.py | architecture-spec |
   | 数据流(管道/血缘) | dataflow | dataflow_renderer.py | dataflow-spec |

   六图型之外的请求(甘特/ER/网络拓扑/仪表盘等):**明确告知不支持并推荐最接近图型,禁止硬套**。

2. **写 diagram.json**(必含 `diagram_type`):零坐标;布局意图三级词汇=L1 数组顺序(默认定序)/L2 语义分层(architecture 的 layers,dataflow 的 stages,泳道 lanes)/L3 稀疏约束(architecture constraints:below/sameRow);Mermaid 输入先走快路 `python scripts/mermaid2json.py <in.mmd> -o <out.json>`(三语法子集,子集外显式报错→改写源码或走 prompt 慢路手写 JSON)。
3. **finalize(单命令全门,唯一交付路径)**:
   ```bash
   python scripts/finalize.py <type> diagram.json out.svg [--pin] [--draft]
   ```
   门序:schema(path 定位)→ 渲染三层内置校验 → 几何契约(连线正交、端点落轮廓、不穿节点、节点不重叠、连线不互扰、标签不压节点/线/标签)→ fireworks check;候选文件全绿才 `os.replace` 原子替换;receipt 落盘 `out.receipt.json`(门状态/源 hash/pins 状态/候选得分/几何诊断/修复记录/软指标)。
4. **对比两版图**:`python scripts/delta.py v1.json v2.json out.svg`(五类:新增/删除/变更/移动/边增删改;git 惯例配色+汉字徽章;回执 `out.delta-receipt.json`)。
5. **交付**:SVG 路径 + receipt 摘要 + 提醒用户 Edge 目检(字体渲染/业务语义机器查不了)。

## 诚实性契约(硬规则)

- **非零退出码≠成功**;receipt 缺失=未验证,不得声称已交付
- 机器门结果与人工目检结果**独立报告,不得混言**;禁止声称未执行的检查
- 修复循环 **≤3 轮**且只修 receipt 点名对象;第 3 轮仍 FAIL→如实报告+`scripts/audit.py` dump,交用户决策
- 几何契约不过时渲染器已先自动修(只动连线、每条连线 ≤2 次);仍不过且 receipt 标 `fixable=renderer`=**渲染器走线缺陷**,照实降级报告,不占改 JSON 的修复轮次;`fixable=json` 的诊断才靠改图解决(连线穿过别的节点、显式 `entry_side` 所致,以及渲染门报的 `label-collision`——标签放不下,缩短标签或调整布局——都在此列;解读见 `references/check-tool.md`)
- `--draft` 产物带 DRAFT 水印**禁止归档**;`--pin` 的 pins 是机器产物(含语义 hash+渲染版本元数据),人不得手写,语义变更后自动降级(receipt 明示)

## 硬规则速查(细节在各 spec)

- **内容**:最简准确(能 10 字不用 50 字,歧义宁长勿短);主行=动作概括,副行=业务含义+精确标识(表/接口/路由);evidence 字段可溯源(kind:doc/code/table/api)
- **语义色**:橙=改动+徽章、黄=判定、红=异常、绿=完成、蓝=既有、白虚=外部、灰圆柱=存储、紫=网关/安全、波浪=消息队列;线型:橙实=改动链路、灰实=同步、灰虚=异步MQ、红=异常;两种以上线型必带底部图例条带;notes 分级 callout(danger❗/warn⚠/infoℹ,关键警示禁塞 subtitle)
- **画布**:泳道 2160 基准,余 1180-1680 按图型;间距/字号在渲染器 CFG
- **连线标签**:不压节点、不压线、不压标签,不出画布(渲染器自动放置,布局为标签让位;时序图的标签可跨中间生命线,由底板遮住);放不下报 label-collision→缩短标签或调整布局
- **复杂度预算**:泳道≤5道/18节点/22字;时序≤6参与者/≤15-18消息;架构≤20组件/3边界/单源扇出≤3且建议同向;数据流≤6阶段/18节点;状态≤12;超限拆总览+详情
- **图型原则不跨用**:语义>布局>简约,层级不可倒置
- **维护**:改图=改 JSON;改动前分层判断——内容改JSON/布局调CFG/规则改路由函数;渲染器改动后 `python scripts/regression.py` 全绿且基线同步

## 输出目录(通用,任何项目一致)

- 会话目录:`<工作目录>\画图\<yyyyMMdd-主题>\`(项目根探测 AGENTS.md/.git,cwd 兜底);中间产物(json/草稿/receipt/audit)全进此目录,不散落;不拷贝设计文档副本
- 终版默认留会话目录;**项目归档约定从其工作区 AGENTS.md 读取**(本技能不预设归档结构);有回归价值的图收进 `examples/`(须 finalize 全绿)
- 已归档图重渲:`finalize --pin` 同名覆盖(字节一致);作废先列清单请用户确认;定稿后提醒确认清理会话目录

## 环境

Windows + Python 3 纯标准库(零第三方依赖,全离线);`python scripts/fireworks/fireworks.py doctor` 自检;输出 Edge 打开目检。渲染全程**确定性**(禁随机/迭代全序),同输入必同输出。

## 维护纪律

- 修改渲染器 .py 一律用 write/edit 工具,**禁止 PowerShell 字符串拼接写 Python 文件**(2026-09-29 实证 SyntaxError);新增公共函数放类定义前
- 渲染器任何改动:regression 全绿 + examples 基线同步(finalize 重渲覆盖)+ 旧渲染器遗留对照物清理
- schema 位于 `schemas/<type>.schema.json`(允许扩展字段,向后兼容承诺);共享内核在 `scripts/lib/`(text_metrics/geometry/geometry_contract/label_placement/theme/receipt/candidate_scorer/ortho_router)

## Non-Goals(非目标)

- 数据图表(柱状/折线/饼图)、仪表盘;甘特图、ER 图、网络拓扑、UML 类图
- 照片/插画;像素级手工拖拽(用 draw.io);GIF 动画、PNG 批量导出、HTML 交互查看器
- 联网功能(更新检查等,离线纪律)

## 验证闭环

- 成功判定:finalize 退出码 0 且 receipt ok=true(= schema+渲染三层+几何契约+check 全绿),二者缺一不交付
- 回归:`python scripts/regression.py` 一键全绿(先跑 `scripts/tests` 单元测试,再 examples 全量重渲+几何契约+check+逐字节比对)
- 断言:receipt/check 的 JSON ok 字段为机器可断言通过条件;字体渲染与业务语义=人工目检环(独立报告)

## 版本历史

- **v2.2.1** (2026-12-18) 补丁:修正层内排序候选评分的交叉计数(典型交叉此前计 0)与同层穿越的判断;时序图跨参与者的消息标签压到中间生命线时垫不透明底板,"标签压生命线"的检查修正为只查消息自己两端的参与者
- **v2.2.0** (2026-12-18) 标签避让与走线修订:连线标签按共享的候选顺序放置并打标记,几何契约门新增标签硬规则(六个图型都查);布局为标签让位;流程图同高回边改从源节点顶部出发;数据流图目标在上方时从底部进入;架构图边界标签改浅底深字
- **v2.1.0** (2026-12-14) 几何契约门:`finalize` 从最终 SVG 独立复核连线几何(硬规则)+软指标;渲染器内契约检查与自动修复(每条连线 ≤2 次);六个渲染器补全 `data-*` 标记
- **v2.0.0** (2026-10-10) 六图型+finalize 验证闭环+pins+delta+Mermaid 快路+lib 共享内核+确定性修复(三渲染器 set 迭代序)+全面通用化(项目归档约定外移各工作区 AGENTS.md;前身名见 docs/DESIGN.md)
- **v1.2.0** 及以前:三图型+fireworks check(详见 git 历史/DESIGN.md 附录)

---
