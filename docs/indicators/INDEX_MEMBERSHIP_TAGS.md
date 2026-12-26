# `$INDEX_MEMBERSHIP_TAGS` — 指数成分标签数组

**类型/市场**：指数及 ETF · 未声明（以 `cat.search` 为准）
**单位/换算**：—（金额类（推断：值按元；cn 偶带(亿)/(万)属命名遗留）；分类为推断，实测以 cat.metric(native=True) 为准）
**族前缀**：`$INDEX_*`（指数层行情与估值）

取数：**index 会话码**（scope=index），个股 `indicator.get("600519", "$INDEX_MEMBERSHIP_TAGS")` 不可调用（服务端 undefine，SDK 现本地拦截）——经指数门面消费（`cli.index.trend` 等），口径看 `cat.metric("$INDEX_MEMBERSHIP_TAGS")`
> **筛选写法**：`HAS($INDEX_MEMBERSHIP_TAGS, "沪深300")`；**禁用 `CONTAINS`**。数组列用 `HAS`/`IN` 可走索引列下推；`CONTAINS` 做的是拼接字符串子串匹配，会跨层级误伤且退回逐行求值（成本高约 720 倍）。

检索与批量见 [GUIDE](../GUIDE.md)；全量码表 [INDICATORS.md](../INDICATORS.md)；
目录核实用 `cat.search("$INDEX_MEMBERSHIP_TAGS")` / `cat.function("indicator.get")`。
