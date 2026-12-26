"""选股与全景：全市场条件选股 + 单票筛选器 + 全市场涨跌宽度（服务端索引直出）。

前提：凭证可选——无凭证自动免注册免费试用（真实数据、需网络）
运行：python examples/04_screener.py
学到：一条表达式全市场选股（count 是真命中数）；涨停/均线/放量单票筛选；全景/分桶/涨跌榜；IN() 成员判断；格雷厄姆/市赚率/神奇公式的 where 模板；三市场同构选股（Client(market=...) 换市场）；全库 *_pct 统一小数口径（0.803=80.3%）
文档：docs/GUIDE.md（单票菜谱）
"""
import wmshare
from wmshare import WmshareError

WATCHLIST = ["600519", "000858", "601088", "600900", "601318"]  # 自选股，换成你的

# 经典策略 where 模板（出处：script 仓 xs/product/graham/*.xs、
# xs/simulation/lib/pr_ladder.xs、web_echo/v2stockmarket/magic_formula_memo.xs）。
# 平台策略页跑的就是这些表达式原文，SDK 侧可直接抄。
# 注意：成员判断写 IN($码, [清单])，不是 SQL/Python 的 in 中缀（服务端会报语法错）。

# ① 格雷厄姆防御型七准则（逐层漏斗：卫生→规模→流动比率→产权比率→十年盈利→十年分红→估值）
GRAHAM_DEFENSIVE_WHERE = (
    "!$IS_SUSPEND && !$IS_ST && $ORGType == 1"
    ' && $LISTING_BOARD != "上交所科创板" && $LISTING_BOARD != "北京证券交易所"'
    " && $IPO_YEARS >= 10"                        # 上市满 10 年
    " && $TR_TTM_LAST >= 50e8"                    # 营收 TTM >= 50 亿
    " && $CURRENT_RATIO_LAST >= 2"                # 流动比率 >= 2
    " && $DER_LAST > 0 && $DER_LAST < 1"          # 产权比率 < 1（负债不超账面权益）
    " && $NPTS_10Y_MIN_LAST > 0"                  # 十年归母净利无一年为负
    " && $BONUS_10Y_MIN_LAST > 0"                 # 十年分红无一年中断
    " && $NPTS_AR_10Y_AVG_LAST >= 0.029"          # 十年净利 CAGR >= 2.9%
    " && $NPTS_3Y_AVG_LAST > 0"
    " && $MV_LAST / $NPTS_3Y_AVG_LAST <= 15"      # 三年平均 PE <= 15
    " && $MV_LAST / $NPTS_3Y_AVG_LAST * $PB_LAST <= 22.5"  # PE x PB <= 22.5
    " && $PE_TTM_LAST > 0"
)

# ② 格雷厄姆晚年机械法（AAA 收益率 2.2% 代理推导：PE<=10、股息率>=1.47%、PB<=1.5）
GRAHAM_LATE_WHERE = (
    "!$IS_SUSPEND && !$IS_ST && $ORGType == 1"
    " && $TR_TTM_LAST >= 20e8"
    " && $PE_TTM_LAST > 0 && $PE_TTM_LAST <= 10"
    " && $CURRENT_RATIO_LAST >= 2"
    " && $DER_LAST > 0 && $DER_LAST < 1"
    " && $BONUS_RATE_TTM_LAST >= 0.0147"          # 股息率 >= AAA 收益率 x 2/3
    " && $NPTS_10Y_MIN_LAST > 0"
    " && $NPTS_AR_10Y_AVG_LAST >= 0.07"           # 十年净利 CAGR >= 7%
    " && $PB_LAST > 0 && $PB_LAST <= 1.5"
)

# ③ 市赚率阶梯入场（一般企业分支：5 折以下才买、五年 ROE 够、景气顶不追）。
#    完整版按组织类型分公式：保险/证券改用第二市赚率（PR2 家族码）；银行 ROE 下限用滚动。
PR_LADDER_WHERE = (
    "!$IS_ST && !$IS_SUSPEND && !$IS_B_SHARE && $ORGType == 1"
    " && $PR1_CORRECT_LAST_D > 0 && $PR1_CORRECT_LAST_D < 0.5"
    " && $ROE_AVG5 >= 0.10"
    " && $ROE_TTM / $ROE_AVG5 <= 1.3"             # 滚动 ROE 高出五年均值 30% = 景气顶
)

