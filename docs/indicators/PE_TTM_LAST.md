# `$PE_TTM_LAST` — PE(TTM)

**类型/市场**：股票指标码 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（倍数类（推断：值按倍，如 PE=15）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：—
**量级守护**：`range = -10000 ~ 10000`（精选码实测声明，SDK 返回前校验，违例抛 `DataError`）

取数：`cli.indicator.get("600519", "$PE_TTM_LAST")` · 多码 `cli.indicator.metrics("600519", ["$PE_TTM_LAST"])`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$PE_TTM_LAST")` / `cat.function("indicator.get")`。
