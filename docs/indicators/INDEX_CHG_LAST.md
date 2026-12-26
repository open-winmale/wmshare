# `$INDEX_CHG_LAST` — 指数最新涨跌额

**类型/市场**：指数及 ETF · 未声明（以 `cat.search` 为准）
**单位/换算**：—（指数点位类（推断：值按点）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$INDEX_*`（指数层行情与估值）

取数：**index 会话码**（scope=index），个股 `indicator.get("600519", "$INDEX_CHG_LAST")` 不可调用（服务端 undefine，SDK 现本地拦截）——经指数门面消费（`cli.index.trend` 等），口径看 `cat.metric("$INDEX_CHG_LAST")`

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$INDEX_CHG_LAST")` / `cat.function("indicator.get")`。