# ④ 三市场同构：同一条策略按市场取不同腿（2026-12-22 live 实测每码可用性后定稿）。
#    换市场**用 Client(market="hk"/"us")**，不要动 idx（idx 是引擎内部 cache_key）。
#    实测差异（三市场都是真过滤，count 远离全市场才可信）：
#    - 停牌/ST：cn 用 $IS_SUSPEND/$IS_ST 语义强；hk 实测也有这两列（$IS_SUSPEND 命中
#      138 只），us $IS_SUSPEND 恒假、$IS_ST 仅 3 只 —— 故 us 不带这两条。
#    - 板块：$LISTING_BOARD 只在 A 股有「科创板/北交所」语义，港美不用。
#    - 净利润腿：cn/hk 用 NPTS 家族（归母口径）；us 索引无可靠 NPTS 系列，换 NP 家族（净利），
#      两者口径不同，**跨市场命中数不可直接比较**。
#    - 营收门槛：cn 50 亿（大市值工业口径）、港美 30 亿/10 亿（格雷厄姆港股版原文）。
#    - 排序：平台脚本按三年平均 PE 升序（EXPRSTR 算术排序），SDK 的 order 只收单个
#      $码，故这里统一按 $PE_TTM_LAST 升序。
GRAHAM_DEFENSIVE_BY_MARKET = {
    "cn": (
        "!$IS_SUSPEND && !$IS_ST && $ORGType == 1"
        ' && $LISTING_BOARD != "上交所科创板" && $LISTING_BOARD != "北京证券交易所"'
        " && $IPO_YEARS >= 10 && $TR_TTM_LAST >= 50e8"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $NPTS_10Y_MIN_LAST > 0 && $BONUS_10Y_MIN_LAST > 0"
        " && $NPTS_AR_10Y_AVG_LAST >= 0.029 && $NPTS_3Y_AVG_LAST > 0"
        " && $MV_LAST / $NPTS_3Y_AVG_LAST <= 15"
        " && $MV_LAST / $NPTS_3Y_AVG_LAST * $PB_LAST <= 22.5 && $PE_TTM_LAST > 0"
    ),
    "hk": (
        "!$IS_SUSPEND && !$IS_ST && $ORGType == 1"
        " && $IPO_YEARS >= 10 && $TR_TTM_LAST >= 30e8"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $NPTS_10Y_MIN_LAST > 0 && $BONUS_10Y_MIN_LAST > 0"
        " && $NPTS_AR_10Y_AVG_LAST >= 0.029 && $NPTS_3Y_AVG_LAST > 0"
        " && $MV_LAST / $NPTS_3Y_AVG_LAST > 0 && $MV_LAST / $NPTS_3Y_AVG_LAST <= 15"
        " && $MV_LAST / $NPTS_3Y_AVG_LAST * $PB_LAST <= 22.5 && $PB_LAST > 0"
    ),
    "us": (
        "$ORGType == 1"
        " && $IPO_YEARS >= 10 && $TR_TTM_LAST >= 30e8"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $NP_10Y_MIN_LAST > 0 && $BONUS_10Y_MIN_LAST > 0"
        " && $NP_AR_10Y_AVG_LAST >= 0.029 && $NP_3Y_AVG_LAST > 0"
        " && $MV_LAST / $NP_3Y_AVG_LAST > 0 && $MV_LAST / $NP_3Y_AVG_LAST <= 15"
        " && $MV_LAST / $NP_3Y_AVG_LAST * $PB_LAST <= 22.5 && $PB_LAST > 0"
    ),
}

