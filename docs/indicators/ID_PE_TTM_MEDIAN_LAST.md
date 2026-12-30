# `$ID_PE_TTM_MEDIAN_LAST` — 整体市盈率中位数-最新

**类型/市场**：行业数据 · 未声明（以 `cat.search` 为准）
**单位/换算**：—（倍数类（推断：值按倍，如 PE=15）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$ID_*`（行业均值 / 行业聚合）

取数：**行业会话码**（syms 会话），个股 `indicator.get("600519", "$ID_PE_TTM_MEDIAN_LAST")` 不可调用（服务端 undefine，SDK 现本地拦截）——经行业面消费（`cli.sw.valuation`，pe/pb/ps/pcf 口径 dict 含 median；限 CN；指数/组合键可经指数门面），口径看 `cat.metric("$ID_PE_TTM_MEDIAN_LAST")`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$ID_PE_TTM_MEDIAN_LAST")` / `cat.function("indicator.get")`。
