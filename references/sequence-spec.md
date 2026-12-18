---
trigger-when: 时序图渲染/JSON 编写/时序布局与校验规则查询时
---

# 时序图规范(JSON schema + 布局/校验规则)

## JSON 结构

```json
{
  "title": "图标题", "subtitle": "看图指南",
  "actors": [
    { "id": "user", "label": ["用户 / 微信(外部)"], "sem": "external" },
    { "id": "bff", "label": ["商城 BFF"], "sem": "existing" }
  ],
  "messages": [
    { "from": "user", "to": "bff", "sem": "sync", "label": "① 提交订单(commit)" },
    { "from": "order", "to": "order", "sem": "sync", "label": "③ 建单(自环)" },
    { "from": "acqgw", "to": "trade", "sem": "changed_async", "label": "⑩ MQ 异步消费" }
  ],
  "frames": [
    { "label": "alt · 命中灰度判定", "actors": ["trade", "acqgw"], "from_msg": 3, "to_msg": 6 }
  ],
  "notes": [
    { "level": "warn", "text": "⚠ 分支说明(琥珀卡)" },
    "纯文本串=info 级(蓝卡)"
  ]
}
```

## 字段说明

| 字段 | 值 | 说明 |
|---|---|---|
| actors[].sem | existing/external | 头框颜色;外部系统=白底虚边;头框宽按名称自适应 |
| messages[].sem | sync/return/decision/changed/changed_async/error | 灰实=同步/灰虚=返回/黄=判定/橙实=改动/橙虚=MQ异步/红=异常 |
| messages[].label | 字符串或**数组(多行)** | 多行=**整块悬于消息线上方**(末行基线=线上方 10px、行距 18px),水平/自环消息均适用(主行=动作+关键语义,次行=纯标识);超宽自动按 `·` `(` `:` 标点断行,断不动报错(自环行上限 480px) |
| from==to | 自环 | 固定 40px 宽(防 route_stretch 超限),标签多行**右侧跟随动作**(禁挪左侧,违背图义) |
| frames | alt/opt 分组框 | actors 框住哪些生命线;from_msg/to_msg=消息序号范围(0 起);pentagon 标签块;渲染为 decoration;**opt 分支内消息不占主编号**(如"再次调起"变体);**operands**(可选):`[{guard, from_msg, to_msg}]` UML 交互操作数——guard 置各段左上 `[条件]`,段间横贯虚线分隔;须在 frame 范围内、不重叠、guard 非空 |
| notes | 字符串或 {"text","level"} | **分级 callout 卡片(v1.2.0)**:level=danger❗红(事故级资损风险)/warn⚠琥珀(易错口径/挂起决策点)/infoℹ蓝(背景说明);tinted 底+左色条+15px(warn/danger 加粗);danger>warn>info 排序;纯文本串=info;**关键业务警示禁塞 subtitle** |

## 布局规则(渲染器自动,零坐标)

- 参与者**等距横排**(顺序=交互主方向,发起方在左——UML 惯例);**相邻生命线最小间距容纳跨该相邻对的最长消息标签 + 80px 净空**(标签不压生命线虚线);跨参与者的消息(含伸到右侧生命线的自环标签),标签压到中间生命线时渲染器垫不透明底板(生命线在文字处断开;落在分组框里时取框底叠色后的颜色);画布宽=max(1200, 参与者数×330, 布局实际宽)
- 消息**逐行下移**(时序=定义顺序,高度公式 196+消息数×56,多行标签行距感知伸缩);生命线虚线到底
- 消息线水平;标签**整块悬于线上方**(末行基线距线 10px);**净空驱动行距**(禁常数行距):相邻标签块字框间 ≥16px、标签字框→非自身消息线 ≥6px、pentagon 字框→首标签 ≥12px、operand guard 字框→段首标签 ≥12px,由 CFG clear_* 参数闭式倒推行距与 frame 让位;自环右挂
- frames 按 **UML pentagon 操作符标签**渲染:黄色五边形标签块嵌框左上角(独立头部);**布局让位:首消息前置 40px(上一条为多行自环时按行高感知增加至 52+行数×18)+ 末消息后置 80px**(相邻 frame 间隔 ≥32px,多行标签不贴框顶);**边距呼吸感:顶 64/底 40**(标签块↔内容净空 ≥12px);**框边界=框内全部元素 bbox(消息线/自环标签/多行标签)+ 28px padding**,不得截断标签且不贴边;decoration 声明

## 差异化校验(渲染器内置 semantic 层)

- 消息引用的参与者必须存在(dangling)
- 消息标签宽超画布拒绝
- frames 的 from_msg/to_msg 不得越界
- 文字宽度按**字符类别估算**(微软雅黑标定:CJK 1em / 大写·数字 0.68em / 小写 0.56em / 窄标点 0.34em)偏保守——全大写标识符(topic/类名)不得用均一系数,否则 frame/text-fit 自洽但与浏览器实际渲染偏差致截断(2026-09-29 实证:topic 全大写串出框)

## 反模式

- 生命线顺序与交互主方向不符(发起方应在左)
- 自环画大环(stretch 违规,固定 40px)
- 消息穿参与者头框(布局保证,勿手调)
- 回边消息向上(时序必须向下单调)

## 图型原则边界(反例:不可被其他图型原则覆盖)

- ❌ **流程图"回边/循环连线"用于时序图**——时间不可逆,时序必须向下单调;循环语义用 loop frame 表达,禁止消息向上折返
- ❌ 泳道图"职责道归属"套参与者——时序参与者无归属约束,位置只按交互主方向排序(发起方在左)
- ❌ 通用"就近"改变消息顺序——消息必须按真实时序排列,布局不得重排语义顺序

## 原则强制级

- ✅ FAIL 级(渲染器拒绝输出):参与者引用/标签超画布/自环标签溢出/frame 越界/自环行宽 480/标签字框∩消息线(净空<4px)/标签压自己两端参与者的生命线(净空<4px;中间生命线由底板遮住,不算违规)/标签块互压(label-label 净空<16px)/标签压 pentagon 或 guard(label-frame 净空<12px)/operand 越界重叠或 guard 为空
- ✅ 结构保证:时序向下单调(消息按定义序)/折点(消息 0 折、自环固定圆角 r=8)
- 📏 纪律级:发起方在左(参与者顺序语义)/opt 分支不占主编号/图型原则不跨用

## 内容规范

同全局「分层表达+最简准确」:主语义给理解,标识(接口/topic/表)给排查;能 10 字不用 50 字,歧义宁长勿短。**方法锚点用 `Class#method` 格式**(如 PayController#pay、RefundCallbackService#callback),紧跟动作语义后。

## 蒸馏来源

fireworks diagram-layout-reference(时序高度公式/frames)、JetUML 三层校验、diagram-engine lane-based 零坐标、zindex sequence family(定义序堆叠)。