# 晚年机械法：AAA 代理收益率 cn 2.2%、港美 4.5%（股息门槛 2/3 分别 = 1.47% / 3%）
GRAHAM_LATE_BY_MARKET = {
    "cn": (
        "!$IS_SUSPEND && !$IS_ST && $ORGType == 1 && $TR_TTM_LAST >= 20e8"
        " && $PE_TTM_LAST > 0 && $PE_TTM_LAST <= 10"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $BONUS_RATE_TTM_LAST >= 0.0147 && $NPTS_10Y_MIN_LAST > 0"
        " && $NPTS_AR_10Y_AVG_LAST >= 0.07 && $PB_LAST > 0 && $PB_LAST <= 1.5"
    ),
    "hk": (
        "!$IS_SUSPEND && !$IS_ST && $ORGType == 1"
        " && $TR_TTM_LAST >= 10e8 && $MV_LAST >= 30e8"
        " && $NPTS_3Y_AVG_LAST > 0 && $MV_LAST / $NPTS_3Y_AVG_LAST > 0"
        " && $MV_LAST / $NPTS_3Y_AVG_LAST <= 10"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $BONUS_RATE_TTM_LAST >= 0.03 && $NPTS_10Y_MIN_LAST > 0"
        " && $NPTS_AR_10Y_AVG_LAST >= 0.07 && $PB_LAST > 0 && $PB_LAST <= 1.5"
    ),
    "us": (
        "$ORGType == 1 && $TR_TTM_LAST >= 10e8 && $MV_LAST >= 30e8"
        " && $NP_3Y_AVG_LAST > 0 && $MV_LAST / $NP_3Y_AVG_LAST > 0"
        " && $MV_LAST / $NP_3Y_AVG_LAST <= 10"
        " && $CURRENT_RATIO_LAST >= 2 && $DER_LAST > 0 && $DER_LAST < 1"
        " && $BONUS_RATE_TTM_LAST >= 0.03 && $NP_10Y_MIN_LAST > 0"
        " && $NP_AR_10Y_AVG_LAST >= 0.07 && $PB_LAST > 0 && $PB_LAST <= 1.5"
    ),
}

MARKET_LABELS = {"cn": "A股", "hk": "港股", "us": "美股"}


def _fmt_pct(value):
    """小数→百分比字符串（2.0 契约：*_pct 一律小数）；None 显示占位不伪造 0。"""
    return "—" if value is None else f"{value:.2%}"


def _rows(res):
    """screener.query 的 data.rows 默认是 DataFrame；统一取成 dict 行列表。"""
    rows = (res.get("data") or {}).get("rows")
    if hasattr(rows, "to_dict"):
        return rows.to_dict("records")
    return list(rows or [])


