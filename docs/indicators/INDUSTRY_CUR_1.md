# `$INDUSTRY_CUR_1` — 当前一级行业

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（文本类（推断：非数值，不做量级守护）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—

取数：`cli.indicator.get("600519", "$INDUSTRY_CUR_1")` · 多码 `cli.indicator.metrics("600519", ["$INDUSTRY_CUR_1"])`
> **值域形态**：行业键 `industry` + `.SXX`（申万一级，如 `industry.S48`=银行）。在 `screener.query` / `INDEX_QUERY_SPEC` 的判据里必须与键等值——写中文名**不报错但静默命中 0 行**。

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$INDUSTRY_CUR_1")` / `cat.function("indicator.get")`。
