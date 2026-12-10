---
trigger-when: 校验失败排查/check 命令使用/data-graph-role 契约查询时
---

# 校验工具与声明契约

## 三重校验(全绿才算完成)

1. **渲染器内置**(renderer.py,输出前自动跑):text-fit 文字超宽 / 线-盒碰撞 / 悬空引用
2. **fireworks check**(几何质量门):
   ```bash
   python scripts/fireworks/fireworks.py check out.svg
   ```
   检查项:collisions(碰撞)/ composition / geometry / markers / xml,6 个 ok:true 全绿
3. **人环节检**(交付必做,机器查不了):Edge 打开目检字体渲染、乱码、语义正确性、整体美观

## data-graph-role 声明契约(fireworks check 零误报的关键)

fireworks 的碰撞检测把一切 rect 当节点;泳道背景、阶段条、图例必须声明角色排除,否则 10 条全假阳:

| 元素 | 必须加的属性 |
|---|---|
| 泳道背景 rect | data-graph-role="container" |
| 阶段条 rect | data-graph-role="decoration" |
| 图例组 g | data-graph-role="legend" |
| 页面头部背景 | data-graph-role="background" |

renderer.py 已自动声明;直出 SVG 时人工必加,漏加即误报洪水。

## check 报错解读

- `path intersects rect`:先看 rect 是不是未声明的背景(加 role 属性);是真节点则是连线穿盒,改路由(kind/结构调整),禁止移节点硬凑
- `markers`:marker-end 引用未定义,检查 defs
- 对外来 SVG 不查文字截断:截断靠 renderer 内置 text-fit + 目检

## audit.py 布局审计

```bash
python scripts/audit.py diagram.json
```

dump 全部节点坐标与每条边折点,用于人工核对布局走向(判断直连/顶进/走廊是否合理、有无贴边线)。