def main(cli=None, market_clients=None) -> None:
    """cli=主会话（默认 cn）；market_clients 可注入 {市场: 客户端} 供测试免联网。"""
    if cli is None:
        cli = wmshare.Client.from_env()

    # ---- 单票一行布尔：涨停 / 站上 MA20 / 放量（停牌恒 False）----
    print("--- 单票筛选器（阈值均为小数：0.10 = 10%）---")
    for sym in WATCHLIST:
        try:
            print(f"  {sym}  涨停={cli.screener.screen_limit_up(sym)}"
                  f"  站上MA20={cli.screener.screen_above_ma20(sym)}"
                  f"  放量={cli.screener.screen_volume_spike(sym)}")
        except WmshareError as e:
            print(f"  {sym}  跳过：code={e.code} {e}")

    # ---- 全市场涨跌全景：服务端预计算索引直出，免本地扫描 ----
    # 注意：四个宽度接口都有 idx 参数，但一般**不要传**——它是引擎内部索引
    # cache_key（形如 idx_1_5ce52254dd998cc4），不是指数代码/市场名。
    # 换市场用 Client(market="hk"/"us")，不要给 idx 传 "aStock"/"index.hs300"
    # （SDK 已在本地拦下，会报 UsageError 并提示删掉该参数）。
    print("\n--- 涨跌全景（*_pct 一律小数，展示时格式化为百分比）---")
    try:
        s = cli.screener.index_breadth_summary()
        print(f"  总数={s.get('total')}  涨={s.get('up')}({_fmt_pct(s.get('up_pct'))})"
              f"  跌={s.get('down')}({_fmt_pct(s.get('down_pct'))})  平={s.get('flat')}"
              f"  涨跌幅中位数={_fmt_pct(s.get('median_pct'))}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # ---- 涨跌幅 9 档分桶：涨停档 / 大涨档家数一目了然 ----
    print("\n--- 涨跌幅分桶（前 3 档）---")
    try:
        for b in cli.screener.index_breadth_bins().head(3).to_dict("records"):
            print(f"  {b['label']:<12} {b['count']:>5} 家（{_fmt_pct(b.get('pct_of_total'))}）")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # ---- 涨跌榜：行含 symbol/name/percent（percent 为小数）----
    print("\n--- 涨幅榜 Top5 / 跌幅榜 Top3 ---")
    try:
        for r in cli.screener.index_top_movers(limit=5).to_dict("records"):
            print(f"  {r['symbol']}  {r['name']:<6} {r['percent']:+.2%}")
        print("  ---")
        for r in cli.screener.index_top_movers(limit=3, desc=False).to_dict("records"):
            print(f"  {r['symbol']}  {r['name']:<6} {r['percent']:+.2%}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # ---- 全市场条件选股：一条表达式，服务端索引直出（count 才是真命中数）----
    print("\n--- 全市场条件选股：三年股息均值 > 3% 且 ROE > 15% ---")
    try:
        res = cli.screener.query(
            "$BONUS_RATE_3Y_AVG_LAST > 0.03 && $ROE_TTM_LAST > 0.15"
            " && !$IS_ST && !$IS_SUSPEND",
            order="$BONUS_RATE_3Y_AVG_LAST", limit=5,
        )
        d = res["data"]
        rows = d["rows"].to_dict("records") if hasattr(d["rows"], "to_dict") else list(d["rows"] or [])
        print(f"  全市场命中 {d['count']} 只（下面只列前 {len(rows)} 只）")
        for r in rows:
            print(f"  {r['symbol']}  {r['name']:<6}"
                  f"  三年股息率均值 {r['$BONUS_RATE_3Y_AVG_LAST']:.2%}"
                  f"  ROE {r['$ROE_TTM_LAST']:.2%}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # ---- 经典策略一段式：平台策略页的 where 原文，抄进 query 就能跑 ----
    print("\n--- 经典策略一段式（where 模板见模块常量，出处为 script 仓产品脚本）---")

    # 1) 成员判断：IN() 圈定自选清单（不是 SQL/Python 的 `in` 中缀）
    print("\n--- IN() 圈定清单：自选股里 ROE > 15% ---")
    try:
        wl = ", ".join(f'"{s}"' for s in WATCHLIST)
        res = cli.screener.query(
            f"IN($SYMBOL, [{wl}]) && $ROE_TTM_LAST > 0.15",
            order="$ROE_TTM_LAST", limit=5,
        )
        print(f"  命中 {res['data']['count']} 只")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  ROE {r['$ROE_TTM_LAST']:.2%}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 2) 行业内筛选：一级行业等值 + 有效 PB（出处 市赚率.行业排名.xs 积木）
    #    ⚠ $INDUSTRY_CUR_1 存的是行业**键**（"industry.S48"），不是中文名：
    #      写 '$INDUSTRY_CUR_1 == "银行"' 恒命中 0 行（不报错，静默空集）。
    #      中文名 → 键的转换走 cli.stocks.industries()（其 symbol 是 "S48"，需加 industry. 前缀）。
    print("\n--- 行业内筛选：银行里 PB > 0 的票 ---")
    try:
        l1 = cli.stocks.industries(1)
        bank_key = next(
            "industry." + str(r["symbol"])
            for r in l1.to_dict("records") if r["name"] == "银行"
        )
        res = cli.screener.query(
            f'$INDUSTRY_CUR_1 == "{bank_key}" && $PB_TTM_LAST > 0',
            order="$PB_TTM_LAST", limit=5,
        )
        print(f"  命中 {res['data']['count']} 只（行业键 {bank_key} 由 industries(1) 查得）")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  PB {r['$PB_TTM_LAST']:.2f}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 3) 市赚率低估桶：PR < 0.5 为深折价（出处 pr_rank_list.xs bucket=1）
    print("\n--- 市赚率低估桶：PR < 0.5（升序=最便宜在前）---")
    try:
        res = cli.screener.query(
            "$PR_LAST < 0.5 && $PE_TTM_LAST > 0 && $ROE_TTM_LAST > 0",
            order="$PR_LAST", desc=False, limit=5,
        )
        print(f"  命中 {res['data']['count']} 只")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  市赚率 {r['$PR_LAST']:.3f}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 4) 神奇公式宇宙过滤（出处 magic_formula_memo.xs）：两条腿分别是
    #    $ROC_TTM_LAST（资本收益率）降序与 $EV_EBIT_LAST（公司收益率）升序，
    #    两腿名次相加最小者靠前；SDK 侧可两次 query 后本地 rank 合并，平台策略页已内置完整版
    print("\n--- 神奇公式宇宙：剔停牌/剔金融/剔 EV 非正 ---")
    try:
        res = cli.screener.query(
            "!$IS_SUSPEND && $ROC_TTM_LAST != nil && $EV_EBIT_LAST > 0 && $ORGType == 1",
            order="$ROC_TTM_LAST", limit=5,
        )
        print(f"  宇宙内 {res['data']['count']} 只（按资本收益率取前 5）")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  ROC {r['$ROC_TTM_LAST']:.2%}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 5) 格雷厄姆防御型七准则（出处 xs/product/graham/cn_defensive.xs 完整漏斗）
    print("\n--- 格雷厄姆防御型七准则：便宜且稳（按三年 PE 升序）---")
    try:
        res = cli.screener.query(
            GRAHAM_DEFENSIVE_WHERE,
            order="$PE_TTM_LAST", desc=False, limit=5,
        )
        print(f"  命中 {res['data']['count']} 只")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  PE {r['$PE_TTM_LAST']:.1f}"
                  f"  PB {r['$PB_LAST']:.2f}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 6) 格雷厄姆晚年机械法（出处 cn_late.xs：AAA 收益率代理的机械买点）
    print("\n--- 格雷厄姆晚年机械法：PE<=10 且股息率>=1.47% 且 PB<=1.5 ---")
    try:
        res = cli.screener.query(
            GRAHAM_LATE_WHERE,
            order="$PE_TTM_LAST", desc=False, limit=5,
        )
        print(f"  命中 {res['data']['count']} 只")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}  PE {r['$PE_TTM_LAST']:.1f}"
                  f"  股息率 {_fmt_pct(r.get('$BONUS_RATE_TTM_LAST'))}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # 7) 市赚率阶梯入场（出处 xs/simulation/lib/pr_ladder.xs：5 折买、1 倍卖、景气顶不追）
    print("\n--- 市赚率阶梯入场（一般企业）：修正 PR<0.5 且五年 ROE>=10% ---")
    try:
        res = cli.screener.query(
            PR_LADDER_WHERE,
            order="$PR1_CORRECT_LAST_D", desc=False, limit=5,
        )
        print(f"  命中 {res['data']['count']} 只（完整版另按组织类型切第二市赚率）")
        for r in _rows(res):
            print(f"  {r['symbol']}  {r['name']:<6}"
                  f"  修正市赚率 {r['$PR1_CORRECT_LAST_D']:.3f}")
    except WmshareError as e:
        print(f"  跳过：code={e.code} {e}")

    # ---- 三市场同构选股：同一条格雷厄姆策略，按市场换腿（cn/hk/us 都实测可跑）----
    print("\n--- 三市场格雷厄姆：换市场用 Client(market=...) ，不要动 idx ---")
    for mk in ("cn", "hk", "us"):
        label = MARKET_LABELS[mk]
        # cn 复用主 client；港美各建一个会话，服务端按会话市场路由到该市场的全市场索引。
        # market_clients 仅供测试注入（离线不发真实请求）；正常运行时为 None 走自动构造。
        try:
            if market_clients is not None:
                mcli = market_clients.get(mk)
                if mcli is None:
                    print(f"  {label}  跳过：未注入该市场客户端（离线模式）")
                    continue
            else:
                mcli = cli if mk == "cn" else wmshare.Client.from_env(market=mk)
        except WmshareError as e:
            print(f"  {label}  跳过：code={e.code} {e}")
            continue
        for name, table in (("防御型七准则", GRAHAM_DEFENSIVE_BY_MARKET),
                            ("晚年机械法", GRAHAM_LATE_BY_MARKET)):
            try:
                res = mcli.screener.query(
                    table[mk], order="$PE_TTM_LAST", desc=False, limit=3)
                d = res["data"]
                rows = d["rows"].to_dict("records") if hasattr(d["rows"], "to_dict") else []
                head = "、".join(f"{r.get('name')}(PE {r.get('$PE_TTM_LAST'):.1f})"
                                for r in rows if r.get("$PE_TTM_LAST"))
                print(f"  {label}·{name}  命中 {d['count']} 只" + (f"：{head}" if head else ""))
            except WmshareError as e:
                print(f"  {label}·{name}  跳过：code={e.code} {e}")
    # 注意：命中数跨市场不可直接比较——cn/hk 用归母净利(NPTS 家族)、us 用净利(NP 家族)，
    # 且营收门槛与股息门槛按各自 AAA 收益率设定。空结果是策略口径严格，不是接口故障。

    # ---- 底层函数直达：门面不遮蔽目录函数，目录收录的函数都能经属性调用 ----
    print("\n--- 底层函数直达：cli.screener.screen_up_today(sym) ---")
    for sym in WATCHLIST[:2]:
        try:
            print(f"  {sym}  今日上涨={cli.screener.screen_up_today(sym)}")
        except WmshareError as e:
            print(f"  {sym}  跳过：code={e.code} {e}")


if __name__ == "__main__":
    main()
