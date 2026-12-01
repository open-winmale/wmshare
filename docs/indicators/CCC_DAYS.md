# `$CCC_DAYS` — 净现金周转天数(D)

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（天数类（推断：值按天）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—
**量级守护**：`range = -4000 ~ 4000`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$CCC_DAYS")` · 多码 `cli.indicator.metrics("600519", ["$CCC_DAYS"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$CCC_DAYS")` / `cat.function("indicator.get")`。
