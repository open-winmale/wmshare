# `$IDW_BONUS_RATE_TTM_LAST` — 最新加权股息率(%)

**类型/市场**：指数及 ETF · 未声明（以 `cat.search` 为准）
**单位/换算**：—（比率类（推断：值按小数，0.332=33.2%）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$IDW_*`（指数加权口径（等权 / 市值加权））

取数：**index 会话码**（scope=index），个股 `indicator.get("600519", "$IDW_BONUS_RATE_TTM_LAST")` 不可调用（服务端 undefine，SDK 现本地拦截）——经指数门面消费（`cli.index.trend` 等），口径看 `cat.metric("$IDW_BONUS_RATE_TTM_LAST")`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$IDW_BONUS_RATE_TTM_LAST")` / `cat.function("indicator.get")`。
