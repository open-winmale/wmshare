# `$HOLDER_TYPE_TAGS_LAST` — 最新机构持仓类型标签数组

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$HOLDER_TYPE_TAGS_LAST")` · 多码 `cli.indicator.metrics("600519", ["$HOLDER_TYPE_TAGS_LAST"])`
> **筛选写法**：`HAS($HOLDER_TYPE_TAGS_LAST, "QFII")`；**禁用 `CONTAINS`**。数组列用 `HAS`/`IN` 可走索引列下推；`CONTAINS` 做的是拼接字符串子串匹配，会跨层级误伤且退回逐行求值（成本高约 720 倍）。

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$HOLDER_TYPE_TAGS_LAST")` / `cat.function("indicator.get")`。
